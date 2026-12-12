# Dragon Forge

**Live Demo:** [https://dragonforge.2721391079.workers.dev
](https://dragonforge.2721391079.workers.dev
)

[English](#english) | [中文](#中文)

---

<a id="english"></a>

## English

**Dragon Forge** is a 100% browser-based Minecraft **Dragon Survival** statue generator. Upload a dragon skin texture, choose a body type, pose, and block palette, preview the voxelized result in 3D, and export it as a `.litematic` or `.nbt` schematic — all computed locally in your browser without uploading any files to a server.

### Features

- **100% Client-Side Processing**: Powered by **Pyodide** (`numpy` + `Pillow`) running inside a Web Worker. Your skins, models, and mod files never leave your device.
- **Body Types & Poses**:
  - 5 Dragon Survival body types: `center`, `east`, `west`, `north`, `south`.
  - 4 pose modes: `spread` (wings open), `rest` (bind pose), `statue_pose` presets, and `animation` frame scrubbing along a timeline.
- **Customizable Block Palette & Mod Support**:
  - Searchable palette covering full blocks, slabs, and stairs (with toggles to disable stairs/slabs).
  - Optional third-party Minecraft mod `.jar` parser that extracts mod blocks and textures directly into the palette and 3D preview.
- **Custom Models & Animations**: Supports custom `.geo.json` models and `.json` animation files in addition to the built-in Dragon Survival assets.
- **Interactive 3D Preview & Export**:
  - Real-time 3D block preview powered by [`schematic-renderer`](https://github.com/schem-at/schematic-renderer) and `three`.
  - Export as `.litematic`, `.nbt` (targeting Minecraft `1.21.1`, `1.21`, or `1.20.1`), or capture a PNG screenshot.
- **Bilingual UI**: Built-in English and Chinese (`EN` / `中文`) interface toggle.

### Tech Stack

- **Build Tool**: Vite 6
- **3D Rendering**: `schematic-renderer`, `three`, `fflate`
- **Voxelization Engine**: Python (`public/py/generator.py`) executed in browser via Pyodide (`v0.27.7`)

### Local Development

**Prerequisites:** Node.js 20+

```bash
npm install
npm run dev
```

Build for production:

```bash
npm run build
npm run preview
```

> **Note:** On the first generation, the browser downloads the Pyodide runtime, `numpy`, and `Pillow` (~15 MB) from `cdn.jsdelivr.net`, then caches/reuses the engine for subsequent runs.

### Credits & License

- Dragon Survival models & animations © DragonSurvivalTeam
- 3D schematic preview powered by [`schematic-renderer`](https://www.google.com/url?sa=E&source=gmail&q=https://github.com/schem-at/schematic-renderer)
- Licensed under the **ISC** License.

---

## 中文

**Dragon Forge（龙雕像工坊）** 是一个完全在浏览器本地运行的 Minecraft **Dragon Survival（龙之生存）** 雕像生成器。上传龙皮肤纹理后，可自由选择体型、姿态与方块清单，在网页中实时 3D 预览体素化结果，并导出为 `.litematic` 或 `.nbt` 投影文件——所有计算均在本地完成，不上传任何文件到服务器。

### 功能特性

- **纯前端本地计算**：基于 Web Worker 中的 **Pyodide**（`numpy` + `Pillow`）运行生成逻辑，皮肤、模型与模组文件不会离开本地设备。
- **多种体型与姿态**：
- 支持 5 种 Dragon Survival 体型：`center`、`east`、`west`、`north`、`south`。
- 支持 4 种姿态来源：`spread`（展翅展示）、`rest`（绑定姿态）、`statue_pose`（雕像预设）以及 `animation`（可拖动时间轴选取任意动画帧）。

- **自定义方块清单与第三方模组支持**：
- 支持按方块 ID / 名称搜索筛选，支持完整方块、半砖与台阶（可单独禁用台阶或半砖）。
- 可选上传第三方模组 `.jar`，自动解析其中的完整方块、半砖、台阶及贴图并同步至 3D 预览。

- **自定义模型与动画**：除内置 Dragon Survival 资源外，还支持在高级选项中上传自定义 `.geo.json` 模型与 `.json` 动画文件。
- **3D 预览与多格式导出**：
- 使用 [`schematic-renderer`](https://www.google.com/url?sa=E&source=gmail&q=https://github.com/schem-at/schematic-renderer) 与 `three` 提供交互式 3D 方块预览。
- 支持导出 `.litematic`、`.nbt`（可选目标版本 Minecraft `1.21.1` / `1.21` / `1.20.1`）以及预览截图。

- **中英双语界面**：右上角支持一键切换中文 / English。

### 技术栈

- **构建工具**：Vite 6
- **3D 渲染与压缩**：`schematic-renderer`、`three`、`fflate`
- **体素化引擎**：Python（`public/py/generator.py`），通过浏览器端 Pyodide（`v0.27.7`）执行

### 本地开发

**环境要求：** Node.js 20+

```bash
npm install
npm run dev
```

生产构建与本地预览：

```bash
npm run build
npm run preview
```

> **提示：** 首次点击生成时，浏览器会从 `cdn.jsdelivr.net` 加载 Pyodide 运行时及 `numpy` / `Pillow`（约 15 MB），之后将直接复用已加载的引擎。

### 致谢与协议

- Dragon Survival 模型与动画 © DragonSurvivalTeam
- 3D 预览由 [`schematic-renderer`](https://www.google.com/url?sa=E&source=gmail&q=https://github.com/schem-at/schematic-renderer) 驱动
- 本项目基于 **ISC** 协议开源。
