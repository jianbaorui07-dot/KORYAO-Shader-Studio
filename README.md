# KORYAO Shader Studio

**面向设计师与 AI 智能体的 GLSL 检索、工程导出与本地预览工具。**

GLSL tools for AI agents. Verified sources, editable projects and local previews.

[进入 Shader 代码](https://github.com/jianbaorui07-dot/hi/tree/skills/glsl-studio) · [使用指南](https://github.com/jianbaorui07-dot/hi/blob/skills/glsl-studio/SKILL-START-HERE.md) · [模型接入](https://github.com/jianbaorui07-dot/hi/blob/skills/glsl-studio/skills/koryao-shader-studio/references/clients.md) · [验证记录](https://github.com/jianbaorui07-dot/hi/actions/runs/49331224980)

## 原作参考

下面三张 JPG 来自 **Gökay Aydoğan / GLSL Studies** 的固定源码版本，是原作参考预览。

| 渐开线齿轮 · Mechanical | 切面雕刻 · Sculpt | 极光帷幕 · Volumes |
| :---: | :---: | :---: |
| ![Gökay Aydoğan 原作：渐开线齿轮](https://raw.githubusercontent.com/jianbaorui07-dot/hi/fbd8580b87b6b29578f3a4a0f9249128a7de64c9/previews/mechanical/02_involute_gear_pair.jpg) | ![Gökay Aydoğan 原作：Trim Facet 切面雕刻](https://raw.githubusercontent.com/jianbaorui07-dot/hi/fbd8580b87b6b29578f3a4a0f9249128a7de64c9/previews/sculpt/14_trimfacet.jpg) | ![Gökay Aydoğan 原作：极光帷幕](https://raw.githubusercontent.com/jianbaorui07-dot/hi/fbd8580b87b6b29578f3a4a0f9249128a7de64c9/previews/volumes/13_auroral_curtain.jpg) |
| `mechanical/02` | `sculpt/14` | `volumes/13` |

## 五项核心能力

- **按关键词找作品**：支持中英文关键词检索，目录覆盖上游 653 个编号作品与 347 个 showcase，共 1,000 个作品。
- **先读清运行要求**：查看真实源码、uniform 类型与默认值、依赖、预览策略和已知限制，选择适合目标环境的效果。
- **导出可编辑工程**：按固定提交校验源码长度与 Git blob SHA，输出 `main.frag`、项目元数据及所需依赖，保留来源与版权文件。
- **生成本地预览**：构建独立 WebGL2 HTML，提供播放、受支持的参数调节与 PNG 下载；修改导出的 GLSL 后可重新构建。
- **接入不同模型宿主**：完整 Skill、Python CLI、stdio MCP 与 function-call bridge 共用同一个执行核心。

## 快速开始

**Shader 实现位于 `skills/glsl-studio` 分支。当前 `main` 不包含这些 Shader 脚本，请按下面的分支克隆命令开始。**

需要 Python 3.10+；核心仅使用 Python 标准库。浏览器预览需要 WebGL2。

```bash
git clone --branch skills/glsl-studio --single-branch https://github.com/jianbaorui07-dot/hi.git koryao-shader-studio
cd koryao-shader-studio
python3 skills/koryao-shader-studio/scripts/shader_tool.py doctor
python3 skills/koryao-shader-studio/scripts/shader_tool.py search "齿轮 金属" --limit 5
python3 skills/koryao-shader-studio/scripts/shader_tool.py inspect mechanical/02
python3 skills/koryao-shader-studio/scripts/shader_tool.py export mechanical/02 --out ../gear-project
python3 skills/koryao-shader-studio/scripts/shader_tool.py build ../gear-project
```

在浏览器中打开 `../gear-project/index.html`。工程位于仓库外；编辑其中的 `main.frag` 后，重新运行最后一条 `build` 命令。

完整分支 checkout 可直接读取同仓库的原始素材。单独安装 Skill 时，工具按需获取固定版本的公开源文件并校验缓存；完全离线使用需提供完整源码或预先填充缓存。详见 [Skill 说明](https://github.com/jianbaorui07-dot/hi/blob/skills/glsl-studio/skills/koryao-shader-studio/SKILL.md)。

## 模型接入：三种路由

| 路由 | 使用方式 | 适用宿主示例 |
| --- | --- | --- |
| 原生 Skill | 安装完整的 `skills/koryao-shader-studio` 文件夹，加载说明与配套脚本。 | Claude Code 中的 Opus、ChatGPT/Codex，或支持 Skills 的 Astra 宿主。 |
| stdio MCP | 启动 `scripts/mcp_server.py`，配置项目工作区，由客户端调用工具。 | 支持本地 stdio MCP 的客户端；模型由宿主选择。 |
| Function calling | 使用 `--tools-json` 获取函数定义，由宿主执行 `--call-json` 并回传工具结果。 | DeepSeek API 或其他支持工具调用的应用。 |

现有 7 个 MCP 工具是 `shader_stats`、`shader_search`、`shader_inspect`、`shader_export`、`shader_build`、`shader_validate`、`shader_doctor`。其中没有通用文件写入/编辑工具或浏览器渲染工具；纯 MCP 接入需要宿主另配文件编辑与 WebGL2 浏览器能力，才能完成源码修改和实际画面检查。

三种接入接口已提供；**Opus、Astra、DeepSeek 的具体客户端端到端联调尚待完成**。实际模型 ID 与密钥由宿主配置。配置步骤见 [客户端接入指南](https://github.com/jianbaorui07-dot/hi/blob/skills/glsl-studio/skills/koryao-shader-studio/references/clients.md)。

## 已完成的验证

[这次 GitHub Actions 运行](https://github.com/jianbaorui07-dot/hi/actions/runs/49331224980) 已通过 **32 项集成测试**，以及 **8 个代表作品在 64 px 宽度下的 WebGL2 软件渲染检查**，包含真实编译、链接、绘制与像素读取。工作流保存测试日志和渲染 PNG。

这些结果覆盖工具行为与代表样本。完整验证口径见 [validation.md](https://github.com/jianbaorui07-dot/hi/blob/skills/glsl-studio/skills/koryao-shader-studio/references/validation.md)。

### 当前预览范围

| 作品或输出 | 当前行为 |
| --- | --- |
| `showcases/sdf2d/fn-121-jfaStep2D` | 需要 ping-pong 多 pass，默认不生成 HTML 预览。 |
| `showcases/foliage/fn-226-foliageSampleContact` | 缺少所需 contact-field 纹理输入，默认不生成 HTML 预览。 |
| `interfaces/01`–`interfaces/10` | 默认 **camera-only**，关闭 receiver；完整接收面焦散需要额外累积 pass。 |
| PNG / 视频 | PNG 从实际浏览器画面下载；视频需另配帧渲染与编码器，`build` 本身生成 HTML。 |

各类作品的输入、依赖与特殊处理见 [源码与渲染约定](https://github.com/jianbaorui07-dot/hi/blob/skills/glsl-studio/skills/koryao-shader-studio/references/source-contracts.md)。

## 来源与版权

原作品集来自 **Gökay Aydoğan** 的 [gokayfem/glsl-studies](https://github.com/gokayfem/glsl-studies)，具体来源说明保留在上游 `credit.md` 与第三方声明中。KORYAO 新增检索、来源校验、工程导出、预览宿主与模型接口集成；目录中的 1,000 个作品保留原作署名。

- **固定来源提交**：`fbd8580b87b6b29578f3a4a0f9249128a7de64c9`。
- **原始备份**：[`backup/glsl-studies/main`](https://github.com/jianbaorui07-dot/hi/tree/backup/glsl-studies/main) 保持上述提交；[备份 Release](https://github.com/jianbaorui07-dot/hi/releases/tag/backup-glsl-studies-20261214-fbd8580-49318310627-1) 提供完整源码、Git bundle 和原始预览。
- **工具与素材许可**：集成工具层见 [Skill LICENSE](https://github.com/jianbaorui07-dot/hi/blob/skills/glsl-studio/skills/koryao-shader-studio/LICENSE)；上游源码沿用 [原许可证](https://github.com/jianbaorui07-dot/hi/blob/skills/glsl-studio/skills/koryao-shader-studio/references/UPSTREAM-LICENSE.txt) 与 [第三方声明](https://github.com/jianbaorui07-dot/hi/blob/skills/glsl-studio/skills/koryao-shader-studio/references/UPSTREAM-NOTICES.md)。导出工程保留 `upstream/LICENSE.txt`、`upstream/THIRD_PARTY_NOTICES.md` 和 `upstream/credit.md`。

<details>
<summary>旧版工具：Offline Visual Reference Toolkit（main 分支）</summary>

`main` 仍保留早期的 JSONL 元数据工具，用于校验、统计和检索用户提供的视觉参考元数据。需要 Python 3.10+，仅使用标准库；演示脚本生成三条合成记录。

```sh
python examples/generate_demo.py > demo.jsonl
python tools/catalog.py check demo.jsonl
python tools/catalog.py stats demo.jsonl
python tools/catalog.py search demo.jsonl blue --category layout --limit 2
python -m unittest discover -s tests -v
```

此分支根目录的 [LICENSE](LICENSE) 仅覆盖该旧工具、其原有文档与合成示例，不扩张到上游 Shader 素材或其他第三方作品。旧工具的背景见 [PROVENANCE.md](PROVENANCE.md)。

</details>

## 后续计划

- [ ] **项目编辑**：增加面向导出工程的 GLSL 文件编辑接口。
- [ ] **自动渲染**：接通浏览器截图、帧序列渲染与视频编码，输出可核对的渲染结果。
- [ ] **实际客户端联调**：在选定的 Opus、Astra、DeepSeek 宿主中完成端到端运行，并发布验证记录。
