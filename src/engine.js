import { t } from "./i18n.js";

/**
 * Thin client around the Pyodide worker.
 * The Python engine is loaded lazily on the first generation and then reused.
 */
export class StatueEngine {
  constructor() {
    this.worker = null;
    this.ready = false;
    this.readyPromise = null;
    this.generateResolve = null;
    this.generateReject = null;
    this.handlers = {};
    this.sources = null;
    this.busy = false;
  }

  setHandlers(handlers) {
    this.handlers = handlers || {};
  }

  async loadSources() {
    if (this.sources) return this.sources;
    const base = document.baseURI;
    const [generator, bridge] = await Promise.all([
      fetch(new URL("py/generator.py", base)).then((r) => {
        if (!r.ok) throw new Error(t("engine.readGenerator"));
        return r.text();
      }),
      fetch(new URL("py/web_run.py", base)).then((r) => {
        if (!r.ok) throw new Error(t("engine.readBridge"));
        return r.text();
      }),
    ]);
    this.sources = { generator, bridge };
    return this.sources;
  }

  async init() {
    if (this.ready) return;
    if (this.readyPromise) return this.readyPromise;

    const pending = (async () => {
      const sources = await this.loadSources();
      this.worker = new Worker(new URL("./pyodide.worker.js", import.meta.url), {
        type: "module",
      });

      this.worker.onmessage = (event) => this._onMessage(event.data);
      this.worker.onerror = (event) => {
        this._emit("error", {
          stage: "worker",
          message: event.message || t("engine.workerInit"),
        });
        this._failReady(new Error(event.message || "Worker error"));
      };

      await new Promise((resolve, reject) => {
        this._readyResolve = resolve;
        this._readyReject = reject;
        this.worker.postMessage({
          type: "init",
          generatorSource: sources.generator,
          bridgeSource: sources.bridge,
        });
      });
      this.ready = true;
    })();

    this.readyPromise = pending;
    pending.catch(() => {
      // 初始化失败后允许下一次生成重试。
      if (this.readyPromise === pending) this.readyPromise = null;
    });
    return pending;
  }

  async generate(run) {
    if (this.busy) throw new Error(t("engine.busy"));
    this.busy = true;
    try {
      await this.init();
      return await new Promise((resolve, reject) => {
        this.generateResolve = resolve;
        this.generateReject = reject;
        this.worker.postMessage({
          type: "generate",
          run,
        });
      });
    } finally {
      this.busy = false;
    }
  }

  terminate() {
    if (this.worker) {
      this.worker.terminate();
    }
    this.worker = null;
    this.ready = false;
    this.readyPromise = null;
    this.busy = false;
    this.sources = null;
    this._readyReject?.(new Error(t("engine.cancelled")));
    this._readyResolve = null;
    this._readyReject = null;
    if (this.generateReject) {
      this.generateReject(new Error(t("engine.cancelled")));
      this.generateReject = null;
      this.generateResolve = null;
    }
  }

  /**
   * 生成结束后释放 Pyodide 的 wasm 内存。它常驻 1GB 以上，会明显拖慢
   * 后续 3D 网格构建（实测 4s → 60s）。下一次生成前由 prewarm 重新加载。
   */
  recycle() {
    this.terminate();
  }

  async prewarm() {
    if (this.ready) return true;
    await this.init();
    return true;
  }

  _emit(type, payload) {
    const fn = this.handlers[type];
    if (fn) fn(payload);
  }

  _failReady(error) {
    this._readyReject?.(error);
    this._readyResolve = null;
    this._readyReject = null;
  }

  _onMessage(msg) {
    switch (msg.type) {
      case "status":
        this._emit("status", msg);
        break;
      case "log":
        this._emit("log", msg);
        break;
      case "ready":
        this.ready = true;
        this._readyResolve?.();
        this._readyResolve = null;
        this._readyReject = null;
        this._emit("ready", msg);
        break;
      case "done": {
        const resolve = this.generateResolve;
        this.generateResolve = null;
        this.generateReject = null;
        const result = {
          summary: msg.summary,
          litematic: new Uint8Array(msg.litematic),
          nbt: new Uint8Array(msg.nbt),
        };
        if (msg.previewLitematic) {
          result.previewLitematic = new Uint8Array(msg.previewLitematic);
        }
        resolve?.(result);
        break;
      }
      case "error":
        this._emit("error", msg);
        this._failReady(new Error(msg.message || t("engine.error")));
        if (this.generateReject) {
          const reject = this.generateReject;
          this.generateResolve = null;
          this.generateReject = null;
          reject(new Error(msg.message || t("engine.generateFail")));
        }
        break;
      default:
        break;
    }
  }
}
