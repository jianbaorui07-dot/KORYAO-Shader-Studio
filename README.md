# KORYAO Shader Studio

**把 Shader 研究整理成可重复使用的项目。**

Reusable GLSL project templates for designers and AI agents.

[![CI](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/actions/workflows/ci.yml/badge.svg)](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/actions/workflows/ci.yml)

[快速开始](#快速开始) · [模板指南](docs/TEMPLATES.md) · [模型接入](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/blob/07cc6a9f05ddb35359634de0b12bda1323cddc3f/skills/koryao-shader-studio/references/clients.md) · [参与改进](CONTRIBUTING.md) · [维护流程](docs/MAINTENANCE.md)

一个统一的 Python 入口，将检索、运行要求检查、项目初始化和本地预览串起来。模板固定项目结构、设计简报与交付记录；设计师和智能体可以在这个基础上继续修改 GLSL、检查画面并交付作品。

## 快速开始

需要 **Python 3.10+**；检索、工程编辑和构建使用 Python 标准库。首次准备工具链和获取 Shader 源码需要联网，本地预览需要 WebGL2；自动 PNG 渲染另需 Playwright 和 Chromium。

```bash
git clone --depth 1 https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio.git
cd KORYAO-Shader-Studio
python3 tools/studio.py setup
python3 tools/studio.py templates
python3 tools/studio.py plan --template shader-study --name gear-study
python3 tools/studio.py init --template shader-study --name gear-study --out ../gear-study
```

在浏览器中打开 `../gear-study/index.html`。`setup` 按[工具链锁定文件](templates/toolchain.lock.json)准备完整 Skill，校验文件长度与 Git blob SHA，并将它放在仓库外缓存；`init` 创建可编辑的项目，同时保留原作来源与许可。

编辑项目中的 `main.frag` 后，重新生成预览：

```bash
python3 tools/studio.py build ../gear-study
```

Windows 可将 `python3` 换成可用的 `python` 或 `py -3`。目标目录应为仓库外的新目录或空目录。完整输入、输出与离线方式见[模板指南](docs/TEMPLATES.md)。

### 编辑工程与输出 PNG

先读取工程的当前源码和 `source_sha256`，再将实际哈希用于 `project-update`。工具会保存旧源码和旧元数据；画幅、时间和 uniform 参数可以写入工程设置，重建后继续保留。

```bash
python3 tools/studio.py project-read ../gear-study
python3 tools/studio.py project-update ../gear-study --expected-sha256 "<刚读到的 source_sha256>" --source-file ../edited-main.frag
```

在同一 Python 环境安装可选渲染依赖后，可以输出固定帧：

```bash
python3 -m pip install playwright==1.55.0
python3 -m playwright install chromium
python3 tools/studio.py render ../gear-study --out ../gear-frame --width 640 --height 640 --time 1.2
```

成功时生成实际 `preview.png` 和 `render-report.json`，记录源码哈希、工程修订、尺寸、时间、实际 uniform 与 WebGL 结果。缺少浏览器时明确返回 `not_run`，不生成 PNG。模板交付记录同步实际状态；视觉验收仍需查看图片。编辑参数和报告说明见[工程修改流程](docs/TEMPLATES.md#修改重建与检查)。

## 四种项目模板

| 模板 ID | 适合做什么 | 默认 Shader |
| --- | --- | --- |
| `shader-study` | 单个效果的研究、修改和演示 | `mechanical/02` · 渐开线齿轮 |
| `material-study` | 观察结构、光影与材质表现 | `sculpt/14` · 切面雕刻 |
| `web-background` | 为网页背景准备视觉研究与集成简报 | `volumes/13` · 极光帷幕 |
| `motion-study` | 规划运动节奏与后续镜头制作 | `mechanical/02` · 渐开线齿轮 |

每个模板生成统一的 **GLSL + HTML 预览 + `brief.md` + `delivery.json`**。尺寸、配色、用途等设计意图写入简报；初始化保留原始 Shader，后续修改与实测单独记录。`motion-study` 生成动画研究项目和交付计划，MP4 需要后续实际渲染与编码。

有明确效果需求时，先检索、检查，再把真实 ID 传入模板：

```bash
python3 tools/studio.py search "齿轮 金属" --limit 5
python3 tools/studio.py inspect mechanical/02
python3 tools/studio.py init --template shader-study --shader mechanical/02 --out ../custom-study
```

## 同一流程，供不同模型宿主使用

推荐顺序：**读取需求 → 选模板 → 检索并检查 Shader → 初始化项目 → 修改与重建 → 查看实际画面 → 记录交付结果**。

| 接入方式 | 入口 | 用途 |
| --- | --- | --- |
| Python CLI | `tools/studio.py` | 在当前主分支规划和创建模板项目；适合能执行命令的智能体与人工工作流。 |
| 完整 Skill | [固定版本 Skill](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/tree/07cc6a9f05ddb35359634de0b12bda1323cddc3f/skills/koryao-shader-studio) | 由支持 Skills 的宿主加载完整文件夹及说明。 |
| stdio MCP | Skill 中的 `scripts/mcp_server.py` | 调用检索、检查、导出、工程读写、构建、渲染等 10 个 Shader 工具。 |
| Function calling | 同一 MCP 脚本的 JSON bridge | 让支持函数调用的宿主执行工具并回传结果。 |

Opus、Astra、DeepSeek 等模型可由各自宿主接入这些接口；具体模型 ID、工具执行权限和文件访问能力由宿主配置。项目模板命令属于主分支 CLI；Skill v1.1 在原有接口上增加 `shader_project_read`、`shader_project_update` 和 `shader_render`，纯工具宿主也能完成读取、修改和出图。渲染依赖在宿主环境准备，具体客户端的端到端兼容性仍以实际联调记录为准。

## 代码与来源如何组织

| 位置 | 内容 |
| --- | --- |
| 当前 `main` | 项目入口、模板定义、测试、文档和旧版 JSONL 元数据工具。 |
| [`skills/glsl-studio`](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/tree/skills/glsl-studio) | 既有 Shader Skill、检索目录、CLI、MCP、预览宿主与验证脚本。 |
| [`backup/glsl-studies/main`](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/tree/backup/glsl-studies/main) | 原作固定备份，保留上游来源与署名。 |
| 仓库外的缓存和项目目录 | 按需准备的工具链、经过校验的 Shader 源码和你的可编辑作品。 |

模板入口锁定 Skill 提交 **`07cc6a9f05ddb35359634de0b12bda1323cddc3f`**；Shader 源码锁定上游提交 **`fbd8580b87b6b29578f3a4a0f9249128a7de64c9`**。已有目录包含 653 个编号作品与 347 个 showcase，共 1,000 个作品。主分支记录执行接口与锁定信息，素材目录和原作文件沿用独立来源分支。

## 原作参考

下面是 **Gökay Aydoğan / GLSL Studies** 在固定源码版本中的原作预览，便于选择研究方向。

| 渐开线齿轮 · Mechanical | 切面雕刻 · Sculpt | 极光帷幕 · Volumes |
| :---: | :---: | :---: |
| ![Gökay Aydoğan 原作：渐开线齿轮](https://raw.githubusercontent.com/jianbaorui07-dot/KORYAO-Shader-Studio/fbd8580b87b6b29578f3a4a0f9249128a7de64c9/previews/mechanical/02_involute_gear_pair.jpg) | ![Gökay Aydoğan 原作：切面雕刻](https://raw.githubusercontent.com/jianbaorui07-dot/KORYAO-Shader-Studio/fbd8580b87b6b29578f3a4a0f9249128a7de64c9/previews/sculpt/14_trimfacet.jpg) | ![Gökay Aydoğan 原作：极光帷幕](https://raw.githubusercontent.com/jianbaorui07-dot/KORYAO-Shader-Studio/fbd8580b87b6b29578f3a4a0f9249128a7de64c9/previews/volumes/13_auroral_curtain.jpg) |

## 验证与预览范围

当前提交的测试结果见 [GitHub Actions](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/actions)。在本地运行主分支测试：

```bash
python3 -m unittest discover -s tests -v
git diff --check
```

**锁定 Skill 的验证：**[运行 49342131594](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/actions/runs/49342131594) 对应提交 `07cc6a9f05ddb35359634de0b12bda1323cddc3f`，通过 45 项集成测试、8 个代表作品在 64 px 宽度下的 WebGL2 软件渲染检查，以及 3 个函数工具渲染场景。新增流程生成 4 张 PNG，独立解码核对图片和像素哈希，并验证固定帧一致性、时间变化及故意写错 GLSL 的失败处理。主分支模板入口的集成状态以当前提交自己的 CI 为准。

HTML 生成、Shader 编译、GPU 绘制与视觉验收是不同步骤。打开实际预览、检查编译报告与画面后，再更新交付记录；未运行的检查保留为未运行。

部分作品需要多 pass 或额外纹理，模板初始化会根据运行策略拒绝当前宿主无法完整支持的情况。`interfaces/01`–`interfaces/10` 的预览为 camera-only；完整接收面焦散另需累积 pass。细节见[运行约定](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/blob/07cc6a9f05ddb35359634de0b12bda1323cddc3f/skills/koryao-shader-studio/references/source-contracts.md)与[验证口径](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/blob/07cc6a9f05ddb35359634de0b12bda1323cddc3f/skills/koryao-shader-studio/references/validation.md)。

## 来源与许可

原作品集来自 **Gökay Aydoğan** 的 [gokayfem/glsl-studies](https://github.com/gokayfem/glsl-studies)。KORYAO 提供检索、来源校验、工程导出、预览宿主、模型接口和项目模板；原作保留原作者署名及其第三方声明。

- 主分支原创工具与文档见 [LICENSE](LICENSE)、[来源登记](PROVENANCE.md)和[发布规则](PUBLICATION_POLICY.md)。
- Skill 工具层沿用其 [LICENSE](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/blob/07cc6a9f05ddb35359634de0b12bda1323cddc3f/skills/koryao-shader-studio/LICENSE)。
- 导出工程保留 `upstream/LICENSE.txt`、`upstream/THIRD_PARTY_NOTICES.md`、`upstream/credit.md`，具体素材使用应以这些文件为准。

<details>
<summary>旧版 JSONL 元数据工具</summary>

原有离线元数据工具继续保留，处理用户提供的 JSONL 文件。演示使用合成记录：

```bash
python3 examples/generate_demo.py > ../demo.jsonl
python3 tools/catalog.py check ../demo.jsonl
python3 tools/catalog.py stats ../demo.jsonl
python3 tools/catalog.py search ../demo.jsonl blue --category layout --limit 2
```

</details>
