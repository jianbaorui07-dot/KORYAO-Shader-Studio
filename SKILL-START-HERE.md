# KORYAO Shader Studio · 模型通用着色器 Skill

将这套 1,000 个 GLSL 作品变成模型可以检索、查看源码、导出工程和验证预览的工具。

- **Skill 文件夹：** [`skills/koryao-shader-studio`](skills/koryao-shader-studio)
- **智能体入口：** [`SKILL.md`](skills/koryao-shader-studio/SKILL.md)
- **不同模型客户端的接法：** [`references/clients.md`](skills/koryao-shader-studio/references/clients.md)
- **原始素材备份：** [`backup/glsl-studies/main`](https://github.com/jianbaorui07-dot/hi/tree/backup/glsl-studies/main)
- **完整源码、历史和原预览：** [备份 Release](https://github.com/jianbaorui07-dot/hi/releases/tag/backup-glsl-studies-20261214-fbd8580-49318310627-1)

当前 `skills/glsl-studio` 分支在固定的原始源码上新增工具。原始备份分支保持原提交 `fbd8580b87b6b29578f3a4a0f9249128a7de64c9`。本仓库原有 `main` 不受这套集成影响。

## 可以做什么

| 能力 | 实际行为 |
|---|---|
| 中文/英文检索 | 从 653 个编号作品和 347 个 showcase 中找候选。 |
| 查看运行要求 | 返回真实源码路径、uniform 类型、默认值、依赖、来源链接和已知限制。 |
| 导出工程 | 保留原始 `main.frag`、项目元数据、版权、credit；有需要时附库模块与 Buffer A。 |
| 修改并预览 | 模型修改导出的 GLSL，再生成独立 HTML；支持播放、参数调整和实际 PNG 下载。 |
| 校验 | 原始源码按字节长度与 Git blob SHA 核对；有真实编译器/浏览器才报告相应检查结果。 |
| 跨客户端调用 | 原生 Skill、Python CLI、stdio MCP、JSON function-call bridge 共用一个执行核心。 |

需要额外 pass 或缺失输入的两个特殊案例会明确拒绝默认预览。10 个 interface 作品默认是 camera-only，未包含 receiver 焦散累积。HTML 生成不等于浏览器渲染成功，也不自动生成 MP4。完整约定见 [source-contracts.md](skills/koryao-shader-studio/references/source-contracts.md)。

## 直接使用

Python 3.10+，核心只用标准库。在这个分支的完整 checkout 内，工具会自动定位同仓库原始素材：

```bash
git clone --branch skills/glsl-studio --single-branch https://github.com/jianbaorui07-dot/hi.git hi-shader-studio
cd hi-shader-studio
python3 skills/koryao-shader-studio/scripts/shader_tool.py doctor
python3 skills/koryao-shader-studio/scripts/shader_tool.py search "齿轮 金属" --limit 5
python3 skills/koryao-shader-studio/scripts/shader_tool.py export mechanical/02 --out ../gear-project
python3 skills/koryao-shader-studio/scripts/shader_tool.py build ../gear-project
```

打开 `../gear-project/index.html`。修改 `main.frag` 后再次 `build`。

只安装 Skill 文件夹也可以：首次按需下载固定版本的公开源文件，然后使用经哈希验证的缓存。要完全离线，提供完整源码的 `--source-root` 或预先填充缓存；全局参数写在命令前。

## Opus / Astra / DeepSeek 怎么调用

| 使用环境 | 接入方式 |
|---|---|
| Claude Code 中的 Opus | 完整 Skill 文件夹放入 `.claude/skills/koryao-shader-studio/`；或连接 stdio MCP。 |
| ChatGPT / Codex 或支持 Skills 的 Astra 客户端 | 安装完整 Skill，通过技能名调用；其他宿主可使用 MCP/CLI。 |
| DeepSeek API 或其他支持 function calling 的宿主 | 加载 `--tools-json` 输出的 7 个函数定义，由宿主执行 `--call-json` 并回传结果。 |

本项目不硬编码模型 API ID，不包含模型账号或密钥。这里的兼容性指可用的 Skill 格式和工具接口；没有据此声称已登录并测试过 Opus 5.5、Astra 6.3 或 DeepSeek 12.14 的具体客户端。

可直接交给模型的任务：

> 使用 koryao-shader-studio 找一个金属齿轮作品，先检查运行要求，再导出可编辑工程，生成本地预览。保留原作者署名，告诉我实际做了哪些编译和渲染检查。

> 使用 koryao-shader-studio 搜索低多边形岩石和透光材质，给出三种候选及差别。选定后再修改工程，先保留一份原始源码。

## 验证

[`KORYAO Shader Skill` 工作流](https://github.com/jianbaorui07-dot/hi/actions/workflows/koryao-shader-skill.yml) 运行源码完整性、工具调用、编译器和代表性 WebGL2 渲染测试，并保存实际日志与 PNG。

测试针对工具行为和代表性作品；不等于已经逐帧审查全部 1,000 个作品，也不等于证明不同模型的审美判断相同。查看具体运行的提交 SHA 与结果。

## 来源

原作品来自 [Gökay Aydoğan / glsl-studies](https://github.com/gokayfem/glsl-studies)，固定上述 commit。原 `LICENSE`、`credit.md` 与 `THIRD_PARTY_NOTICES.md` 保留。KORYAO 新增检索、导出、预览与模型适配层；这不是原作者另一个 `shader-skills` 仓库的镜像。
