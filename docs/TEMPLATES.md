# 项目模板指南

模板负责统一项目起点：选定 Shader、建立设计简报、生成可编辑项目，并记录交付状态。每次任务沿用同样的目录和命令，具体画面由后续的 GLSL 修改与实际预览决定。

## 四条命令创建第一个项目

在仓库根目录运行，首次准备工具链需要联网：

```bash
python3 tools/studio.py setup
python3 tools/studio.py templates
python3 tools/studio.py plan --template shader-study --name gear-study
python3 tools/studio.py init --template shader-study --name gear-study --out ../gear-study
```

打开 `../gear-study/index.html` 查看预览。`templates` 与 `plan` 只输出 JSON，不创建项目，也不需要下载工具链；`init` 执行项目创建。输出目录必须是仓库外的新目录或空目录。

## 选择模板

| 模板 ID | 默认 Shader | 设计意图 |
| --- | --- | --- |
| `shader-study` | `mechanical/02` | 研究单个算法或视觉效果，保留可回溯的实验起点。 |
| `material-study` | `sculpt/14` | 观察块面、材质、照明和轮廓，记录要调整的方向。 |
| `web-background` | `volumes/13` | 为网页背景规划比例、对比度、动效和内容可读性。 |
| `motion-study` | `mechanical/02` | 规划运动节奏、取景和后续帧序列或视频制作。 |

模板定义保存在 [`templates/projects.json`](../templates/projects.json)。模板中的目标尺寸、配色和用途属于设计简报，初始化不会据此自动修改原作 GLSL，也不会直接输出 PNG 或 MP4。

## 输入参数

| 参数 | 用途 |
| --- | --- |
| `--template ID` | `plan` 和 `init` 必填；使用模板列表返回的真实 ID。 |
| `--shader ID` | 可选，替换模板的默认 Shader；先通过 `search` 和 `inspect` 确认。 |
| `--name NAME` | 可选，项目显示名称；默认采用模板 ID。 |
| `--out DIR` | `init`、`render` 必填；指定仓库外的新目录或空目录，渲染目录还须位于项目外。 |
| `--skill-root DIR` | 全局选项，使用已有完整 Skill 文件夹。 |
| `--source-root DIR` | 全局选项，使用已准备的固定版本 Shader 源码。 |
| `--cache-dir DIR` | 全局选项，指定缓存位置。 |
| `--offline` | 全局选项，禁止本次调用联网，使用已存在的工具链与源文件。 |

**全局选项放在子命令之前。** 项目名称支持 1–80 个字母、数字、汉字、空格、下划线、点和连字符；目录位置始终由 `--out` 单独指定。

例如，为材质研究选择经过检查的 Shader：

```bash
python3 tools/studio.py search "岩石" --limit 5
python3 tools/studio.py inspect sculpt/14
python3 tools/studio.py plan --template material-study --shader sculpt/14 --name facet-study
python3 tools/studio.py init --template material-study --shader sculpt/14 --name facet-study --out ../facet-study
```

`inspect` 返回的运行策略应参与选择：需要多 pass 或缺少关键输入的作品，当前模板宿主会拒绝初始化。需要原始依赖包时，使用完整 Skill 的 `export` 流程，再单独实现相应宿主。

## 输出文件

| 文件 | 内容与使用方式 |
| --- | --- |
| `main.frag` | 可编辑的 Shader 源码；初始化保留原始源文件字节。 |
| `project.json` | 来源提交、运行约定、参数与项目元数据。 |
| `index.html` | 独立 WebGL2 预览；修改源码后用 `build` 重新生成。 |
| `README.md` | 该项目的启动、编辑与交付说明。 |
| `brief.md` | 模板目的、设计意图与后续制作要求。 |
| `delivery.json` | 交付产物与验证状态，供人工或智能体继续更新。 |
| `upstream/LICENSE.txt` | 上游许可。 |
| `upstream/THIRD_PARTY_NOTICES.md` | 上游第三方声明。 |
| `upstream/credit.md` | 对应作品来源与署名。 |
| `library.glsl`、pass 源文件等 | 由所选 Shader 的实际依赖决定，部分项目才会包含。 |

提交作品时保留来源与许可文件。更改颜色、算法或宿主后，在简报或交付记录中写清调整内容。

## 修改、重建与检查

先读取导出项目，获得当前源码及真实 `source_sha256`：

```bash
python3 tools/studio.py project-read ../gear-study
```

把编辑后的完整 GLSL 保存到仓库外的文件，再用刚读到的哈希保存修改：

```bash
python3 tools/studio.py project-update ../gear-study --expected-sha256 "<source_sha256>" --source-file ../edited-main.frag
```

`project-update` 只修改导出工程，先保存旧源码与元数据的完整快照，再替换文件。源码已被其他编辑改变时，旧哈希会被拒绝；应重新读取和整理修改。每次更新清除旧验证状态，并将 HTML 标为需要重建。

持久化预览参数使用 `--settings-file`。例如，将下面的 JSON 保存到仓库外的 `../preview-settings.json`：

```json
{"width": 640, "height": 640, "time": 1.2, "uniforms": {}}
```

```bash
python3 tools/studio.py project-update ../gear-study --expected-sha256 "<当前 source_sha256>" --settings-file ../preview-settings.json
```

宽高须成对提供，范围为整数 1–4096；时间为 0–86400 秒。`uniforms` 只填写作品实际支持的用户参数，时间、分辨率、纹理通道和 receiver 等输入由运行环境管理。提供的顶层设置会合并；提供 `uniforms` 则替换整个用户参数表，空对象清空它。设置修改不改变源码哈希，多人编辑时仍应先重新读取当前工程。

保存后构建和检查：

```bash
python3 tools/studio.py build ../gear-study
python3 tools/studio.py validate ../gear-study/main.frag
```

对模板创建的项目，`project-update`、`build` 和 `render` 会同步 `delivery.json` 的实际验证状态。每次改动后重新检查画面，再填写新的验收结果。

`validate` 的结果取决于环境中的编译工具；缺少工具应记录为未运行。手动预览可以打开 HTML，查看实际画面及 `window.__KORYAO_SHADER_REPORT__`。需要自动出图时，在同一 Python 环境准备依赖，再执行：

```bash
python3 -m pip install playwright==1.55.0
python3 -m playwright install chromium
python3 tools/studio.py render ../gear-study --out ../gear-frame --width 640 --height 640 --time 1.2
```

`render` 输出真实 `preview.png` 与 `render-report.json`，记录当前源码 SHA-256、修订号、尺寸、时间、实际 uniform 值以及编译、链接、绘制和像素哈希。它的宽高与时间参数只作用于本次出图；永久设置用 `project-update` 保存。输出目录应是项目外的新目录或空目录，不覆盖旧截图。工具不会在渲染期间自动安装依赖。

退出码为 0 表示实际渲染成功，1 表示失败，2 表示运行环境不可用而未渲染。没有浏览器或发生编译错误时不会生成 PNG，报告保留真实原因。动效至少查看两个不同时间点；成功绘制不自动等于视觉验收。视频仍需要帧序列和编码，`motion-study` 的计划与 HTML 不能替代 MP4 成品。

## 离线使用

单纯查看模板和生成计划可直接离线运行：

```bash
python3 tools/studio.py --offline templates
python3 tools/studio.py --offline plan --template motion-study
```

离线创建项目需要同时具备**完整工具链**和**所选 Shader 的源文件及依赖**。在线执行过 `setup` 只准备工具链；可提前在相同缓存配置下导出所需作品，或提供固定版本的源码 checkout。

```bash
python3 tools/studio.py --skill-root /path/to/koryao-shader-studio --source-root /path/to/glsl-studies --offline init --template shader-study --out ../offline-study
```

使用自定义缓存时，前后命令应采用同一 `--cache-dir`。没有所需文件的离线调用会报出缺失项，补齐后重试。

## 给不同模型复用的任务格式

任务可以统一写成：

> 使用 KORYAO Shader Studio 的 `material-study` 模板，先查看计划和 Shader 的运行要求，再在指定的仓库外目录创建项目。把视觉目标写入 `brief.md`，修改 GLSL 后重新构建预览。记录真实执行的检查、输出路径与尚未完成的项目，保留来源和许可。

能执行命令的模型宿主使用 `tools/studio.py` 即可。使用原生 Skill、MCP 或函数调用时，沿用同样的步骤和交付字段；模板初始化由主分支 CLI 完成，Skill v1.1 的 10 个工具提供底层 Shader 操作，其中工程读写与 PNG 渲染已有专用接口。只接这些工具的宿主也可以修改 GLSL、保存参数和请求出图；渲染依赖需要提前安装，最终画面仍由模型或使用者检查。

模型名称属于宿主配置，模板不写死某一家 API 或某一个版本。联调成功后，记录宿主、模型标识、工具版本、执行命令和真实输出，便于下一次复用。
