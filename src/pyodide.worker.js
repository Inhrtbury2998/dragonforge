/* Runs the Python statue generator inside Pyodide, entirely in the browser. */
const PYODIDE_VERSION = "v0.27.7";
const PYODIDE_BASE = `https://cdn.jsdelivr.net/pyodide/${PYODIDE_VERSION}/full/`;

let pyodide = null;
let enginePromise = null;
let runBridge = null;
let initialized = false;

const post = (type, payload = {}, transfer = []) =>
  self.postMessage({ type, ...payload }, transfer);

async function ensureEngine(generatorSource, bridgeSource) {
  if (enginePromise) return enginePromise;
  enginePromise = (async () => {
    post("status", { phase: "runtime", message: "下载 Pyodide 运行时…" });
    const { loadPyodide } = await import(/* @vite-ignore */ `${PYODIDE_BASE}pyodide.mjs`);
    pyodide = await loadPyodide({ indexURL: PYODIDE_BASE });

    pyodide.setStdout({
      batched: (line) => post("log", { message: line }),
    });
    pyodide.setStderr({
      batched: (line) => post("log", { message: line }),
    });

    post("status", { phase: "packages", message: "加载 numpy / Pillow…" });
    await pyodide.loadPackage(["numpy", "pillow"]);

    pyodide.FS.mkdirTree("/tmp/df/py");
    pyodide.FS.writeFile("/tmp/df/py/generator.py", generatorSource);
    pyodide.FS.writeFile("/tmp/df/py/web_run.py", bridgeSource);

    await pyodide.runPythonAsync(`
import sys
sys.path.insert(0, "/tmp/df/py")
import web_run as _web_run

def run_bridge(config_json):
    return _web_run.run(config_json)
`);

    runBridge = pyodide.globals.get("run_bridge");
    initialized = true;
    post("ready", { version: PYODIDE_VERSION });
  })().catch((error) => {
    enginePromise = null;
    post("error", {
      stage: "engine",
      message: `Python 引擎初始化失败：${error?.message || error}`,
      hint: "首次使用需要联网从 jsDelivr 加载 Pyodide、numpy 与 Pillow。请检查网络后重试。",
    });
    throw error;
  });
  return enginePromise;
}

self.onmessage = async (event) => {
  const msg = event.data || {};
  if (msg.type === "init") {
    try {
      await ensureEngine(msg.generatorSource, msg.bridgeSource);
      post("status", { phase: "ready", message: "引擎就绪" });
    } catch {
      /* error already posted */
    }
    return;
  }

  if (msg.type === "generate") {
    try {
      if (!initialized) {
        await ensureEngine(msg.generatorSource, msg.bridgeSource);
      }
      const run = msg.run;
      pyodide.FS.mkdirTree(`/tmp/df/runs/${run.id}`);
      pyodide.FS.mkdirTree("/tmp/df/out");

      post("status", { phase: "writing", message: "写入输入文件…" });
      for (const file of run.files) {
        if (file.text != null) {
          pyodide.FS.writeFile(file.path, file.text);
        } else {
          pyodide.FS.writeFile(file.path, new Uint8Array(file.data));
        }
      }

      post("status", { phase: "generating", message: "开始体素化与材质匹配…" });
      const resultJson = runBridge(JSON.stringify(run.config));
      const result = JSON.parse(resultJson);

      if (!result.ok) {
        post("error", {
          stage: "generate",
          message: result.error || "生成失败",
          hint: "请检查皮肤、模型或动画文件是否与 Dragon Survival 模型格式一致。",
        });
        return;
      }

      const summary = result.summary;
      const fs = pyodide.FS;
      const litematic = fs.readFile(summary.litematic).slice();
      const nbt = fs.readFile(summary.nbt).slice();
      const previewPath = summary.preview_litematic;
      const preview = previewPath ? fs.readFile(previewPath).slice() : null;

      const transfers = [litematic.buffer, nbt.buffer];
      if (preview) transfers.push(preview.buffer);
      post(
        "done",
        {
          summary,
          litematic: litematic.buffer,
          nbt: nbt.buffer,
          previewLitematic: preview ? preview.buffer : null,
        },
        transfers
      );

      // Keep the engine, drop per-run inputs/outputs.
      for (const file of run.files) {
        try { fs.unlink(file.path); } catch {}
      }
      try { fs.unlink(summary.litematic); } catch {}
      try { fs.unlink(summary.nbt); } catch {}
      if (previewPath) {
        try { fs.unlink(previewPath); } catch {}
      }
    } catch (error) {
      console.error(error);
      post("error", {
        stage: "generate",
        message: `${error?.name || "Error"}: ${error?.message || error}`,
        hint: "如果是内存不足，请减少批次或刷新页面后重试。",
      });
    }
  }
};
