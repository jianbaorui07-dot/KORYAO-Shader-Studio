# 参与改进 / Contributing

欢迎把能够复现的改进整理成小而完整的 Pull Request。优先改进新建项目、模板复用、错误说明和实际验证过程。

## 开始前

阅读 [README](README.md)、[模板指南](docs/TEMPLATES.md)和[发布规则](PUBLICATION_POLICY.md)。需要了解持续维护的顺序与工具链升级方式时，参考[维护流程](docs/MAINTENANCE.md)。

使用 Python 3.10+，从当前 `main` 创建工作分支。主分支测试使用合成数据；依赖真实 Shader 的检查应在仓库外准备源码与项目目录，并在 PR 中注明来源提交。

## 一次改进的交付

1. **说明问题。** 写出触发条件、当前结果和希望得到的结果；错误报告使用仓库的 Bug report 表单。
2. **保留可复用入口。** 重复步骤优先放进 `tools/studio.py` 的既有流程或 `templates/projects.json`，用明确参数表达差异。
3. **记录边界。** 说明修改影响哪些命令、模板和输出文件；新增模板应明确用途、默认 Shader、设计意图与验收内容。
4. **核对行为。** 行为变更增加针对该问题的回归用例。文案或排版修改核对命令、链接和渲染即可。
5. **提交证据。** PR 使用现成模板，填写实际执行的命令、结果、未运行项目和相关日志。合并前查看对应提交的 CI。

## 本地检查

```bash
python3 -m unittest discover -s tests -v
python3 tools/studio.py --offline templates
python3 tools/studio.py --offline plan --template shader-study
git diff --check
```

涉及真实 Shader 的更改，还应执行相关导出与构建，并在 WebGL2 浏览器检查实际画面。编译成功、成功绘制和视觉验收分别记录；未运行的检查不要填写为通过。

## 文件与来源

新增或移除受版本管理的文件时，同步更新 [PROVENANCE.md](PROVENANCE.md) 的登记和对应 CI 文件清单。测试输入使用原创或合成数据。工具缓存、导出作品、真实素材和用户数据放在仓库外；固定的上游备份保持原样。

修改工具链锁定提交时，应一起检查文件长度、Git blob SHA、许可、目录结构与调用接口。完整的上游源码、目录和预览沿用独立来源分支，主分支继续遵循发布规则。

## 提交与评审

标题说明具体结果，例如 `feat: add material study template` 或 `fix: reject non-empty project targets`。PR 描述写清为什么需要修改、修改后的行为，以及如何验证。一次 PR 聚焦一个可检查的改进，后续工作另列明确待办。

模板定义、CLI 和文档中的名称应保持一致。不要把“生成了计划”写成“已交付文件”，或把单个宿主的运行结果扩展为所有模型均已验证。
