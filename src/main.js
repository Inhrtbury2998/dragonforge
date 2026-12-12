import { StatueEngine } from "./engine.js";
import { SchematicViewer } from "./viewer.js";
import { loadBodyAnimations, readAnimationFile } from "./animations.js";
import { PaletteManager } from "./palette.js";
import { parseModJar } from "./modjar.js";
import {
  t,
  getLang,
  setLang,
  applyStatic,
  onLangChange,
} from "./i18n.js";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

// 低内存 / 纯生成调试：?viewer=0 时不加载 3D 渲染器。
const VIEWER_DISABLED =
  new URLSearchParams(window.location.search).get("viewer") === "0";

const SKINS = [
  {
    id: "sea",
    label: "海龙",
    labelEn: "Sea Dragon",
    file: "sea_dragon.png",
    url: "assets/skins/sea_dragon.png",
  },
  {
    id: "forest",
    label: "森林龙",
    labelEn: "Forest Dragon",
    file: "forest_dragon.png",
    url: "assets/skins/forest_dragon.png",
  },
  {
    id: "cave",
    label: "洞穴龙",
    labelEn: "Cave Dragon",
    file: "cave_dragon.png",
    url: "assets/skins/cave_dragon.png",
  },
];

function skinLabel(preset) {
  return getLang() === "en" ? preset.labelEn || preset.label : preset.label;
}

const state = {
  skin: null,
  skinBytes: null,
  skinUrl: null,
  skinId: null,
  skinLabel: "",
  body: "center",
  pose: "spread",
  bodyAnim: null,
  bodyAnimBody: null,
  animSet: null,
  animText: null,
  customAnim: null,
  customAnimName: null,
  customModel: null,
  statueIndex: 0,
  animName: "",
  animTime: 0,
  engine: new StatueEngine(),
  viewer: null,
  palette: null,
  modSource: null,
  modInfo: null,
  generating: false,
  noStairs: false,
  noSlabs: false,
  modNoLimit: false,
  result: null,
  logCount: 0,
  lastErrorHint: "",
};

const el = {
  skinDrop: $("#skinDrop"),
  skinInput: $("#skinInput"),
  skinPreview: $("#skinPreview"),
  skinName: $("#skinName"),
  skinMeta: $("#skinMeta"),
  skinPresets: $("#skinPresets"),
  bodySelect: $("#bodySelect"),
  bodyHint: $("#bodyHint"),
  poseSelect: $("#poseSelect"),
  poseHint: $("#poseHint"),
  statueField: $("#statueField"),
  statueSelect: $("#statueSelect"),
  animField: $("#animField"),
  animSelect: $("#animSelect"),
  animTime: $("#animTime"),
  animTimeOut: $("#animTimeOut"),
  animMeta: $("#animMeta"),
  modelInput: $("#modelInput"),
  modelName: $("#modelName"),
  clearModel: $("#clearModel"),
  animInput: $("#animInput"),
  animFileName: $("#animFileName"),
  clearAnim: $("#clearAnim"),
  dataVersion: $("#dataVersion"),
  noStairs: $("#noStairs"),
  noSlabs: $("#noSlabs"),
  modNoLimit: $("#modNoLimit"),
  paletteSearch: $("#paletteSearch"),
  paletteAll: $("#paletteAll"),
  paletteNone: $("#paletteNone"),
  paletteSelected: $("#paletteSelected"),
  paletteList: $("#paletteList"),
  paletteUsed: $("#paletteUsed"),
  modInput: $("#modInput"),
  modName: $("#modName"),
  modStatus: $("#modStatus"),
  clearMod: $("#clearMod"),
  generateBtn: $("#generateBtn"),
  langToggle: $("#langToggle"),
  enginePill: $("#enginePill"),
  engineText: $("#engineText"),
  stats: $$("#stats .stat strong"),
  downloadLitematic: $("#downloadLitematic"),
  downloadNbt: $("#downloadNbt"),
  screenshotBtn: $("#screenshotBtn"),
  viewport: $("#viewport"),
  viewerCanvas: $("#viewer"),
  emptyState: $("#emptyState"),
  viewerLoading: $("#viewerLoading"),
  viewerLoadingText: $("#viewerLoadingText"),
  viewerBadge: $("#viewerBadge"),
  progress: $("#progress"),
  progressTitle: $("#progressTitle"),
  progressBar: $("#progressBar"),
  progressLog: $("#progressLog"),
  cancelBtn: $("#cancelBtn"),
  toast: $("#toast"),
};

/* ------------------------------------------------------------------ */
/* helpers                                                             */
/* ------------------------------------------------------------------ */

function fmt(n) {
  return Number(n || 0).toLocaleString("en-US");
}

function setEngine(mode, text) {
  state.engineMode = mode;
  el.enginePill.classList.remove("loading", "ready", "error");
  if (mode) el.enginePill.classList.add(mode);
  el.engineText.textContent = text;
}

let toastTimer = null;
function toast(message, isError = false) {
  el.toast.textContent = message;
  el.toast.classList.toggle("error", isError);
  el.toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.toast.hidden = true;
  }, isError ? 6500 : 3400);
}

function appendLog(line) {
  const text = String(line || "").trim();
  if (!text) return;
  state.logCount += 1;
  const node = document.createElement("div");
  node.textContent = text;
  el.progressLog.appendChild(node);
  while (el.progressLog.childElementCount > 120) {
    el.progressLog.firstElementChild.remove();
  }
  el.progressLog.scrollTop = el.progressLog.scrollHeight;
  setProgress(Math.min(92, 48 + state.logCount * 1.1), null, true);
}

function showProgress(show) {
  el.progress.hidden = !show;
  if (show) {
    el.progressLog.textContent = "";
    state.logCount = 0;
  }
}

function setProgress(percent, title, keepTitle = false) {
  if (typeof percent === "number") {
    el.progressBar.style.width = `${Math.max(2, Math.min(100, percent))}%`;
  }
  if (title && !keepTitle) el.progressTitle.textContent = title;
}

function baseName() {
  let name = `dragon_${state.body}_${state.pose}`;
  if (state.pose === "statue") name += `_${state.statueIndex}`;
  if (state.pose === "anim") {
    name += `_${state.animName || "frame"}_${state.animTime.toFixed(2)}s`;
  }
  return name.replace(/[^a-zA-Z0-9_.-]+/g, "_");
}

/* ------------------------------------------------------------------ */
/* skins                                                               */
/* ------------------------------------------------------------------ */

function renderSkinPresets() {
  el.skinPresets.innerHTML = "";
  for (const preset of SKINS) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "chip";
    chip.dataset.skin = preset.id;
    chip.innerHTML = `<img alt="" src="${preset.url}"><span>${skinLabel(preset)}</span>`;
    chip.addEventListener("click", () => loadPreset(preset));
    el.skinPresets.appendChild(chip);
  }
}

function markSkinChip(id) {
  $$(".chip", el.skinPresets).forEach((chip) => {
    chip.classList.toggle("active", chip.dataset.skin === id);
  });
}

async function loadPreset(preset) {
  try {
    const response = await fetch(new URL(preset.url, document.baseURI));
    if (!response.ok) throw new Error("加载失败");
    const blob = await response.blob();
    const file = new File([blob], preset.file, { type: blob.type || "image/png" });
    await setSkin(file, { presetId: preset.id, label: skinLabel(preset) });
  } catch (error) {
    toast(t("skin.loadFail", { error: error.message }), true);
  }
}

async function setSkin(file, options = {}) {
  if (!file) return;
  if (!/^image\//.test(file.type || "") && !/\.png$/i.test(file.name)) {
    toast(t("skin.pickPng"), true);
    return;
  }
  // 立刻把文件读入内存。File 只是磁盘句柄，长时间卡顿、Worker 被终止或
  // 原文件被移动后再次读取会抛 NotReadableError（取消后重新生成时尤其常见）。
  let bytes;
  try {
    bytes = new Uint8Array(await file.arrayBuffer());
  } catch (error) {
    toast(t("skin.loadFail", { error: error.message }), true);
    return;
  }
  if (state.skinUrl) URL.revokeObjectURL(state.skinUrl);
  state.skin = file;
  state.skinBytes = bytes;
  const blob = new Blob([bytes], { type: file.type || "image/png" });
  state.skinUrl = URL.createObjectURL(blob);
  state.skinId = options.presetId || null;
  state.skinLabel = options.label || file.name;
  el.skinPreview.innerHTML = `<img alt="skin preview" src="${state.skinUrl}">`;
  el.skinName.textContent = options.label || file.name;
  const sizeKb = (file.size / 1024).toFixed(1);
  el.skinMeta.textContent = t("skin.reading", { size: sizeKb });
  markSkinChip(state.skinId);
  try {
    const bitmap = await createImageBitmap(blob);
    el.skinMeta.textContent = t("skin.size", {
      width: bitmap.width,
      height: bitmap.height,
      size: sizeKb,
    });
    state.skinMetaText = el.skinMeta.textContent;
    bitmap.close?.();
    if (bitmap.width !== bitmap.height) {
      toast(t("skin.notSquare"));
    }
  } catch {
    el.skinMeta.textContent = `${sizeKb} KB`;
    state.skinMetaText = el.skinMeta.textContent;
  }
}

/* ------------------------------------------------------------------ */
/* animations                                                          */
/* ------------------------------------------------------------------ */

function poseNeedsAnimation() {
  return state.pose === "statue" || state.pose === "anim";
}

async function ensureAnimations() {
  if (state.customAnim) {
    state.animSet = state.customAnim.parsed;
    state.animText = state.customAnim.text;
    return;
  }
  if (state.bodyAnim && state.bodyAnimBody === state.body) {
    state.animSet = state.bodyAnim.parsed;
    state.animText = state.bodyAnim.text;
    return;
  }
  el.animMeta.textContent = t("anim.loading");
  const loaded = await loadBodyAnimations(state.body);
  state.bodyAnim = loaded;
  state.bodyAnimBody = state.body;
  state.animSet = loaded.parsed;
  state.animText = loaded.text;
}

function populateAnimationControls() {
  if (!state.animSet) return;

  const statues = state.animSet.statuePoses;
  el.statueSelect.innerHTML = "";
  if (!statues.length) {
    const option = new Option(t("pose.noStatue"), "0");
    option.disabled = true;
    option.selected = true;
    el.statueSelect.appendChild(option);
  } else {
    for (const pose of statues) {
      const index = Number(pose.name.split("_").pop());
      el.statueSelect.appendChild(new Option(pose.name, String(index)));
    }
    if (!statues.some((p) => Number(p.name.split("_").pop()) === state.statueIndex)) {
      state.statueIndex = Number(statues[0].name.split("_").pop()) || 0;
    }
    el.statueSelect.value = String(state.statueIndex);
  }

  const previous = state.animName;
  el.animSelect.innerHTML = "";
  for (const entry of state.animSet.entries) {
    el.animSelect.appendChild(
      new Option(
        `${entry.name}${entry.loop ? " ⟳" : ""} · ${entry.duration.toFixed(2)}s`,
        entry.name
      )
    );
  }
  const preferred =
    state.animSet.byName.get(previous) ||
    state.animSet.defaultAnimation ||
    state.animSet.entries[0];
  if (preferred) {
    state.animName = preferred.name;
    el.animSelect.value = preferred.name;
    applyAnimationTime(preferred.duration * 0.3);
    el.animMeta.textContent = t("anim.meta", {
      bones: preferred.bones,
      loop: t(preferred.loop ? "anim.loop" : "anim.once"),
      duration: preferred.duration.toFixed(2),
    });
  }
}

function applyAnimationTime(value) {
  const entry = state.animSet?.byName.get(state.animName);
  const max = entry ? entry.duration : 1;
  state.animTime = Math.max(0, Math.min(value, max));
  el.animTime.max = String(max);
  el.animTime.value = String(state.animTime);
  el.animTimeOut.textContent = `${state.animTime.toFixed(2)}s`;
}

async function refreshPoseOptions(force = false) {
  if (!poseNeedsAnimation()) return;
  try {
    await ensureAnimations();
    if (!poseNeedsAnimation()) return;
    if (force || !el.animSelect.options.length) {
      populateAnimationControls();
    }
  } catch (error) {
    el.animMeta.textContent = error.message;
    toast(error.message, true);
  }
}

/* ------------------------------------------------------------------ */
/* palette + mod jar                                                   */
/* ------------------------------------------------------------------ */

async function loadPalette() {
  try {
    const response = await fetch(
      new URL("assets/palette.json", document.baseURI)
    );
    if (!response.ok) throw new Error("无法加载 assets/palette.json");
    const data = await response.json();
    state.palette.loadBuiltins(data.blocks || []);
  } catch (error) {
    console.error(error);
    toast(t("palette.loadFail", { error: error.message }), true);
    state.palette.loadBuiltins([]);
  }
}

function modAddedText(info) {
  return t("mod.added", {
    added: info.added,
    full: info.counts.full,
    slab: info.counts.slab,
    stairs: info.counts.stairs,
    truncated: info.truncated
      ? t("mod.truncated", { count: info.truncated })
      : "",
    pack: info.packSize,
  });
}

function refreshModText() {
  if (state.modInfo) {
    el.modName.textContent = state.modInfo.name;
    el.modStatus.textContent = modAddedText(state.modInfo);
    el.clearMod.hidden = false;
  }
}

function bindMod() {
  el.modInput.addEventListener("change", async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    el.modInput.value = "";
    el.modName.textContent = file.name;
    el.modStatus.textContent = t("mod.parsing");
    el.clearMod.hidden = true;
    try {
      const result = await parseModJar(
        file,
        (text) => {
          el.modStatus.textContent = text;
        },
        { unlimited: state.modNoLimit }
      );
      const added = state.palette.addMod(result);
      state.modSource = result;
      el.clearMod.hidden = false;
      const counts = result.counts;
      const packSize =
        result.packBytes >= 1024 * 1024
          ? `${(result.packBytes / 1024 / 1024).toFixed(1)} MB`
          : `${Math.max(1, Math.round(result.packBytes / 1024))} KB`;
      state.modInfo = {
        name: file.name,
        added,
        counts,
        truncated: result.truncated,
        packSize,
      };
      el.modStatus.textContent = modAddedText(state.modInfo);
      toast(t("mod.parseDone", { added }));
    } catch (error) {
      console.error(error);
      state.modInfo = null;
      el.modName.textContent = t("mod.upload");
      el.modStatus.textContent = t("mod.parseFail", { error: error.message });
      toast(t("mod.parseFailToast", { error: error.message }), true);
    }
  });

  el.clearMod.addEventListener("click", () => {
    state.palette.removeMod();
    state.modSource = null;
    state.modInfo = null;
    el.modName.textContent = t("mod.upload");
    el.modStatus.textContent = t("mod.removed");
    el.clearMod.hidden = true;
    toast(t("mod.removedToast"));
  });
}

/* ------------------------------------------------------------------ */
/* result + viewer                                                     */
/* ------------------------------------------------------------------ */

function enableDownload(button, bytes, filename, type) {
  button.disabled = false;
  button.onclick = () => {
    const blob = new Blob([bytes], { type });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 2500);
  };
}

function updateStats(summary) {
  const [sx, sy, sz] = summary.size;
  el.stats[0].textContent = `${sx} × ${sy} × ${sz}`;
  el.stats[1].textContent = fmt(summary.blocks);
  el.stats[2].textContent = fmt(summary.types);
  el.stats[3].textContent = summary.pose || "—";
}

async function handleResult(result, filenameBase) {
  state.result = result;
  updateStats(result.summary);
  if (state.palette) {
    state.palette.setCounts(result.summary.materials || {});
    el.paletteUsed.textContent = state.palette.usedSummary(
      result.summary.blocks
    );
  }
  enableDownload(
    el.downloadLitematic,
    result.litematic,
    `${filenameBase}.litematic`,
    "application/octet-stream"
  );
  enableDownload(
    el.downloadNbt,
    result.nbt,
    `${filenameBase}.nbt`,
    "application/octet-stream"
  );
  el.screenshotBtn.disabled = !state.viewer;

  el.emptyState.hidden = true;
  el.viewerLoading.hidden = false;
  el.viewerLoadingText.textContent = t("viewer.building");
  el.viewerBadge.hidden = true;
  if (!state.viewer) {
    el.viewerLoading.hidden = true;
    setProgress(100, t("progress.done"));
    toast(t("viewer.disabled"));
    return;
  }
  // 3D 构建期间关掉生成进度条，并冻结 spinner 动画，避免和 WebGL 抢 GPU。
  showProgress(false);
  document.body.classList.add("viewer-building");
  try {
    // 只把雕像真正用到的 mod 方块打进资源包，避免首次生成时把
    // 几百个方块全部拼进图集导致页面假死。
    const materials = result.summary?.materials || {};
    let modPack = null;
    if (state.modSource?.buildPack) {
      const usedIds = state.modSource.blocks
        .filter((block) => (materials[block.id] || 0) > 0)
        .map((block) => block.id);
      modPack = state.modSource.buildPack(usedIds);
    }
    if (modPack) {
      el.viewerLoadingText.textContent = t("viewer.syncMod");
      try {
        await state.viewer.addModPack(modPack.file, modPack.key);
      } catch (error) {
        console.error(error);
        toast(t("viewer.modFail", { error: error.message }), true);
      }
    }
    await state.viewer.load(
      result.previewLitematic || result.litematic
    );
    el.viewerBadge.hidden = false;
  } catch (error) {
    console.error(error);
    el.viewerLoadingText.textContent = t("viewer.loadFailShort");
    toast(t("viewer.loadFail", { error: error.message }), true);
    setTimeout(() => {
      el.viewerLoading.hidden = true;
    }, 2600);
    return;
  } finally {
    document.body.classList.remove("viewer-building");
  }
  el.viewerLoading.hidden = true;
  setProgress(100, t("progress.done"));
}

/* ------------------------------------------------------------------ */
/* generation                                                          */
/* ------------------------------------------------------------------ */

async function modelText() {
  if (state.customModel) return state.customModel.text;
  if (state.bundledModel) return state.bundledModel;
  const response = await fetch(
    new URL("assets/model/dragon_model.geo.json", document.baseURI)
  );
  if (!response.ok) throw new Error(t("advanced.noModel"));
  state.bundledModel = await response.text();
  return state.bundledModel;
}

async function generate() {
  if (state.generating) return;
  if (!state.skin || !state.skinBytes) {
    toast(t("generate.needSkin"), true);
    return;
  }
  if (state.palette && state.palette.entries.length) {
    if (!state.palette.allowed.size) {
      toast(t("generate.needBlocks"), true);
      return;
    }
    const hasFull = state.palette.entries.some(
      (entry) => entry.kind === "full" && state.palette.allowed.has(entry.id)
    );
    if (!hasFull) {
      toast(t("generate.needFull"), true);
      return;
    }
  }

  state.generating = true;
  el.generateBtn.disabled = true;
  setEngine("loading", t("engine.loading"));
  showProgress(true);
  setProgress(3, t("progress.preparing"));
  // 旧结果的 3D 视图在后台持续渲染会抢走 CPU，明显拖慢 Python 生成。
  state.viewer?.suspend();

  state.engine.setHandlers({
    status: (msg) => {
      const map = {
        runtime: 9,
        packages: 24,
        ready: 40,
        writing: 38,
        generating: 50,
      };
      const key = `progress.${msg.phase}`;
      const label = t(key);
      setProgress(map[msg.phase] ?? 45, label === key ? msg.message : label);
    },
    log: (msg) => appendLog(msg.message),
    error: (msg) => {
      if (msg.hint) state.lastErrorHint = msg.hint;
      appendLog(`ERROR: ${msg.message}`);
    },
  });

  try {
    if (poseNeedsAnimation()) {
      await ensureAnimations();
      if (state.pose === "statue" && !state.animSet?.statuePoses.length) {
        throw new Error(t("pose.noStatue"));
      }
      if (state.pose === "anim" && !state.animName) {
        throw new Error(t("pose.pickAnim"));
      }
    }

    const id = `${Date.now()}`;
    const runDir = `/tmp/df/runs/${id}`;
    const files = [];

    files.push({
      path: `${runDir}/skin.png`,
      // 使用选图时缓存的字节，避免 File 句柄失效后无法再次读取。
      data: state.skinBytes.slice().buffer,
    });

    files.push({
      path: `${runDir}/model.geo.json`,
      text: await modelText(),
    });

    let animationPath = null;
    if (poseNeedsAnimation()) {
      const text =
        state.animText ||
        (await loadBodyAnimations(state.body)).text;
      files.push({ path: `${runDir}/animation.json`, text });
      animationPath = `${runDir}/animation.json`;
    }

    const config = {
      geo_path: `${runDir}/model.geo.json`,
      skin_path: `${runDir}/skin.png`,
      animation_path: animationPath,
      animation_dir: null,
      out_base: `/tmp/df/out/${baseName()}_${id}`,
      body: state.body,
      pose: state.pose,
      statue_pose: state.statueIndex,
      anim_pose: state.pose === "anim" ? state.animName : null,
      anim_time: state.animTime,
      units_per_block: 0.5,
      cell_units: 0.125,
      shell_cells: 2,
      alpha_threshold: 32,
      alpha_scale: 0,
      dilate_solid: 1,
      data_version: Number(el.dataVersion.value),
      allowed_blocks:
        state.palette && state.palette.entries.length
          ? [...state.palette.allowed]
          : null,
      allow_stairs: !state.noStairs,
      allow_slabs: !state.noSlabs,
      extra_blocks: state.palette
        ? state.palette.entries
            .filter(
              (entry) =>
                entry.source === "mod" && state.palette.allowed.has(entry.id)
            )
            .map((entry) => ({
              id: entry.id,
              kind: entry.kind,
              rgb: entry.rgb,
              preview_id: entry.previewId,
            }))
        : null,
    };

    setProgress(8, t("progress.engineInit"));
    const result = await state.engine.generate({
      id,
      files,
      config,
    });

    setProgress(94, t("progress.viewer"));
    // Pyodide 常驻内存会拖慢 3D 网格构建；先释放，再在结果展示后后台预热。
    state.engine.recycle();
    setEngine(null, t("engine.onDemand"));
    state.viewer?.resume();
    await handleResult(result, baseName());
    toast(t("generate.done", { blocks: fmt(result.summary.blocks) }));
    setTimeout(() => showProgress(false), 700);
  } catch (error) {
    console.error(error);
    const message = String(error.message || "");
    if (
      message.includes("已取消") ||
      message.toLowerCase().includes("cancelled") ||
      message.includes("取消")
    ) {
      return;
    }
    setEngine("error", t("engine.failed"));
    appendLog(`ERROR: ${error.message}`);
    toast(
      state.lastErrorHint
        ? `${error.message} ${state.lastErrorHint}`
        : error.message || t("generate.failed"),
      true
    );
  } finally {
    state.viewer?.resume();
    state.generating = false;
    el.generateBtn.disabled = false;
    state.lastErrorHint = "";
  }
}

/* ------------------------------------------------------------------ */
/* viewer bootstrap                                                    */
/* ------------------------------------------------------------------ */

function initViewer() {
  state.viewer = new SchematicViewer(
    el.viewerCanvas,
    new URL("assets/pack_slim.zip", document.baseURI).href,
    {
      onStatus: (text) => {
        if (!el.viewerLoading.hidden) el.viewerLoadingText.textContent = text;
      },
      onReady: () => {
        if (!state.result) el.viewerLoading.hidden = true;
      },
      onSchematicLoaded: () => {
        if (!el.viewerLoading.hidden) {
          el.viewerLoadingText.textContent = t("viewer.grid");
        }
      },
      onSchematicRendered: () => {
        el.viewerLoading.hidden = true;
        el.emptyState.hidden = true;
        el.viewerBadge.hidden = false;
      },
      onProgress: (progress) => {
        if (!el.viewerLoading.hidden && progress?.progress != null) {
          const raw = Number(progress.progress);
          const pct = raw <= 1 ? raw * 100 : raw;
          el.viewerLoadingText.textContent = t("viewer.buildingPct", {
            pct: Math.round(pct),
          });
        }
      },
      onError: (error) => {
        console.error(error);
        if (!el.viewerLoading.hidden) {
          el.viewerLoadingText.textContent = t("viewer.initFail");
        }
      },
    }
  );
}

/* ------------------------------------------------------------------ */
/* UI wiring                                                           */
/* ------------------------------------------------------------------ */

function bindSkin() {
  el.skinDrop.addEventListener("click", () => el.skinInput.click());
  el.skinInput.addEventListener("change", (event) => {
    const file = event.target.files?.[0];
    if (file) setSkin(file);
    el.skinInput.value = "";
  });
  ["dragenter", "dragover"].forEach((type) =>
    el.skinDrop.addEventListener(type, (event) => {
      event.preventDefault();
      el.skinDrop.classList.add("drag");
    })
  );
  ["dragleave", "drop"].forEach((type) =>
    el.skinDrop.addEventListener(type, (event) => {
      event.preventDefault();
      el.skinDrop.classList.remove("drag");
    })
  );
  el.skinDrop.addEventListener("drop", (event) => {
    const file = event.dataTransfer?.files?.[0];
    if (file) setSkin(file);
  });
}

function bindBody() {
  el.bodySelect.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-value]");
    if (!button) return;
    state.body = button.dataset.value;
    $$("button", el.bodySelect).forEach((item) =>
      item.classList.toggle("active", item === button)
    );
    el.bodyHint.textContent = t(`body.hint.${state.body}`);
    state.bodyAnim = null;
    state.bodyAnimBody = null;
    if (!state.customAnim) {
      state.animSet = null;
      el.animSelect.innerHTML = "";
      el.statueSelect.innerHTML = "";
    }
    if (poseNeedsAnimation()) refreshPoseOptions(true);
  });
}

function bindPose() {
  el.poseSelect.addEventListener("change", () => {
    state.pose = el.poseSelect.value;
    el.statueField.hidden = state.pose !== "statue";
    el.animField.hidden = state.pose !== "anim";
    el.poseHint.textContent = t(`pose.hint.${state.pose}`);
    if (poseNeedsAnimation()) refreshPoseOptions(true);
  });

  el.statueSelect.addEventListener("change", () => {
    state.statueIndex = Number(el.statueSelect.value) || 0;
  });

  el.animSelect.addEventListener("change", () => {
    state.animName = el.animSelect.value;
    const entry = state.animSet?.byName.get(state.animName);
    if (entry) {
      applyAnimationTime(entry.duration * 0.3);
      el.animMeta.textContent = t("anim.meta", {
        bones: entry.bones,
        loop: t(entry.loop ? "anim.loop" : "anim.once"),
        duration: entry.duration.toFixed(2),
      });
    }
  });

  el.animTime.addEventListener("input", () => {
    applyAnimationTime(Number(el.animTime.value));
  });
}

function bindAdvanced() {
  el.modelInput.addEventListener("change", async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const json = JSON.parse(text);
      if (!json["minecraft:geometry"]) {
        throw new Error(t("advanced.badGeo"));
      }
      state.customModel = { text, name: file.name };
      el.modelName.textContent = file.name;
      el.clearModel.hidden = false;
      toast(t("advanced.modelOn"));
    } catch (error) {
      state.customModel = null;
      el.modelName.textContent = t("advanced.modelName");
      el.clearModel.hidden = true;
      toast(t("advanced.modelFail", { error: error.message }), true);
    }
    el.modelInput.value = "";
  });

  el.clearModel.addEventListener("click", () => {
    state.customModel = null;
    el.modelName.textContent = t("advanced.modelName");
    el.clearModel.hidden = true;
    toast(t("advanced.modelRestored"));
  });

  el.animInput.addEventListener("change", async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const loaded = await readAnimationFile(file);
      state.customAnim = loaded;
      state.customAnimName = file.name;
      state.animSet = loaded.parsed;
      state.animText = loaded.text;
      state.bodyAnim = null;
      state.bodyAnimBody = null;
      el.animFileName.textContent = file.name;
      el.clearAnim.hidden = false;
      populateAnimationControls();
      el.poseSelect.value = "anim";
      state.pose = "anim";
      el.statueField.hidden = true;
      el.animField.hidden = false;
      el.poseHint.textContent = t("pose.hint.anim");
      toast(t("advanced.animOn", { count: loaded.parsed.entries.length }));
    } catch (error) {
      toast(t("advanced.animFail", { error: error.message }), true);
    }
    el.animInput.value = "";
  });

  el.clearAnim.addEventListener("click", () => {
    state.customAnim = null;
    state.customAnimName = null;
    state.animText = null;
    el.animFileName.textContent = t("advanced.animName");
    el.clearAnim.hidden = true;
    state.bodyAnim = null;
    state.bodyAnimBody = null;
    state.animSet = null;
    el.animSelect.innerHTML = "";
    el.statueSelect.innerHTML = "";
    if (poseNeedsAnimation()) refreshPoseOptions(true);
    toast(t("advanced.animRestored"));
  });

  el.noStairs.addEventListener("change", () => {
    state.noStairs = el.noStairs.checked;
  });

  el.noSlabs.addEventListener("change", () => {
    state.noSlabs = el.noSlabs.checked;
  });

  el.modNoLimit.addEventListener("change", () => {
    state.modNoLimit = el.modNoLimit.checked;
    if (state.modNoLimit) toast(t("advanced.modNoLimitWarn"), true);
  });
}

function bindActions() {
  el.generateBtn.addEventListener("click", generate);
  el.cancelBtn.addEventListener("click", () => {
    state.engine.terminate();
    state.generating = false;
    el.generateBtn.disabled = false;
    setEngine(null, t("engine.onDemand"));
    showProgress(false);
    toast(t("generate.cancelled"));
  });
  el.screenshotBtn.addEventListener("click", async () => {
    try {
      await state.viewer.screenshot(`dragon_forge_${baseName()}`);
      toast(t("screenshot.saved"));
    } catch (error) {
      toast(t("screenshot.fail", { error: error.message }), true);
    }
  });
}

/* ------------------------------------------------------------------ */
/* boot                                                                */
/* ------------------------------------------------------------------ */

function refreshLanguage() {
  applyStatic();
  renderSkinPresets();
  markSkinChip(state.skinId);
  el.bodyHint.textContent = t(`body.hint.${state.body}`);
  el.poseHint.textContent = t(`pose.hint.${state.pose}`);
  if (state.skinId) {
    const preset = SKINS.find((item) => item.id === state.skinId);
    if (preset) el.skinName.textContent = skinLabel(preset);
  } else if (state.skin) {
    el.skinName.textContent = state.skin.name;
  }
  if (state.skinMetaText) el.skinMeta.textContent = state.skinMetaText;
  const engineKey =
    state.engineMode === "ready"
      ? "engine.ready"
      : state.engineMode === "loading"
        ? "engine.loading"
        : state.engineMode === "error"
          ? "engine.failed"
          : "engine.onDemand";
  el.engineText.textContent = t(engineKey);
  if (state.customModel) el.modelName.textContent = state.customModel.name;
  if (state.customAnimName) el.animFileName.textContent = state.customAnimName;
  if (state.modInfo) {
    refreshModText();
  } else {
    el.modName.textContent = t("mod.upload");
    el.modStatus.textContent = t("mod.hint");
  }
  const entry = state.animSet?.byName.get(state.animName);
  if (entry && state.pose === "anim") {
    el.animMeta.textContent = t("anim.meta", {
      bones: entry.bones,
      loop: t(entry.loop ? "anim.loop" : "anim.once"),
      duration: entry.duration.toFixed(2),
    });
  }
  state.palette?.refreshLanguage();
  if (state.result && state.palette) {
    el.paletteUsed.textContent = state.palette.usedSummary(
      state.result.summary.blocks
    );
  }
}

async function boot() {
  applyStatic();
  el.langToggle?.addEventListener("click", () => {
    setLang(getLang() === "zh" ? "en" : "zh");
  });
  onLangChange(refreshLanguage);
  renderSkinPresets();
  bindSkin();
  bindBody();
  bindPose();
  bindAdvanced();
  bindActions();
  bindMod();
  state.palette = new PaletteManager({
    list: el.paletteList,
    search: el.paletteSearch,
    allBtn: el.paletteAll,
    noneBtn: el.paletteNone,
    selectedText: el.paletteSelected,
  });
  if (!VIEWER_DISABLED) initViewer();
  if (new URLSearchParams(window.location.search).get("debug") === "1") {
    window.__dragonforge = { state, generate, handleResult, parseModJar };
  }

  setEngine(null, t("engine.onDemand"));
  await loadPalette();
  await loadPreset(SKINS[0]);
}

boot();
