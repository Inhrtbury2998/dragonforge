/**
 * 轻量 i18n：中文 / 英文界面切换。
 * 语言优先级：?lang=zh|en > localStorage > 浏览器语言。
 */
const DICT = {
  zh: {
    "app.title": "Dragon Forge · 龙雕像工坊",
    "brand.sub": "龙雕像工坊 · skin → litematic",
    "lang.toggle": "EN",
    "lang.title": "Switch to English",
    "engine.idle": "引擎未启动",
    "engine.loading": "加载 Python 引擎",
    "engine.ready": "Python 引擎就绪",
    "engine.onDemand": "引擎按需加载",
    "engine.failed": "生成失败",
    "engine.readGenerator": "无法读取 py/generator.py",
    "engine.readBridge": "无法读取 py/web_run.py",
    "engine.workerInit": "Worker 初始化失败",
    "engine.busy": "已有生成任务在运行",
    "engine.cancelled": "引擎已取消",
    "engine.error": "引擎错误",
    "engine.generateFail": "生成失败",

    "skin.title": "皮肤纹理",
    "skin.drop": "拖入皮肤或点击选择",
    "skin.meta": "推荐 512×512，1 像素 = 1 方块",
    "skin.reading": "{size} KB · 正在读取尺寸…",
    "skin.size": "{width}×{height} · {size} KB",
    "skin.notSquare": "提示：皮肤图不是正方形，生成仍会继续，但 UV 可能不完整。",
    "skin.loadFail": "默认皮肤加载失败：{error}",
    "skin.pickPng": "请选择 PNG 皮肤纹理",

    "body.title": "身体类型",
    "body.center": "中央",
    "body.east": "东",
    "body.west": "西",
    "body.north": "北",
    "body.south": "南",
    "body.hint.center": "保留完整双翼与四肢，最完整的展示体型。",
    "body.hint.east": "东向体型：收起主翼，保留小型翼与侧面结构。",
    "body.hint.west": "西向体型：与 east 镜像，适合另一侧展示。",
    "body.hint.north": "北向体型：收起主翼，突出躯干与尾部。",
    "body.hint.south": "南向体型：与 north 镜像，适合正面展示。",

    "pose.title": "姿态",
    "pose.label": "姿态来源",
    "pose.spread": "展翅展示 · spread",
    "pose.rest": "绑定姿态 · rest",
    "pose.statue": "雕像姿态 · statue_pose",
    "pose.anim": "动画帧 · animation",
    "pose.statueLabel": "雕像编号",
    "pose.animLabel": "动画",
    "pose.animMeta": "选择动画后拖动时间轴",
    "pose.hint.spread": "展开双翼，适合建筑展示。",
    "pose.hint.rest": "模型绑定姿态，最接近 Blockbench 中的原始外观。",
    "pose.hint.statue": "从 Dragon Survival 的 statue_pose 中选择一个定格姿态。",
    "pose.hint.anim": "从内置动画中取一帧；可拖动时间轴选择动画时刻。",
    "pose.noStatue": "所选动画文件中没有 statue_pose",
    "pose.pickAnim": "请选择一个动画",
    "anim.loading": "载入内置动画…",
    "anim.meta": "{bones} 根骨骼 · {loop} · 时长 {duration}s",
    "anim.loop": "循环",
    "anim.once": "单次",

    "palette.title": "方块清单",
    "palette.selected": "已选 {selected} / {total}",
    "palette.search": "搜索方块 ID / 名称…",
    "palette.all": "全选",
    "palette.none": "全不选",
    "palette.usedEmpty": "生成后在此显示每种方块的数量。",
    "palette.used": "已用 {types} 种方块 · {blocks} 个",
    "palette.group": "{kind} · {count}",
    "palette.kind.full": "完整方块",
    "palette.kind.slab": "半砖",
    "palette.kind.stairs": "台阶",
    "palette.empty": "没有匹配的方块",
    "palette.loading": "正在加载方块清单…",
    "palette.loadFail": "方块清单加载失败：{error}",

    "mod.label": "第三方模组",
    "mod.optional": "可选 · .jar",
    "mod.upload": "上传模组 jar，解析完整方块 / 半砖 / 台阶",
    "mod.remove": "移除模组方块",
    "mod.hint": "模组方块会自动加入方块清单，并同步到 3D 预览。",
    "mod.parsing": "解析中…",
    "mod.added": "已加入 {added} 个方块：完整 {full} · 半砖 {slab} · 台阶 {stairs}{truncated}。材质包 {pack}，将同步到 3D 预览。",
    "mod.truncated": "（另有 {count} 个超出上限）",
    "mod.parseDone": "模组解析完成 · {added} 个方块",
    "mod.parseFail": "解析失败：{error}",
    "mod.parseFailToast": "模组解析失败：{error}",
    "mod.readingVanilla": "加载原版材质包…",
    "mod.unzip": "正在解压模组 jar…",
    "mod.loadingVanillaModels": "正在加载原版模型库…",
    "mod.noJar": "没有选择 jar 文件",
    "mod.tooLarge": "jar 超过 160 MB，浏览器内解析可能耗尽内存",
    "mod.badZip": "无法解压该文件，它不是有效的 jar/zip",
    "mod.noBlockstates": "jar 中没有 assets/<namespace>/blockstates，可能不是模组文件",
    "mod.scanning": "扫描 {count} 个方块…",
    "mod.parsingBlocks": "解析方块 {done}/{total}…",
    "mod.none": "没有找到可用的完整方块 / 半砖 / 台阶",
    "mod.packTooBig": "提取的材质包超过 {mb} MB，请减少方块数量",
    "mod.buildingPack": "打包 mod 材质资源…",
    "mod.removed": "已移除模组方块；已加载的材质包不会影响后续生成。",
    "mod.removedToast": "已移除模组方块",

    "advanced.title": "高级选项",
    "advanced.model": "自定义模型",
    "advanced.modelOptional": "可选 · .geo.json",
    "advanced.modelName": "使用内置龙模型",
    "advanced.modelReset": "恢复内置模型",
    "advanced.anim": "自定义动画",
    "advanced.animOptional": "可选 · .json",
    "advanced.animName": "使用内置 Dragon Survival 动画",
    "advanced.animReset": "恢复内置动画",
    "advanced.version": "目标版本",
    "advanced.precision": "方块精度",
    "advanced.precisionValue": "1 纹理像素 = 1 方块 · shell 2",
    "advanced.shape": "方块形状",
    "advanced.noStairs": "禁用楼梯",
    "advanced.noSlabs": "禁用半砖",
    "advanced.shapeHint": "关闭后，对应形状会回退为完整方块。",
    "advanced.modNoLimit": "禁用第三方模组方块数量限制（600）",
    "advanced.modNoLimitHint": "对之后上传的模组生效；大型模组可能占用较多内存。",
    "advanced.modNoLimitWarn": "已关闭模组方块数量限制：解析大型模组可能占用大量内存，导致页面卡顿或崩溃。",
    "advanced.modelOn": "已启用自定义模型",
    "advanced.modelFail": "模型读取失败：{error}",
    "advanced.badGeo": "不是有效的 Bedrock .geo.json",
    "advanced.noModel": "无法载入内置龙模型",
    "advanced.modelRestored": "已恢复内置龙模型",
    "advanced.animOn": "已载入自定义动画 · {count} 段",
    "advanced.animFail": "动画读取失败：{error}",
    "advanced.animRestored": "已恢复内置动画",

    "generate.label": "生成雕像",
    "generate.meta": "本地计算 · 不上传任何文件",
    "generate.fineprint": "首次生成需加载 Python 运行时与 numpy / Pillow（约 15 MB，来自 CDN）。之后复用已加载的引擎。",
    "generate.needSkin": "请先上传或选择一个皮肤",
    "generate.needBlocks": "请至少勾选一种方块",
    "generate.needFull": "方块清单中至少需要勾选一种完整方块",
    "generate.done": "生成完成 · {blocks} 个方块",
    "generate.failed": "生成失败",
    "generate.cancelled": "已取消生成",

    "stats.size": "尺寸",
    "stats.blocks": "方块",
    "stats.types": "材质",
    "stats.pose": "姿态",
    "screenshot.label": "截图",
    "screenshot.saved": "截图已保存",
    "screenshot.fail": "截图失败：{error}",

    "empty.title": "上传皮肤，锻造你的龙",
    "empty.desc": "生成结果会在这里以 3D 方块模型展示，并可下载 Litematica。",
    "viewer.init": "正在初始化 3D 渲染器…",
    "viewer.loadingInit": "正在加载 3D 渲染器，首次构建材质包可能需要一会儿…",
    "viewer.ready": "渲染器就绪",
    "viewer.modPack": "正在加载 mod 材质资源包…",
    "viewer.webgl": "当前浏览器无法创建 WebGL 上下文，请开启硬件加速或更换浏览器",
    "viewer.secure": "材质包校验需要 HTTPS 或 localhost 环境（crypto.subtle 不可用）",
    "viewer.timeout": "3D 渲染器初始化超时（可能是内存不足）",
    "viewer.notReady": "3D 渲染器尚未就绪",
    "viewer.incomplete": "3D 渲染器初始化未完成",
    "viewer.loadTimeout": "3D 方块网格构建超时",
    "viewer.building": "正在构建 3D 模型…",
    "viewer.buildingPct": "正在构建 3D 模型… {pct}%",
    "viewer.grid": "正在构建方块网格…",
    "viewer.syncMod": "正在同步 mod 方块材质…",
    "viewer.modFail": "mod 材质包加载失败：{error}",
    "viewer.loadFail": "3D 视图加载失败：{error}",
    "viewer.loadFailShort": "3D 视图加载失败，仍可下载文件",
    "viewer.initFail": "3D 渲染器初始化失败",
    "viewer.disabled": "已禁用 3D 视图；投影文件仍可下载",
    "viewer.badge": "拖拽旋转 · 滚轮缩放",
    "progress.preparing": "准备生成…",
    "progress.title": "正在生成…",
    "progress.cancel": "取消",
    "progress.done": "完成",
    "progress.viewer": "正在构建 3D 视图…",
    "progress.engineInit": "正在加载 Python 运行时…",
    "progress.runtime": "正在加载 Python 运行时…",
    "progress.packages": "加载 numpy / Pillow…",
    "progress.ready": "引擎就绪",
    "progress.writing": "写入输入文件…",
    "progress.generating": "开始体素化与材质匹配…",
    "footer.note": "生成逻辑基于本地修复版 dragon_statue_generator",
  },
  en: {
    "app.title": "Dragon Forge · Dragon Statue Workshop",
    "brand.sub": "Dragon statue forge · skin → litematic",
    "lang.toggle": "中文",
    "lang.title": "切换到中文",
    "engine.idle": "Engine idle",
    "engine.loading": "Loading Python engine",
    "engine.ready": "Python engine ready",
    "engine.onDemand": "Engine loads on demand",
    "engine.failed": "Generation failed",
    "engine.readGenerator": "Cannot read py/generator.py",
    "engine.readBridge": "Cannot read py/web_run.py",
    "engine.workerInit": "Worker initialization failed",
    "engine.busy": "A generation task is already running",
    "engine.cancelled": "Engine cancelled",
    "engine.error": "Engine error",
    "engine.generateFail": "Generation failed",

    "skin.title": "Skin texture",
    "skin.drop": "Drop a skin or click to choose",
    "skin.meta": "Recommended 512×512, 1 pixel = 1 block",
    "skin.reading": "{size} KB · reading dimensions…",
    "skin.size": "{width}×{height} · {size} KB",
    "skin.notSquare": "Hint: the skin is not square. Generation will continue, but UVs may be incomplete.",
    "skin.loadFail": "Failed to load preset skin: {error}",
    "skin.pickPng": "Choose a PNG skin texture",

    "body.title": "Body type",
    "body.center": "Center",
    "body.east": "East",
    "body.west": "West",
    "body.north": "North",
    "body.south": "South",
    "body.hint.center": "Keeps both wings and all four legs — the most complete display body.",
    "body.hint.east": "East body: main wings folded, small wings and side structure kept.",
    "body.hint.west": "West body: mirrored east, suited for the other side.",
    "body.hint.north": "North body: main wings folded, torso and tail emphasized.",
    "body.hint.south": "South body: mirrored north, suited for front display.",

    "pose.title": "Pose",
    "pose.label": "Pose source",
    "pose.spread": "Spread wings · spread",
    "pose.rest": "Bind pose · rest",
    "pose.statue": "Statue pose · statue_pose",
    "pose.anim": "Animation frame · animation",
    "pose.statueLabel": "Statue index",
    "pose.animLabel": "Animation",
    "pose.animMeta": "Select an animation, then drag the timeline",
    "pose.hint.spread": "Wings spread — ideal for architectural display.",
    "pose.hint.rest": "The model bind pose, closest to the original Blockbench look.",
    "pose.hint.statue": "Pick a frozen pose from Dragon Survival's statue_pose set.",
    "pose.hint.anim": "Freeze a frame from a bundled animation; drag the timeline to choose the moment.",
    "pose.noStatue": "The selected animation file has no statue_pose",
    "pose.pickAnim": "Select an animation",
    "anim.loading": "Loading bundled animations…",
    "anim.meta": "{bones} bones · {loop} · {duration}s",
    "anim.loop": "loop",
    "anim.once": "once",

    "palette.title": "Block palette",
    "palette.selected": "{selected} / {total} selected",
    "palette.search": "Search block ID / name…",
    "palette.all": "Select all",
    "palette.none": "Clear",
    "palette.usedEmpty": "Block counts appear here after generation.",
    "palette.used": "{types} types · {blocks} blocks used",
    "palette.group": "{kind} · {count}",
    "palette.kind.full": "Full blocks",
    "palette.kind.slab": "Slabs",
    "palette.kind.stairs": "Stairs",
    "palette.empty": "No matching blocks",
    "palette.loading": "Loading block palette…",
    "palette.loadFail": "Failed to load block palette: {error}",

    "mod.label": "Third-party mod",
    "mod.optional": "Optional · .jar",
    "mod.upload": "Upload a mod jar to extract full blocks / slabs / stairs",
    "mod.remove": "Remove mod blocks",
    "mod.hint": "Mod blocks are added to the palette and synced to the 3D preview.",
    "mod.parsing": "Parsing…",
    "mod.added": "Added {added} blocks: {full} full · {slab} slabs · {stairs} stairs{truncated}. Resource pack {pack}, synced to the 3D preview.",
    "mod.truncated": " ({count} more over the limit)",
    "mod.parseDone": "Mod parsed · {added} blocks",
    "mod.parseFail": "Parse failed: {error}",
    "mod.parseFailToast": "Mod parse failed: {error}",
    "mod.readingVanilla": "Loading vanilla resource pack…",
    "mod.unzip": "Unzipping mod jar…",
    "mod.loadingVanillaModels": "Loading vanilla model library…",
    "mod.noJar": "No jar file selected",
    "mod.tooLarge": "The jar exceeds 160 MB and may exhaust browser memory",
    "mod.badZip": "Cannot unzip this file — it is not a valid jar/zip",
    "mod.noBlockstates": "No assets/<namespace>/blockstates found — this may not be a mod jar",
    "mod.scanning": "Scanning {count} blocks…",
    "mod.parsingBlocks": "Parsing blocks {done}/{total}…",
    "mod.none": "No usable full blocks / slabs / stairs found",
    "mod.packTooBig": "Extracted resource pack exceeds {mb} MB; reduce the block count",
    "mod.buildingPack": "Packing mod resources…",
    "mod.removed": "Mod blocks removed. The loaded resource pack will not affect later runs.",
    "mod.removedToast": "Mod blocks removed",

    "advanced.title": "Advanced options",
    "advanced.model": "Custom model",
    "advanced.modelOptional": "Optional · .geo.json",
    "advanced.modelName": "Use bundled dragon model",
    "advanced.modelReset": "Restore bundled model",
    "advanced.anim": "Custom animation",
    "advanced.animOptional": "Optional · .json",
    "advanced.animName": "Use bundled Dragon Survival animations",
    "advanced.animReset": "Restore bundled animations",
    "advanced.version": "Target version",
    "advanced.precision": "Block precision",
    "advanced.precisionValue": "1 texture pixel = 1 block · shell 2",
    "advanced.shape": "Block shapes",
    "advanced.noStairs": "Disable stairs",
    "advanced.noSlabs": "Disable slabs",
    "advanced.shapeHint": "Disabled shapes fall back to full blocks.",
    "advanced.modNoLimit": "Disable mod block limit (600)",
    "advanced.modNoLimitHint": "Applies to mods uploaded afterwards; large mods may use a lot of memory.",
    "advanced.modNoLimitWarn": "Mod block limit disabled: parsing large mods may use a lot of memory and can make the page lag or crash.",
    "advanced.modelOn": "Custom model enabled",
    "advanced.modelFail": "Failed to read model: {error}",
    "advanced.badGeo": "Not a valid Bedrock .geo.json",
    "advanced.noModel": "Failed to load the bundled dragon model",
    "advanced.modelRestored": "Bundled dragon model restored",
    "advanced.animOn": "Custom animation loaded · {count} clips",
    "advanced.animFail": "Failed to read animation: {error}",
    "advanced.animRestored": "Bundled animations restored",

    "generate.label": "Generate statue",
    "generate.meta": "Runs locally · nothing is uploaded",
    "generate.fineprint": "The first run loads the Python runtime and numpy / Pillow (~15 MB from a CDN). The engine is reused afterwards.",
    "generate.needSkin": "Upload or choose a skin first",
    "generate.needBlocks": "Select at least one block",
    "generate.needFull": "Select at least one full block in the palette",
    "generate.done": "Done · {blocks} blocks",
    "generate.failed": "Generation failed",
    "generate.cancelled": "Generation cancelled",

    "stats.size": "Size",
    "stats.blocks": "Blocks",
    "stats.types": "Types",
    "stats.pose": "Pose",
    "screenshot.label": "Screenshot",
    "screenshot.saved": "Screenshot saved",
    "screenshot.fail": "Screenshot failed: {error}",

    "empty.title": "Upload a skin, forge your dragon",
    "empty.desc": "The result appears here as a 3D block model, with Litematica downloads.",
    "viewer.init": "Initializing 3D renderer…",
    "viewer.loadingInit": "Loading 3D renderer; the first texture atlas build may take a while…",
    "viewer.ready": "Renderer ready",
    "viewer.modPack": "Loading mod resource pack…",
    "viewer.webgl": "This browser cannot create a WebGL context. Enable hardware acceleration or switch browsers.",
    "viewer.secure": "Resource pack verification requires HTTPS or localhost (crypto.subtle unavailable)",
    "viewer.timeout": "3D renderer initialization timed out (possibly out of memory)",
    "viewer.notReady": "3D renderer is not ready yet",
    "viewer.incomplete": "3D renderer initialization did not complete",
    "viewer.loadTimeout": "3D block mesh build timed out",
    "viewer.building": "Building 3D model…",
    "viewer.buildingPct": "Building 3D model… {pct}%",
    "viewer.grid": "Building block mesh…",
    "viewer.syncMod": "Syncing mod block textures…",
    "viewer.modFail": "Failed to load mod resource pack: {error}",
    "viewer.loadFail": "3D view failed: {error}",
    "viewer.loadFailShort": "3D view failed; downloads are still available",
    "viewer.initFail": "3D renderer initialization failed",
    "viewer.disabled": "3D view disabled; schematic downloads are still available",
    "viewer.badge": "Drag to rotate · scroll to zoom",
    "progress.preparing": "Preparing…",
    "progress.title": "Generating…",
    "progress.cancel": "Cancel",
    "progress.done": "Done",
    "progress.viewer": "Building 3D view…",
    "progress.engineInit": "Loading Python runtime…",
    "progress.runtime": "Loading Python runtime…",
    "progress.packages": "Loading numpy / Pillow…",
    "progress.ready": "Engine ready",
    "progress.writing": "Writing input files…",
    "progress.generating": "Voxelizing and matching blocks…",
    "footer.note": "Generation powered by the locally patched dragon_statue_generator",
  },
};

const params = new URLSearchParams(window.location.search);
const queryLang = params.get("lang");
const stored = (() => {
  try {
    return localStorage.getItem("df-lang");
  } catch {
    return null;
  }
})();
const browserZh = (navigator.language || "").toLowerCase().startsWith("zh");

let lang =
  queryLang === "zh" || queryLang === "en"
    ? queryLang
    : stored === "zh" || stored === "en"
      ? stored
      : browserZh
        ? "zh"
        : "en";

const listeners = new Set();

export function getLang() {
  return lang;
}

export function setLang(next) {
  const value = next === "en" ? "en" : "zh";
  if (value === lang) return;
  lang = value;
  try {
    localStorage.setItem("df-lang", lang);
  } catch {
    /* ignore */
  }
  document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  applyStatic();
  for (const listener of listeners) listener(lang);
}

export function onLangChange(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function t(key, vars) {
  let text = DICT[lang]?.[key] ?? DICT.zh[key] ?? key;
  if (vars) {
    for (const [name, value] of Object.entries(vars)) {
      text = text.replaceAll(`{${name}}`, String(value));
    }
  }
  return text;
}

export function entryLabel(entry) {
  if (lang === "zh" && entry?.labelZh) return entry.labelZh;
  return entry?.label || entry?.id || "";
}

export function applyStatic(root = document) {
  document.title = t("app.title");
  for (const node of root.querySelectorAll("[data-i18n]")) {
    node.textContent = t(node.dataset.i18n);
  }
  for (const node of root.querySelectorAll("[data-i18n-placeholder]")) {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  }
  for (const node of root.querySelectorAll("[data-i18n-title]")) {
    node.title = t(node.dataset.i18nTitle);
  }
  const toggle = root.querySelector("#langToggle");
  if (toggle) {
    toggle.textContent = t("lang.toggle");
    toggle.title = t("lang.title");
    toggle.setAttribute("aria-label", t("lang.title"));
  }
}

document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
