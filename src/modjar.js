/**
 * 从第三方 Minecraft mod jar 中提取可用于雕像的方块：
 *   - 完整方块（blockstate + 全尺寸 cube 模型）
 *   - 半砖（*_slab）
 *   - 台阶（*_stairs）
 *
 * 同时生成一个最小资源包：
 *   - 把 mod 模型及其父模型“拍平”为自带 elements 的模型
 *   - 把 mod 贴图重挂到 assets/minecraft/textures/block/ 下，
 *     因为 schematic-renderer 的图集只收集 minecraft 命名空间的方块贴图
 */
import { strFromU8, strToU8, unzipSync, zipSync } from "fflate";
import { t } from "./i18n.js";

const MAX_JAR_BYTES = 160 * 1024 * 1024;
const MAX_BLOCKS = 600;
const MAX_PACK_BYTES = 120 * 1024 * 1024;
const VANILLA_PACK_URL = "assets/pack.zip";

const TEXTURE_PRIORITY = ["all", "side", "top", "bottom", "end", "front"];

// 低于该 Alpha 的像素视为“透明/半透明”。留一点余量，避免个别导出工具
// 产生的 254 噪声把完全不透明的方块误判掉。
const MIN_OPAQUE_ALPHA = 250;

let vanillaEntriesPromise = null;

function loadVanillaEntries() {
  if (!vanillaEntriesPromise) {
    vanillaEntriesPromise = fetch(new URL(VANILLA_PACK_URL, document.baseURI))
      .then((response) => {
        if (!response.ok) throw new Error(t("mod.readingVanilla"));
        return response.arrayBuffer();
      })
      .then((buffer) => unzipSync(new Uint8Array(buffer)))
      .catch((error) => {
        vanillaEntriesPromise = null;
        throw error;
      });
  }
  return vanillaEntriesPromise;
}

function parseResourceId(value, fallbackNs = "minecraft") {
  if (typeof value !== "string" || !value) return null;
  const idx = value.indexOf(":");
  if (idx === -1) return { ns: fallbackNs, path: value };
  return { ns: value.slice(0, idx), path: value.slice(idx + 1) };
}

function idKey(id) {
  return `${id.ns}:${id.path}`;
}

function decodeJson(bytes) {
  try {
    return JSON.parse(strFromU8(bytes));
  } catch {
    return null;
  }
}

function humanize(name) {
  return name
    .split("_")
    .filter(Boolean)
    .map((word) => word[0].toUpperCase() + word.slice(1))
    .join(" ");
}

function collectModelRefs(value, out) {
  if (!value || typeof value !== "object") return;
  if (Array.isArray(value)) {
    for (const item of value) collectModelRefs(item, out);
    return;
  }
  for (const [key, child] of Object.entries(value)) {
    if (key === "model" && typeof child === "string") {
      out.push(child);
    } else {
      collectModelRefs(child, out);
    }
  }
}

function classifyKind(name) {
  if (name.endsWith("_stairs")) return "stairs";
  if (name.endsWith("_slab")) return "slab";
  return "full";
}

function hashSample(bytes, seed) {
  let h = seed >>> 0;
  for (let i = 0; i < bytes.length; i += 7) {
    h ^= bytes[i];
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

function hashString(value) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < value.length; i += 1) {
    h ^= value.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0).toString(16).padStart(8, "0");
}

function elementsBounds(elements) {
  const min = [16, 16, 16];
  const max = [0, 0, 0];
  let seen = false;
  for (const el of elements) {
    if (!Array.isArray(el.from) || !Array.isArray(el.to)) continue;
    seen = true;
    for (let i = 0; i < 3; i += 1) {
      min[i] = Math.min(min[i], Number(el.from[i]));
      max[i] = Math.max(max[i], Number(el.to[i]));
    }
  }
  return seen ? { min, max } : null;
}

function isFullCube(elements) {
  const bounds = elementsBounds(elements);
  if (!bounds) return false;
  return (
    bounds.min.every((v) => v <= 0.01) &&
    bounds.max.every((v) => v >= 15.99)
  );
}

/**
 * 解析贴图：返回平均颜色，并检测贴图是否含透明/半透明像素。
 *
 * 不使用 drawImage 缩放，而是按原始像素 1:1 读取，避免缩放插值把边缘
 * Alpha 抹平或凭空制造半透明像素。动态贴图（竖向多帧长条）只检查首帧。
 */
async function inspectPng(bytes) {
  const blob = new Blob([bytes], { type: "image/png" });
  const bitmap = await createImageBitmap(blob, { premultiplyAlpha: "none" });
  try {
    let width = bitmap.width;
    let height = bitmap.height;
    if (height > width && height % width === 0) {
      height = width; // 动画长条：只取首帧
    }
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d", { willReadFrequently: true });
    ctx.drawImage(bitmap, 0, 0, width, height, 0, 0, width, height);
    const data = ctx.getImageData(0, 0, width, height).data;
    let r = 0;
    let g = 0;
    let b = 0;
    let n = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] < MIN_OPAQUE_ALPHA) {
        return { transparent: true, rgb: null };
      }
      r += data[i];
      g += data[i + 1];
      b += data[i + 2];
      n += 1;
    }
    if (!n) return { transparent: true, rgb: null };
    return {
      transparent: false,
      rgb: [Math.round(r / n), Math.round(g / n), Math.round(b / n)],
    };
  } finally {
    bitmap.close?.();
  }
}

export async function parseModJar(file, onProgress = () => {}, options = {}) {
  if (!file) throw new Error(t("mod.noJar"));
  if (file.size > MAX_JAR_BYTES) {
    throw new Error(t("mod.tooLarge"));
  }
  const maxBlocks = options.unlimited
    ? Infinity
    : Number.isFinite(options.maxBlocks) && options.maxBlocks > 0
      ? options.maxBlocks
      : MAX_BLOCKS;

  onProgress(t("mod.unzip"));
  const raw = new Uint8Array(await file.arrayBuffer());
  let entries;
  try {
    entries = unzipSync(raw);
  } catch {
    throw new Error(t("mod.badZip"));
  }

  onProgress(t("mod.loadingVanillaModels"));
  const vanillaEntries = await loadVanillaEntries();

  const blockstates = [];
  const namespaces = new Set();
  for (const [path, data] of Object.entries(entries)) {
    const match = path.match(/^assets\/([^/]+)\/blockstates\/([^/]+)\.json$/);
    if (!match) continue;
    namespaces.add(match[1]);
    blockstates.push({
      ns: match[1],
      name: match[2],
      id: `${match[1]}:${match[2]}`,
      path,
      data,
    });
  }
  if (!blockstates.length) {
    throw new Error(t("mod.noBlockstates"));
  }
  blockstates.sort((a, b) => a.id.localeCompare(b.id));

  // 内容指纹：写入预览方块 ID，避免不同版本/不同 mod 的材质包互相覆盖。
  let packTag;
  if (window.crypto?.subtle) {
    const digest = await window.crypto.subtle.digest("SHA-256", raw);
    packTag = Array.from(new Uint8Array(digest).slice(0, 6), (byte) =>
      byte.toString(16).padStart(2, "0")
    ).join("");
  } else {
    const head = raw.subarray(0, Math.min(raw.length, 65536));
    const tail = raw.subarray(Math.max(0, raw.length - 65536));
    const seed =
      hashSample(head, 2166136261) ^ raw.length ^ blockstates.length;
    packTag = `${hashSample(tail, seed)
      .toString(16)
      .padStart(8, "0")}${(seed >>> 0).toString(16).padStart(8, "0")}`.slice(
      0,
      12
    );
  }

  const modelCache = new Map();
  const getModel = (resourceId) => {
    const id = parseResourceId(resourceId);
    if (!id) return null;
    const key = idKey(id);
    if (modelCache.has(key)) return modelCache.get(key);
    const modPath = `assets/${id.ns}/models/${id.path}.json`;
    let data = entries[modPath];
    let fromJar = Boolean(data);
    if (!data && id.ns === "minecraft") {
      data = vanillaEntries[modPath];
    }
    const json = data ? decodeJson(data) : null;
    const result = json ? { ...id, key, json, fromJar } : null;
    modelCache.set(key, result);
    return result;
  };

  /**
   * 沿 parent 链合并 textures，并取最近的 elements。
   * 返回自带 textures + elements 的扁平模型，避免跨资源包继承问题。
   */
  const flattenModel = (resourceId) => {
    const chain = [];
    const seen = new Set();
    let current = getModel(resourceId);
    while (current && !seen.has(current.key)) {
      seen.add(current.key);
      chain.push(current);
      if (!current.json.parent) break;
      current = getModel(current.json.parent);
    }
    if (!chain.length) return null;

    const textures = {};
    for (let i = chain.length - 1; i >= 0; i -= 1) {
      const block = chain[i].json.textures;
      if (!block || typeof block !== "object") continue;
      for (const [key, value] of Object.entries(block)) {
        if (typeof value === "string") textures[key] = value;
      }
    }
    const resolveVar = (value, depth = 0) => {
      if (typeof value !== "string" || !value.startsWith("#") || depth > 8) {
        return value;
      }
      return resolveVar(textures[value.slice(1)], depth + 1);
    };
    for (const key of Object.keys(textures)) {
      textures[key] = resolveVar(textures[key]);
    }

    const holder = chain.find(
      (model) =>
        Array.isArray(model.json.elements) && model.json.elements.length
    );
    if (!holder) return null;
    // 新版 Forge/NeoForge 用 render_type 声明渲染阶段；translucent
    // 必然带透明混合，无需解码贴图即可排除。
    const renderType =
      chain.find((model) => typeof model.json.render_type === "string")?.json
        .render_type || null;
    return {
      textures,
      elements: holder.json.elements,
      owner: chain[0],
      renderType,
    };
  };

  const langEn = {};
  const langZh = {};
  for (const ns of namespaces) {
    for (const [locale, target] of [
      ["en_us", langEn],
      ["zh_cn", langZh],
    ]) {
      const data = entries[`assets/${ns}/lang/${locale}.json`];
      if (!data) continue;
      const parsed = decodeJson(data);
      if (parsed && typeof parsed === "object") Object.assign(target, parsed);
    }
  }

  const blocks = [];
  const packFiles = {};
  // 每个方块实际需要的资源包文件路径。生成完成后只按“雕像真正用到的
  // 方块”拼一个最小资源包，避免把几百个 mod 方块全部塞进渲染器图集。
  const blockFiles = new Map();
  const modelFiles = new Map();
  const textureCache = new Map();
  const copiedTextures = new Set();
  const writtenModels = new Set();
  const seenBlockIds = new Set();
  const packCache = new Map();
  let truncated = 0;

  const lookupTexture = (resourceId) => {
    const id = parseResourceId(resourceId);
    if (!id) return null;
    const path = `assets/${id.ns}/textures/${id.path}.png`;
    const bytes = entries[path] || (id.ns === "minecraft" ? vanillaEntries[path] : null);
    if (!bytes) return null;
    return { id, path, bytes, fromJar: Boolean(entries[path]) };
  };

  const inspectTexture = async (tex) => {
    if (textureCache.has(tex.path)) return textureCache.get(tex.path);
    let info;
    try {
      info = await inspectPng(tex.bytes);
    } catch {
      // 无法解码的贴图无法确认是否透明，按不可用处理。
      info = { transparent: true, rgb: null };
    }
    textureCache.set(tex.path, info);
    return info;
  };

  /** 收集模型 elements 实际引用到的面贴图（忽略 particle 等未使用项）。 */
  const collectUsedTextures = (flat) => {
    const used = [];
    const seen = new Set();
    for (const element of flat.elements) {
      const faces = element?.faces;
      if (!faces || typeof faces !== "object") continue;
      for (const face of Object.values(faces)) {
        if (!face || typeof face.texture !== "string") continue;
        let value = face.texture;
        let key = "";
        if (value.startsWith("#")) {
          key = value.slice(1);
          value = flat.textures[key];
        }
        if (typeof value !== "string" || value.startsWith("#")) continue;
        if (seen.has(value)) continue;
        seen.add(value);
        used.push({ key, id: value });
      }
    }
    return used;
  };

  // mod 贴图重挂到 minecraft 命名空间，保证进入渲染器的方块图集。
  const externalizeTexture = (resourceId, targetPaths) => {
    const found = lookupTexture(resourceId);
    if (!found) return resourceId;
    if (!found.fromJar) return idKey(found.id);
    const rehostPath = `assets/minecraft/textures/block/dragonforge_${
      found.id.ns
    }_${found.id.path.replace(/\//g, "_")}.png`;
    const metaPath = `${found.path}.mcmeta`;
    if (!copiedTextures.has(rehostPath)) {
      copiedTextures.add(rehostPath);
      packFiles[rehostPath] = found.bytes;
      if (entries[metaPath]) packFiles[`${rehostPath}.mcmeta`] = entries[metaPath];
    }
    if (targetPaths) {
      targetPaths.add(rehostPath);
      if (entries[metaPath]) targetPaths.add(`${rehostPath}.mcmeta`);
    }
    return `minecraft:block/dragonforge_${found.id.ns}_${found.id.path.replace(
      /\//g,
      "_"
    )}`;
  };

  const rewriteModelRefs = (value, mapping) => {
    if (Array.isArray(value)) {
      return value.map((item) => rewriteModelRefs(item, mapping));
    }
    if (!value || typeof value !== "object") return value;
    const result = {};
    for (const [key, child] of Object.entries(value)) {
      if (key === "model" && typeof child === "string" && mapping.has(child)) {
        result[key] = mapping.get(child);
      } else {
        result[key] = rewriteModelRefs(child, mapping);
      }
    }
    return result;
  };

  const writeRenderModels = (flats, renderMap, blockPaths) => {
    for (const { ref, flat } of flats) {
      const owner = flat.owner;
      if (!owner) continue;
      const renderPath = `dragonforge/${owner.ns}/${owner.path}`;
      renderMap.set(ref, renderPath);
      const modelPath = `assets/minecraft/models/${renderPath}.json`;
      if (writtenModels.has(renderPath)) {
        blockPaths.add(modelPath);
        for (const path of modelFiles.get(renderPath) || []) blockPaths.add(path);
        continue;
      }
      const modelPaths = new Set();
      const textures = {};
      for (const [key, value] of Object.entries(flat.textures)) {
        if (typeof value === "string" && !value.startsWith("#")) {
          textures[key] = externalizeTexture(value, modelPaths);
        }
      }
      packFiles[modelPath] = strToU8(
        JSON.stringify({ textures, elements: flat.elements })
      );
      writtenModels.add(renderPath);
      modelFiles.set(renderPath, modelPaths);
      blockPaths.add(modelPath);
      for (const path of modelPaths) blockPaths.add(path);
    }
  };

  onProgress(t("mod.scanning", { count: blockstates.length }));
  for (const state of blockstates) {
    if (blocks.length >= maxBlocks) {
      truncated = blockstates.length - blocks.length;
      break;
    }
    if (seenBlockIds.has(state.id)) continue;
    const json = decodeJson(state.data);
    if (!json) continue;
    const modelRefs = [];
    collectModelRefs(json, modelRefs);
    if (!modelRefs.length) continue;

    const flats = [];
    for (const ref of modelRefs) {
      const flat = flattenModel(ref);
      if (flat) flats.push({ ref, flat });
    }
    if (!flats.some(({ flat }) => flat.owner?.fromJar)) continue;

    const kind = classifyKind(state.name);
    if (
      kind === "full" &&
      !flats.some(({ flat }) => isFullCube(flat.elements))
    ) {
      continue;
    }

    // 只保留“所有实际使用的面贴图都不含透明像素”的方块。
    // 玻璃、树叶、冰块、栅栏、镂空雕花等只要有一个面透明，整块剔除。
    const textureRefs = [];
    let skip = false;
    for (const { flat } of flats) {
      if (
        typeof flat.renderType === "string" &&
        flat.renderType.toLowerCase().endsWith("translucent")
      ) {
        skip = true;
        break;
      }
      const used = collectUsedTextures(flat);
      if (!used.length) {
        skip = true;
        break;
      }
      textureRefs.push(...used);
    }
    if (skip) continue;

    const colorCandidates = [];
    for (const ref of textureRefs) {
      const found = lookupTexture(ref.id);
      const info = found ? await inspectTexture(found) : null;
      if (!info || info.transparent || !info.rgb) {
        skip = true;
        break;
      }
      colorCandidates.push({ key: ref.key, rgb: info.rgb });
    }
    if (skip) continue;

    colorCandidates.sort((a, b) => {
      const ia = TEXTURE_PRIORITY.indexOf(a.key);
      const ib = TEXTURE_PRIORITY.indexOf(b.key);
      return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
    });
    const rgb = colorCandidates[0].rgb;

    const renderMap = new Map();
    const blockPaths = new Set();
    writeRenderModels(flats, renderMap, blockPaths);

    // 预览投影会把 testmod:test_block 映射为
    // minecraft:dragonforge_testmod_test_block，因此这里使用唯一
    // 的 minecraft 命名空间 blockstate 路径，避免与原版方块冲突。
    const previewName = `dragonforge_${packTag}_${state.ns}_${state.name}`.replace(
      /[^a-z0-9_]/g,
      "_"
    );
    const rewritten = rewriteModelRefs(json, renderMap);
    const blockstatePath = `assets/minecraft/blockstates/${previewName}.json`;
    packFiles[blockstatePath] = strToU8(JSON.stringify(rewritten));
    blockPaths.add(blockstatePath);
    blockFiles.set(state.id, blockPaths);

    seenBlockIds.add(state.id);
    blocks.push({
      id: state.id,
      kind,
      rgb,
      label:
        langEn[`block.${state.ns}.${state.name}`] || humanize(state.name),
      labelZh:
        langZh[`block.${state.ns}.${state.name}`] ||
        langEn[`block.${state.ns}.${state.name}`] ||
        humanize(state.name),
      namespace: state.ns,
      previewId: `minecraft:dragonforge_${packTag}_${state.ns}_${state.name}`.replace(
        /[^a-z0-9_:]/g,
        "_"
      ),
    });

    onProgress(
      t("mod.parsingBlocks", {
        done: blocks.length,
        total: Math.min(blockstates.length, maxBlocks),
      })
    );
  }

  if (!blocks.length) {
    throw new Error(t("mod.none"));
  }

  const packMetaBytes = strToU8(
    JSON.stringify({
      pack: {
        pack_format: 34,
        supported_formats: [15, 34],
        description: `Dragon Forge mod blocks (${file.name})`,
      },
    })
  );

  const totalBytes = Object.values(packFiles).reduce(
    (sum, bytes) => sum + bytes.length,
    0
  );
  if (totalBytes > MAX_PACK_BYTES) {
    throw new Error(t("mod.packTooBig", { mb: Math.round(MAX_PACK_BYTES / 1024 / 1024) }));
  }

  /**
   * 按“雕像真正用到的方块 ID”构建最小资源包。
   * 不再在解析阶段打包全部 mod 方块，避免首次生成时重建整张图集卡死。
   */
  const buildPack = (usedIds = null) => {
    const wanted = usedIds ? new Set(usedIds) : null;
    const files = {};
    let included = 0;
    for (const [id, paths] of blockFiles) {
      if (wanted && !wanted.has(id)) continue;
      included += 1;
      for (const path of paths) {
        if (!files[path] && packFiles[path]) files[path] = packFiles[path];
      }
    }
    if (!included) return null;
    files["pack.mcmeta"] = packMetaBytes;
    const key = `${packTag}:${included}:${hashString(
      Object.keys(files).sort().join("\n")
    )}`;
    if (packCache.has(key)) return packCache.get(key);

    const zipped = zipSync(files, { level: 0 });
    const blob = new Blob([zipped], { type: "application/zip" });
    const file = new File([blob], `dragonforge_mod_${packTag}.zip`, {
      type: "application/zip",
    });
    const built = { file, bytes: zipped.length, blocks: included, key };
    packCache.set(key, built);
    return built;
  };

  const counts = { full: 0, slab: 0, stairs: 0 };
  for (const block of blocks) counts[block.kind] += 1;

  return {
    jarName: file.name,
    jarSize: file.size,
    blocks,
    counts,
    truncated,
    packBytes: totalBytes,
    packTag,
    buildPack,
    namespaces: Array.from(new Set(blocks.map((b) => b.namespace))),
  };
}
