# 持续维护流程

每轮选一个能够验证的改进，把可重复步骤沉淀到模板或工具中，并通过当前提交的检查后合并。这个文档定义维护方法；自动检查的触发方式以仓库里的工作流配置为准。

## 一轮改进

| 步骤 | 要留下的结果 |
| --- | --- |
| 读取现状 | 当前分支与提交、已有 PR、相关命令、失败日志和实际文件。 |
| 选择一个改进 | 一个具体问题，以及能够判断完成的验收条件。 |
| 整理为模板 | 稳定目录、参数、输入输出和例子，减少下一次重复描述。 |
| 运行检查 | 对应测试、可复制命令和实际结果；未运行内容明确记录。 |
| 创建 PR | 问题原因、行为变化、来源登记与验证证据。 |
| 核对 CI | 检查该 PR 最新提交的工作流状态，确认没有用旧记录代替。 |
| 合并与回查 | 查看合并后的入口、文档和检查结果，留下下一项具体待办。 |

维护代理可按上表执行一次完整迭代。需要定时维护时，另行配置执行环境、频率和交付位置，并保留每次运行的结果。

## 改进放在哪里

| 需求 | 优先修改的位置 |
| --- | --- |
| 为新用途提供统一起点 | `templates/projects.json`、`docs/TEMPLATES.md`。 |
| 减少新建项目的手工操作 | `tools/studio.py` 与对应回归测试。 |
| 改进固定工具链的准备或校验 | `tools/toolchain.py`、`templates/toolchain.lock.json` 与对应测试。 |
| 补充错误报告需要的信息 | `.github/ISSUE_TEMPLATE/bug_report.yml`。 |
| 把重复需求整理成可检查的提案 | `.github/ISSUE_TEMPLATE/feature_request.yml`。 |
| 统一变更说明和实际验证记录 | `.github/pull_request_template.md`。 |
| 新增或移除受版本管理的文件 | `PROVENANCE.md` 和对应文件清单检查。 |

行为只维护一份执行逻辑，CLI、文档示例和模板名称保持同步。模型指令描述目标、输入和验收，具体文件操作交给可检查的工具实现。

## 工具链升级

主分支通过锁定文件引用既有 Shader Skill。升级应作为独立变更，保留可比较的旧提交：

1. 读取候选提交的完整 Skill 文件清单、接口、许可与来源声明。
2. 更新固定提交及每个文件的长度、Git blob SHA；检查 Shader 源提交是否变化。
3. 在新的仓库外缓存准备工具链，避免覆盖正在使用的项目。
4. 运行主分支测试，并选代表作品验证 `inspect`、`init`、`build` 和实际预览。
5. 在 PR 中记录新旧提交、样本 ID、运行环境和结果，核对最新 CI 后合并。

已存在的原始备份分支和文件保持可回溯。工具缓存和导出作品不加入主分支，来源分支继续保留自身的许可、署名与历史。

## 验证记录的口径

| 记录项 | 可证明的内容 |
| --- | --- |
| 计划生成 | 模板参数能够生成结构化计划。 |
| 文件生成 | 指定路径中的文件真实存在，内容可以读取。 |
| 编译通过 | 指定编译器接受该 Shader。 |
| GPU 绘制通过 | 当前环境成功编译、链接、绘制并返回对应报告。 |
| 视觉检查通过 | 实际画面与明确的设计目标相符。 |
| 视频交付 | 实际 MP4 存在，且时长、分辨率、播放结果经过检查。 |

这些结果分别记录。固定旧提交的成功记录可用于回归比较，不能替代当前修改的验证。纯文档或模板描述变更，只运行能够覆盖实际风险的检查。

## 仓库页面待办

在具备管理权限的已登录会话中完善以下项目，完成后再从待办中移除：

- [ ] 设置 About 描述：`GLSL shader toolkit for designers and AI agents: search verified sources, create reusable projects, and preview locally. Python CLI · Skills · MCP.`
- [ ] 添加主题：`glsl`、`shaders`、`webgl2`、`generative-art`、`python`、`mcp`、`ai-agents`、`project-template`。
- [ ] 主分支快速开始验证通过后，在 Settings → General 开启 **Template repository**，并确认页面出现 **Use this template**。

项目目录模板由代码提供；GitHub 的模板仓库开关属于仓库设置。上面的项目应以实际保存结果为准。

## GitHub 表单参考

Issue 表单使用 GitHub 官方支持的 YAML 字段；PR 使用 Markdown 模板。调整表单时检查名称唯一、字段 ID 唯一、必填项与下拉选项有效，并核对以下官方说明：

- [Issue 表单语法](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms)
- [表单字段定义](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-githubs-form-schema)
- [模板选择器配置](https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/configuring-issue-templates-for-your-repository)
