const cache = new Map();

function collectMaxTime(value, acc) {
  if (!value || typeof value !== "object") return acc;
  for (const [key, child] of Object.entries(value)) {
    const asNumber = Number(key);
    if (key.trim() !== "" && Number.isFinite(asNumber)) {
      acc.max = Math.max(acc.max, asNumber);
    }
    if (child && typeof child === "object") {
      collectMaxTime(child, acc);
    }
  }
  return acc;
}

export function parseAnimationSet(json) {
  const animations = json?.animations;
  if (!animations || typeof animations !== "object") {
    throw new Error("JSON 中没有 animations 字段");
  }
  const entries = Object.entries(animations).map(([name, data]) => {
    const acc = { max: 0 };
    collectMaxTime(data?.bones || {}, acc);
    collectMaxTime(data?.particle_effects || {}, acc);
    collectMaxTime(data?.sound_effects || {}, acc);
    const declared = Number(data?.animation_length);
    const duration = Math.max(
      Number.isFinite(declared) ? declared : 0,
      acc.max,
      name === "idle" ? 2 : 0
    );
    return {
      name,
      duration: Math.max(0.01, duration),
      loop: Boolean(data?.loop),
      bones: Object.keys(data?.bones || {}).length,
    };
  });

  const statuePoses = entries
    .filter((entry) => entry.name.startsWith("statue_pose"))
    .sort((a, b) => {
      const na = Number(a.name.split("_").pop());
      const nb = Number(b.name.split("_").pop());
      if (Number.isFinite(na) && Number.isFinite(nb)) return na - nb;
      return a.name.localeCompare(b.name);
    });

  return {
    entries,
    byName: new Map(entries.map((entry) => [entry.name, entry])),
    statuePoses,
    defaultAnimation:
      entries.find((e) => e.name === "fly_idle") ||
      entries.find((e) => e.name === "idle") ||
      entries[0] ||
      null,
  };
}

export async function loadBodyAnimations(body) {
  if (cache.has(body)) return cache.get(body);
  const promise = fetch(
    new URL(`assets/anim/dragon_${body}.json`, document.baseURI)
  ).then(async (response) => {
    if (!response.ok) throw new Error(`无法载入 ${body} 的内置动画`);
    const text = await response.text();
    const json = JSON.parse(text);
    return { json, parsed: parseAnimationSet(json), text };
  });
  cache.set(body, promise);
  return promise;
}

export function readAnimationFile(file) {
  return file.text().then((text) => {
    let json;
    try {
      json = JSON.parse(text);
    } catch {
      throw new Error("动画 JSON 解析失败");
    }
    const parsed = parseAnimationSet(json);
    return { json, parsed, text };
  });
}
