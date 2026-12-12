import { t } from "./i18n.js";

/**
 * Wrapper around schem-at/schematic-renderer.
 * The renderer bundle is large, so it is imported lazily after the page shell
 * is already interactive.
 */
export class SchematicViewer {
  constructor(canvas, packUrl, events = {}) {
    this.canvas = canvas;
    this.packUrl = packUrl;
    this.events = events;
    this.renderer = null;
    this.initPromise = null;
    this.pendingBuffer = null;
    this.loadedOnce = false;
    this.modPackKey = null;
  }

  async init() {
    if (this.renderer?.schematicManager) return this.renderer;
    if (this.initPromise) return this.initPromise;
    this.initPromise = (async () => {
      // 提前给出可读的错误，避免在不支持 WebGL / 非安全上下文时一直等待。
      const probe = document.createElement("canvas");
      const gl =
        probe.getContext("webgl2") ||
        probe.getContext("webgl") ||
        probe.getContext("experimental-webgl");
      if (!gl) {
        throw new Error(t("viewer.webgl"));
      }
      if (!window.crypto?.subtle) {
        throw new Error(t("viewer.secure"));
      }

      this.events.onStatus?.(t("viewer.loadingInit"));
      const { SchematicRenderer } = await import("schematic-renderer");

      // SchematicRenderer 的 initialize() 是异步的：构造完成后
      // schematicManager 等组件才会就绪，必须等回调后再加载投影。
      let readyResolve;
      let readyReject;
      const ready = new Promise((resolve, reject) => {
        readyResolve = resolve;
        readyReject = reject;
      });
      const timer = setTimeout(() => {
        readyReject(new Error(t("viewer.timeout")));
      }, 240000);

      this.renderer = new SchematicRenderer(
        this.canvas,
        {},
        {
          vanilla: () => fetch(this.packUrl).then((r) => r.blob()),
        },
        {
          backgroundColor: "#070b10",
          enableInteraction: true,
          enableDragAndDrop: false,
          enableGizmos: false,
          showGrid: true,
          showAxes: false,
          // 自动环绕会把 OrbitControls 的 enabled 改成 false，用户无法拖拽；
          // 默认保持静态视角，交互完全交给 OrbitControls。
          enableAutoOrbit: false,
          // 静止时几乎不重绘，避免后台渲染循环占用 CPU，拖拽时仍会切到高帧率。
          idleFPS: 10,
          maxPixelRatio: 1.25,
          singleSchematicMode: true,
          // batched 在 WASM worker 中合并网格；incremental 逐个方块重建会慢 10 倍。
          meshBuildingMode: "batched",
          enableProgressBar: false,
          cameraOptions: {
            defaultCameraPreset: "isometric",
            useTightBounds: true,
          },
          postProcessingOptions: {
            enabled: true,
            // SSAO 对大型雕像的每帧开销极高，是拖拽旋转发涩的主因之一。
            enableSSAO: false,
            enableSMAA: true,
            enableGamma: true,
          },
          callbacks: {
            onRendererInitialized: () => {
              clearTimeout(timer);
              readyResolve();
              this.events.onStatus?.(t("viewer.ready"));
              this.events.onReady?.();
              if (this.pendingBuffer) {
                const data = this.pendingBuffer;
                this.pendingBuffer = null;
                this.load(data).catch((error) =>
                  this.events.onError?.(error)
                );
              }
            },
            onSchematicLoaded: () => {
              this.events.onSchematicLoaded?.();
            },
            onSchematicRendered: () => {
              this.renderedResolve?.();
              this.renderedResolve = null;
              this.events.onSchematicRendered?.();
            },
          },
        }
      );

      try {
        await ready;
      } catch (error) {
        clearTimeout(timer);
        throw error;
      }
      if (!this.renderer?.schematicManager) {
        throw new Error(t("viewer.incomplete"));
      }
      this.configureInteraction();
      return this.renderer;
    })().catch((error) => {
      this.initPromise = null;
      throw error;
    });
    return this.initPromise;
  }

  /**
   * 自动环绕会把 OrbitControls 的 enabled 置为 false；即便关闭自动环绕，
   * 等距机位默认的 maxDistance=100 / maxPolarAngle≈81.8° 也会让大型雕像
   * 在第一次拖拽时被钳制。这里统一恢复交互并放宽相机限制。
   */
  configureInteraction() {
    const manager = this.renderer?.cameraManager;
    if (!manager) return;
    manager.stopAutoOrbit?.();
    const controls = manager.controls;
    if (!controls?.forEach) return;
    controls.forEach((control, key) => {
      if (!control) return;
      if ("minDistance" in control) control.minDistance = 1;
      if ("maxDistance" in control) control.maxDistance = 10000;
      if ("minPolarAngle" in control) control.minPolarAngle = 0.05;
      if ("maxPolarAngle" in control) control.maxPolarAngle = Math.PI - 0.05;
      // 低帧率下默认 dampingFactor=0.08 会让拖拽被“截流”，体感像极大阻力。
      if ("enableDamping" in control) control.enableDamping = true;
      if ("dampingFactor" in control) control.dampingFactor = 0.3;
      if ("rotateSpeed" in control) control.rotateSpeed = 1.4;
      if ("zoomSpeed" in control) control.zoomSpeed = 1.2;
      control.enabled = key === manager.activeControlKey;
    });
  }

  /** 生成期间暂停旧的渲染循环，把 CPU/GPU 让给 Python 与网格构建。 */
  suspend() {
    this.renderer?.suspend?.();
  }

  resume() {
    this.renderer?.resume?.();
  }

  /**
   * 追加一个 mod 资源包（由 modjar.js 生成的最小资源包）。
   * 资源包加载后会重建材质图集，随后 load() 会用新材质构建方块网格。
   */
  async addModPack(file, key = "") {
    if (!file) return false;
    await this.init();
    if (key && this.modPackKey === key) return false;
    this.events.onStatus?.(t("viewer.modPack"));
    // 直接走 Cubane 的资源加载。SchematicRenderer.addResourcePack 会先把
    // 整个包写入 IndexedDB 并全量 reload 一次，随后又加载一遍；mod 方块
    // 较多时会在“构建材质包”阶段长时间卡死。
    await this.renderer.cubane.loadResourcePack(file);
    await this.renderer.cubane.getAssetLoader().buildTextureAtlas();
    this.modPackKey = key || file.name;
    return true;
  }

  async load(arrayBuffer) {
    await this.init();
    if (!this.renderer) throw new Error(t("viewer.notReady"));
    const buffer = arrayBuffer instanceof ArrayBuffer
      ? arrayBuffer
      : arrayBuffer.buffer.slice(
          arrayBuffer.byteOffset,
          arrayBuffer.byteOffset + arrayBuffer.byteLength
        );

    // loadSchematic 只负责解析；方块网格在之后异步构建。
    // 等 onSchematicRendered 再返回，避免“已完成”但画面仍是空网格。
    let renderedResolve;
    const rendered = new Promise((resolve) => {
      renderedResolve = resolve;
    });
    this.renderedResolve = renderedResolve;

    await this.renderer.schematicManager.loadSchematic(
      "dragon",
      buffer,
      { focused: true },
      {
        onProgress: (p) => {
          this.events.onProgress?.(p);
        },
      }
    );

    // animationDuration 的单位是秒，不是毫秒。传 650 会让归位动画持续
    // 650 秒并每帧覆盖相机位置，表现为旋转/平移反复被拉回初始视角。
    await this.renderer.cameraManager.focusOnSchematics({
      animationDuration: 0.65,
    });
    this.loadedOnce = true;
    await Promise.race([
      rendered,
      new Promise((_, reject) =>
        setTimeout(() => reject(new Error(t("viewer.loadTimeout"))), 120000)
      ),
    ]);
    // 个别版本会在 focus 结束后再次排队启动自动环绕；渲染完成后再兜底一次。
    this.configureInteraction();
  }

  async screenshot(name = "dragon_forge") {
    if (!this.renderer) throw new Error(t("viewer.notReady"));
    await this.renderer.downloadScreenshot(name, { format: "image/png" });
  }
}
