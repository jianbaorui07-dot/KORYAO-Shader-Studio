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
| `--out DIR` | `init` 必填，指定仓库外的新目录或空目录。 |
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

编辑导出项目中的 `main.frag`，然后运行：

```bash
python3 tools/studio.py build ../gear-study
python3 tools/studio.py validate ../gear-study/main.frag
```

对模板创建的项目，`build` 会同步更新 `delivery.json` 中的构建与验证状态；每次改动后重新检查画面，再填写新的验收结果。

`validate` 的结果取决于环境中的编译工具；缺少工具应记录为未运行。浏览器绘制需要另外打开预览，查看实际画面及 `window.__KORYAO_SHADER_REPORT__` 报告。动效至少观察两个不同时间点。画面检查完成后，再把对应结果写入交付记录。

PNG 需要从真实浏览器画面导出，视频需要实际帧渲染和编码。`motion-study` 的计划、HTML 以及 `delivery.json` 中的目标信息都不能替代成品文件。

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

能执行命令的模型宿主使用 `tools/studio.py` 即可。使用原生 Skill、MCP 或函数调用时，沿用同样的步骤和交付字段；模板初始化仍由主分支 CLI 完成，现有 MCP 工具提供底层 Shader 操作。宿主需要实际的文件编辑与浏览器能力才能继续完成视觉修改和验收。

模型名称属于宿主配置，模板不写死某一家 API 或某一个版本。联调成功后，记录宿主、模型标识、工具版本、执行命令和真实输出，便于下一次复用。
