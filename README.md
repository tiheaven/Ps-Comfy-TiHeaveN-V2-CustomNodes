## 更新日志 / Changelog

以下按产品、版本从高到低排列。 / Releases are grouped by product, newest first.

> UXP 插件端未开源，其更新日志一并列在节点端 README 中。 / The UXP plugin is closed source; its release notes are included here.

### ComfyUI 节点端 / ComfyUI Nodes

#### v2.0.3 — 2026-12-08

##### 中文

**ComfyUI 节点端 2.0.3**

**新增**
- .psapi 颜色参数支持 display: "color"，用于识别颜色控件。
- PSCT 面板新增“默认预设后缀”设置项。
- 默认预设支持后缀显示。

**修复**
- 修复 ComfyUI 保存工作流后导致 UXP 预设从“已选预设”重置为“默认预设”的问题。

##### English

**New**
- .psapi color parameters support display: "color" for color-control detection.
- The PSCT panel adds a Default preset suffix setting.
- The default preset now supports suffix display.

**Fixed**
- Fixed UXP resetting the selected preset to Default Preset after saving a workflow in ComfyUI.

#### v2.0.2 — 2026-12-07

##### 中文

**ComfyUI 节点端 2.0.2**

**新增**
- 新增 PSCT 分享包导出：在工作流更多菜单中选择导出，可确认包内工作流、预设和参考图，按需勾选预设，导出.psctpack 文件。
- 新增 PSCT 分享包导入：支持拖入或选择 .psctpack，预览工作流、预设和参考图，选择目标分组和预设后导入。
- 工作流列表新增“更多”菜单，集中提供复制、重命名、删除和分享包操作。

##### English

**New**
- PSCT Share Pack export: choose Export from the workflow More menu, review the bundled workflow, presets and reference images, select the presets to include, and export a .psctpack file.
- PSCT Share Pack import: drop or choose a .psctpack file, preview the workflow, presets and reference images, then select the target category and presets to import.
- A new More menu in the workflow list groups copy, rename, delete and share-pack actions.

#### v2.0.1 — 2026-12-07

##### 中文

首个 V2 节点版本：新增 PSCT 面板、工作流分组与排序、开放参数、预设、参考图、子图工作流和 V1 工作流转换。

##### English

Initial V2 node release: PSCT panel, workflow groups and ordering, exposed parameters, presets, reference images, subgraph workflows, and V1 workflow conversion.

### Photoshop UXP 插件端 / Photoshop UXP Plugin

#### v2.0.2 — 2026-12-08

##### 中文

**Photoshop 插件端 2.0.2**

**新增**
- .psapi 颜色参数支持 display: "color"，用于识别颜色控件。
- 新增颜色选择控件。
- 默认预设支持后缀显示。
- 支持识别节点动态输入组，避免误报缺少输入。

**修复**
- 修复 ComfyUI 保存工作流后导致 UXP 预设从“已选预设”重置为“默认预设”的问题。

##### English

**New**
- .psapi color parameters support display: "color" for color-control detection.
- Added a color picker control.
- The default preset now supports suffix display.
- Recognize dynamic node input groups to avoid false missing-input warnings.

**Fixed**
- Fixed UXP resetting the selected preset to Default Preset after saving a workflow in ComfyUI.

#### v2.0.1 — 2026-12-07

##### 中文

**Photoshop 插件端 2.0.1**

**新增**
- 重新开发的 V2 原生插件：通过 API 直连 ComfyUI，可与 V1 版本同时安装、同时使用；核心流程无需打开 ComfyUI 网页。
- 工作流保存自动同步：在 ComfyUI 保存后自动推送到 PS 面板，无需手动刷新；仍保留手动刷新入口。
- 节点级开放参数与可见性：在节点上方的 PSCT 按钮中选择开放参数，并支持按节点显示、忽略和默认忽略。
- 参数预设升级：预设同时保存参数值和节点显隐状态，加载时一并恢复。
- 任务状态与队列：在 PS 面板随时查看执行进度、队列及内存/显存占用，不用再切到 ComfyUI 网页操作；支持中止当前任务、中止全部任务和释放模型/缓存。
- 任务卡新增步骤计时与总计时：每一步执行都会显示耗时，任务结束时显示总用时，方便快速定位耗时较长的步骤。
- 参考图支持收藏星标：参考图列表会同时读取 reference 与 favorite，收藏图片显示星标，手动放入 favorite 的图片也会自动出现。
- 预设可保存和引用参考图：保存时把参考图收藏到 favorite，加载预设时自动恢复；预设中没有的参考图会被清空。
- 设置界面增加日志目录展示，定位插件问题时可以直接查看日志位置。
- 设置页新增“重启 ComfyUI 服务器”按钮，可在插件内直接重启并等待服务恢复，无需手动关闭控制台。
- 多服务器与独立 API Key：每台 ComfyUI 服务器单独保存地址和 API Key，不再共用公共 Key；启动后自动恢复上次使用的服务器和工作流。
- 选区扩展与连续抽卡：选区扩展支持无、小、中、大、全图快速选择；选区内容未变化时复用上次上传结果，避免重复上传。
- 批次执行与图层组：支持一次执行多批任务，多批返图自动创建图层组，并在返图时自动避开剪切蒙版。
- Photoshop 动作快捷键：可用 Photoshop 动作记录执行流程并绑定快捷键，之后按快捷键即可执行当前工作流。
- 子图工作流：支持 ComfyUI 子图，并可将子图内部节点的开放参数映射到外层节点，在 Photoshop 面板中直接调整。
- 参考图重新打开：参考图支持选区上传、收藏到 favorite，并可重新打开到 Photoshop；预设加载时自动恢复。

**改进**
- 图像传输改造：兼容 8/16/32 位图像，分块上传并显示进度，PNG 编码更快，相同选区自动复用上传。
- 开放参数体验完善：参考图上传与选项、提示词历史、种子固定/随机/递增/递减、数字输入与拖动调整。
- 界面全面重做：新的任务卡、工作流列表、参数面板和三语界面，并针对 Photoshop 面板的弹窗、滚动和控件限制做了兼容。
- 优化工作流保存后的无感刷新：重载前记录当前开放参数和参考图，重载后恢复仍然有效的值，减少重新填写。
- 优化文生图模式适配，扩展无主图工作流的使用体验。
- 完善错误提示：捕获 ComfyUI 节点校验错误，直接显示具体节点、参数和原因。
- 提示词历史保留数量：自动保存最近提示词，并可在设置中调整保留数量。
- 内存控制优化：任务结束、中止或切换工作流后及时释放临时图像与缓存，降低长时间使用时的内存占用。

**修复**
- 解决部分 ComfyUI 版本下工作流无法在 PS 端运行的问题，并保留详细日志便于排查。
- 修复队列标签重叠、空分组导致当前工作流被清空、文字控件无法禁用等问题。
- 修复切换 ComfyUI 服务器后 WebSocket 连接没有正确重建的问题。
- 修复选区越界导致图像异常的问题。
- 使用 ComfyUI 原生 API 导出工作流，修复部分 ComfyUI 版本保存工作流后无法运行的兼容问题。

**兼容**
- V1 与 V2 可以同时安装、同时使用；支持一键转换 V1 工作流，并支持 ComfyUI Nodes 2.0。
- 兼容 ComfyUI-DD-Translation：中文环境下开放参数名称自动调用语言包；解决与 aigodlike-comfyui-translation 的冲突，开放节点不再依赖节点命名。

##### English

**New**
- Rebuilt V2 native plugin: connects directly to ComfyUI over the API and can be installed and used alongside V1; core workflows no longer require the ComfyUI web UI.
- Automatic workflow sync: saving in ComfyUI pushes the workflow to the Photoshop panel without a manual refresh, while the refresh button remains available.
- Node-level exposed parameters and visibility: choose exposed parameters from the PSCT button above a node, with per-node show, ignore and default-ignore controls.
- Upgraded presets: parameter values and node visibility are saved together and restored when the preset is loaded.
- Task status and queue: check progress, queue, RAM/VRAM usage from the Photoshop panel without switching to the ComfyUI web UI; stop the current task, stop all tasks, and release models/cache.
- Step and total timings in the task card: each execution step now shows its elapsed time, and the total runtime is shown when the task finishes, making slow steps easy to identify.
- Favorite references: the list reads both reference and favorite, marks favorites with a star, and automatically picks up images copied into favorite manually.
- Presets can save and restore reference images: selected references are copied to favorite when saving and restored when loading; references not present in the preset are cleared.
- The settings page now shows the plugin log directory so users can locate logs directly.
- The settings page now includes a Restart ComfyUI Server button, so you can restart ComfyUI from the plugin and wait for it to come back without closing the console manually.
- Multiple servers with independent API keys: each ComfyUI server stores its own address and API key instead of sharing one public key. The last server and workflow are restored on startup.
- Selection expansion and rapid iteration: choose none, small, medium, large or full-canvas expansion. When the selection is unchanged, the previous upload is reused to avoid uploading again.
- Batch runs and layer groups: run multiple batches at once, group returned images into layers, and automatically avoid clipping masks.
- Photoshop action shortcuts: record the run as a Photoshop action, bind a shortcut, and execute the current workflow with that shortcut.
- Subgraph workflows: support ComfyUI subgraphs and map exposed parameters from inner nodes to the outer subgraph node for direct adjustment in Photoshop.
- Reopen reference images: upload selections as references, save them to favorite, reopen them in Photoshop, and restore them with presets.

**Improved**
- Reworked image transfer: supports 8/16/32-bit images, chunked uploads with progress, faster PNG encoding, and automatic reuse of identical selections.
- Improved exposed-parameter experience: reference image uploads and options, prompt history, fixed/random/increment/decrement seed modes, numeric input and drag adjustment.
- Complete UI refresh: new task card, workflow list, parameter panel and trilingual interface, adapted to Photoshop panel dialogs, scrolling and control limitations.
- Improved seamless refresh after saving a workflow: current exposed parameters and references are captured before reload and restored when still valid, reducing re-entry.
- Improved text-to-image workflow support and the experience of workflows without a main input image.
- Improved error messages: ComfyUI node validation errors now show the specific node, parameter and reason.
- Prompt history retention: recent prompts are saved automatically, and the number retained can be configured.
- Improved memory control: temporary images and caches are released promptly after a task finishes, is stopped, or when switching workflows, reducing memory use during long sessions.

**Fixed**
- Fixed workflows failing to run in Photoshop on some ComfyUI versions, with detailed logs for diagnosis.
- Fixed overlapping queue labels, empty groups clearing the current workflow, and text controls not being disabled.
- Fixed WebSocket connections not being recreated correctly after switching ComfyUI servers.
- Fixed image artifacts caused when a selection crossed the canvas boundary.
- Use the native ComfyUI API to export workflows, fixing compatibility issues where workflows saved by some ComfyUI versions could not run.

**Compatibility**
- V1 and V2 can be installed and used side by side, with one-click V1 workflow conversion and ComfyUI Nodes 2.0 support.
- ComfyUI-DD-Translation compatibility: exposed parameter names use its language packs in Chinese, and the conflict with aigodlike-comfyui-translation is resolved so exposed nodes no longer depend on node names.

# Ps-Comfy-TiHeaveN V2 · ComfyUI 节点

Ps-Comfy-TiHeaveN V2 由 ComfyUI 节点端和 Photoshop UXP 插件组成，需要两端配合使用。

它把 ComfyUI 的工作流接入 Photoshop，主要用于局部重绘：PS 插件负责把选区送入 ComfyUI，节点端自动扩展选区边界以提高参考一致性，并支持采样器实时预览、智能对象返图和蒙版生成。

在 Photoshop 中高效使用 ComfyUI：支持多图参考，并可在 Photoshop 内实时预览 K-Sampler 采样过程；也支持通过 API 调用 Nano Banana Pro（Google Gemini）等模型。无需登录 ComfyUI，即可通过 API 生成图像；任何工作流经过简单改造后，都可以在 Photoshop 中调用。

通常情况下，只要工作流能在 ComfyUI 中正常跑通，只需标记起点和终点、按需开放参数，就能快速改造成 PSCT 工作流，在 Photoshop 中直接调用。

## 插件原理

PSCT 不是在 Photoshop 里加载 ComfyUI 的网页前端。

Photoshop UXP 插件本身就是一个独立的迷你 ComfyUI 客户端：它直接连接正在运行的 ComfyUI 服务端，完成工作流选择、参数提交、采样预览和结果接收。

可以把它理解为与 ComfyUI 浏览器端同级的另一个前端：

```text
ComfyUI 浏览器端：浏览器  →  ComfyUI 服务端
PSCT 插件：      Photoshop →  ComfyUI 服务端
```

因此，绘图仍然由 ComfyUI 服务端完成；Photoshop 负责发送当前选区或参考图，并接收最终图像。日常使用时，ComfyUI 只需在后台运行，保留控制台窗口即可，不需要在 Photoshop 里打开 ComfyUI 网页。

节点端负责工作流导出、开放参数、目录管理和与 PS 插件通信；安装后，ComfyUI 前端会出现 PSCT 面板，用于管理这些内容。

## 界面预览 / Preview

![PSCT 工作流示例](assets/readme/workflow-graph.webp)

*PSCT 工作流：起点、开放参数节点与终点。 · PSCT workflow with a start node, exposed parameter nodes, and an output node.*

![在 ComfyUI 中设置开放参数](assets/readme/comfyui-expose-params.webp)

*在 ComfyUI 中设置哪些参数开放到 Photoshop。 · Choose which ComfyUI parameters are exposed to Photoshop.*

![在 Photoshop 中执行局部重绘](assets/readme/photoshop-plugin.webp)

*在 Photoshop 中执行局部重绘，并实时查看采样进度。 · Run local retouching from Photoshop and watch sampler progress in real time.*

更多介绍、安装方式、更新日志和下载地址请访问官网：

**https://psct.tiheaven.cn/**

---

# Ps-Comfy-TiHeaveN V2 · ComfyUI Nodes

Ps-Comfy-TiHeaveN V2 consists of a ComfyUI custom node package and a Photoshop UXP plugin. Both are required.

It connects ComfyUI workflows to Photoshop, primarily for local retouching. The Photoshop plugin sends the selection to ComfyUI, while the node package automatically expands the selection boundary to improve reference consistency. It also supports real-time sampler preview, Smart Object return, and mask generation.

Use ComfyUI efficiently inside Photoshop: multi-image reference is supported, along with real-time K-Sampler preview directly in Photoshop. It can also call models such as Nano Banana Pro (Google Gemini) through APIs. You can generate images via API without logging in to ComfyUI, and any workflow can be invoked in Photoshop after simple modifications.

In most cases, any image-generation workflow that already runs correctly in ComfyUI can be adapted for PSCT with a few simple changes: mark the start and output nodes, expose the parameters you need, and invoke it directly from Photoshop.

## How it works

PSCT does not load the ComfyUI web frontend inside Photoshop.

The Photoshop UXP plugin is itself a small, independent ComfyUI client. It connects directly to the running ComfyUI server to select workflows, submit parameters, receive sampler previews, and fetch the final images.

Think of it as another frontend at the same level as the ComfyUI browser frontend:

```text
ComfyUI browser frontend: browser   → ComfyUI server
PSCT plugin:               Photoshop → ComfyUI server
```

Rendering is still performed by the ComfyUI server. Photoshop sends the current selection or reference image and receives the final image. In normal use, ComfyUI only needs to be running in the background with its console window available; you do not need to open the ComfyUI web page inside Photoshop.

The node package handles workflow export, exposed parameters, directory management, and communication with the Photoshop plugin. After installation, a PSCT panel appears in the ComfyUI frontend for managing these items.

For more information, installation, changelog, and downloads, visit the official website:

**https://psct.tiheaven.cn/**

## Built-in sample nodes / 内置示例节点

`TiHeaveN文生图示例卡`（`TiHeaveNTextSampleCard`）把输入的 latent 尺寸变成随机背景色画布，在随机位置写入文本和当前时间，并输出 `IMAGE`。它不解码 latent，适合在还没有接入模型时制作可读的文生图占位示例。

`TiHeaveN图生图示例卡`（`TiHeaveNImageSampleCard`）接收 `IMAGE` 和 `MASK`，只在 mask 区域内叠加 50% 透明度的随机颜色，并写入随机大小、随机颜色、带撞色描边的 `PSCT` 字样；mask 外像素保持原图不变，适合展示图生图的选区修改范围。

`TiHeaveNTextSampleCard` turns a latent's spatial size into a random-color image card, places the input text and current time at a random position, and outputs an `IMAGE`. It uses the latent dimensions without decoding, which makes it useful as a readable placeholder for text-to-image testing.

`TiHeaveNImageSampleCard` takes an `IMAGE` and a `MASK`, applies a random 50%-opacity color only inside the mask, and writes `PSCT` with a random size, random color and contrasting stroke. Pixels outside the mask remain untouched, making the image-to-image selection behavior easy to inspect.

---

## V2 新增与改进 / V2 Additions and Improvements

以下内容与官网「V2 新增与改进」同步。 / Mirrors the “V2 Additions and Improvements” section on the official site.

### 中文

#### Photoshop 插件端

- 原生 UXP 面板通过 API 直连 ComfyUI，核心流程无需打开浏览器前端；K 采样过程中可实时预览。
- 每个服务器独立保存 API Key，不再共用一个公共 Key。
- 自动保存最近提示词，可在设置中调整保留数量。
- 设置中可查看并复制日志目录，排查问题更方便。
- 设置中可直接重启 ComfyUI 服务器。
- 全新执行任务卡集中展示进度、队列、资源与控制项，减少纵向占用，为开放参数留出更多空间。
- 任务卡新增步骤计时与总计时：每一步执行都会显示耗时，任务结束时显示总用时，方便快速定位耗时较长的步骤。
- 插件端内存控制优化：任务结束、中止或切换工作流后及时释放临时图像与缓存，减少长时间使用时的内存占用。
- 选区扩展支持“无、小、中、大、全图”快速选择；选区内容未变时复用上次上传结果，不重复上传，方便连续抽卡。
- PNG 编码优化：2400 万像素图像也能快速编码，上传过程显示进度。
- 修复选区越界导致图像异常的问题。
- 兼容 16 位、32 位图像。
- 种子控件与 ComfyUI 对齐，支持固定、随机、递增、递减。
- 每次启动插件后会自动恢复上次使用的服务器和上次的工作流。
- 工作流无感刷新：保存后自动推送到插件并保留已修改的开放参数；分类/工作流排序、重命名和开放节点排序也会同步。
- 使用 ComfyUI 原生 API 导出，修复部分 ComfyUI 版本保存工作流后无法运行的兼容问题。
- 支持执行批次，多批次返图时自动创建图层组。
- 返图时自动避开剪切蒙版。
- 参考图支持选区上传、手动放入 favorite 目录，并可重新打开到 Photoshop；支持收藏与预设引用。
- 开放节点支持单独忽略。
- 预设可保存参数组合、开放节点启用/忽略状态和参考图；默认预设对应工作流保存时的参数，加载预设时自动恢复参考图。
- 全新支持子图工作流，并可将子图内部的开放参数映射到外层节点，在插件端直接使用。
- 解决与 aigodlike-comfyui-translation 的兼容冲突，开放节点不再依赖节点命名；同时针对中文环境优化，安装 ComfyUI-DD-Translation 后会自动调用其中的语言包，尽可能汉化开放参数名称。
- 支持用 Photoshop 动作记录执行并绑定快捷键，之后按快捷键即可执行当前工作流。

#### ComfyUI 节点端

- 内置颜色修复节点（提取自孤海大佬）和自动计算重绘尺寸节点。
- 新增 PSCT 面板，在 ComfyUI 内完成分组、工作流管理；不再需要改文件夹或用序号命名排序。
- 开放参数通过节点上方 PSCT 按钮设置，无需手动输入或命名序号；有开放参数的节点显示 PSCT 标识。
- LoadImage 不再需要命名为 main，可直接在设置窗口指定起终点。
- 面板提供工作流校验提示。
- 支持旧版工作流一键转换为 V2，并恢复原节点名称和开放参数。
- 可从 PSCT 面板快速打开工作流；PSCT 工作流在 ComfyUI 标签页名称前显示标识。
- 外部打开的工作流设置开放参数后，可一键保存到专用目录并指定分类，插件端立即无感刷新。
- 开放参数设置窗口和 PSCT 标识兼容 Nodes 2.0。
- 支持导出与导入 PSCT 分享包，方便用户快速分享。

### English

#### Photoshop Plugin

- Native UXP panel with a direct API connection to ComfyUI; the core workflow works without opening the browser frontend, and K-sampler previews appear live.
- Each server keeps its own API key instead of sharing one common key.
- Recent prompts are saved automatically, with a configurable history limit in Settings.
- View and copy the log directory from Settings for easier troubleshooting.
- Restart the ComfyUI server directly from Settings.
- A redesigned execution task card groups progress, queue, resources and controls to reduce vertical space and leave more room for exposed parameters.
- Step and total timings in the task card: each execution step now shows its elapsed time, and the total runtime is shown when the task finishes, making slow steps easy to identify.
- Improved plugin memory control: temporary images and caches are released promptly after a task finishes, is stopped, or when switching workflows, reducing memory use during long sessions.
- Selection expansion offers None / Small / Medium / Large / Full image presets; unchanged selections reuse the previous upload instead of uploading again, which speeds up repeated runs.
- Optimized PNG encoding handles 24-megapixel images quickly, with upload progress shown.
- Fixed image corruption when a selection extends beyond the canvas.
- Supports 16-bit and 32-bit images.
- Seed control now matches ComfyUI: fixed, random, increment and decrement.
- On each launch, the plugin restores the last used server and workflow.
- Seamless workflow refresh: saved workflows are pushed to the plugin while edited exposed parameters are preserved; category/workflow ordering, renaming and exposed-node ordering also update automatically.
- Uses ComfyUI's native API export and fixes workflows that failed to run after saving in some ComfyUI versions.
- Supports execution batches and automatically creates layer groups for multi-batch results.
- Returned images automatically avoid clipping masks.
- Reference images support selection uploads, manual files placed in the favorite folder, and reopening in Photoshop; favorites and presets can reference them.
- Exposed nodes can be ignored individually.
- Presets can store parameter combinations, exposed-node enabled/ignored states and reference images; the default preset matches the workflow's saved values, and loading a preset restores its references.
- Full subgraph support: exposed parameters inside a subgraph can be mapped to the outer node and used directly from the plugin.
- Resolved the compatibility conflict with aigodlike-comfyui-translation; exposed nodes no longer depend on node names. Chinese localization is also improved—when ComfyUI-DD-Translation is installed, its language packs are used to localize exposed parameter names as much as possible.
- Record an execution with a Photoshop Action and assign a shortcut; press the shortcut to run the current workflow.

#### ComfyUI Nodes

- Built-in color repair node (ported from 孤海) and automatic repaint-size calculation node.
- A new PSCT panel handles groups and workflow management inside ComfyUI; no more editing folders or numbering names to control order.
- Expose parameters from the PSCT button above a node, without manual input or numbered names; nodes with exposed parameters show a PSCT badge.
- LoadImage no longer needs to be named main; set the start/end node in the settings window.
- The panel provides workflow validation hints.
- Convert legacy workflows to V2 with one click, restoring original node names and exposed parameters.
- Open workflows quickly from the PSCT panel; PSCT workflows show a badge before their ComfyUI tab names.
- After exposing parameters on a workflow opened elsewhere, save it to the dedicated directory with a category in one click; the plugin refreshes seamlessly.
- The exposed-parameter settings window and PSCT badge support Nodes 2.0.
- Export and import PSCT Share Packs for quick sharing.

## V1 版本 / V1 Version

V1 节点仓库 / V1 node repository:

https://github.com/tiheaven/Ps-Comfy-TiHeaveN-CustomNodes

## License

This project is licensed under the GNU General Public License v3.0. See [LICENSE](LICENSE).

This is an independent ComfyUI custom-node package. ComfyUI itself is also licensed under GPL-3.0:
https://github.com/comfyanonymous/ComfyUI

---
