# GLSL Studies：完整备份与最终验收

已将 [gokayfem/glsl-studies](https://github.com/gokayfem/glsl-studies) 的固定快照完整备份到 `jianbaorui07-dot/hi`。

## 直接打开

- **[原样源码与在线目录](https://github.com/jianbaorui07-dot/hi/tree/backup/glsl-studies/main)**
- **[整套下载包与动画附件](https://github.com/jianbaorui07-dot/hi/releases/tag/backup-glsl-studies-20261214-fbd8580-49318310627-1)**
- [最终分支与归档校验记录](GLSL-STUDIES-REFS.json)
- [成功的归档任务](https://github.com/jianbaorui07-dot/hi/actions/runs/49318310627)

## 一致性结果

| 项目 | 验收结果 |
| --- | --- |
| 源与备份主快照 commit | `fbd8580b87b6b29578f3a4a0f9249128a7de64c9` |
| 源与备份 tree | `c5659d514e4fe6a58d08ec1116bc4d35821884b5` |
| 当前源码文件 | 1,931 个，238,721,266 字节，路径、内容与 Git mode 原样保留 |
| 原始 Git 历史 | 231 个提交，完整 bundle 已通过实际恢复和 Git 对象检查 |
| 历史引用 | 71 / 71 份，逐一读回并独立运行 `git ls-remote` 核对 SHA |
| 原始动画附件 | 1,653 个，1,419,351,026 字节，全部核对上游 size 与 SHA-256 |
| 发布归档 | 9 个下载文件，全部核对远端大小及 SHA-256；校验清单也已读回比对 |

源码使用原始 commit，保留原有作者、目录、README、许可证、署名、公共模块、静态预览和工作流。该快照的 README 列出 653 个原系列 studies 与 347 个 showcases，共 1,000 个作品。

原始分支位于 `backup/glsl-studies/<原分支名>`。3 个标签版本位于 `backup/glsl-studies/tags/<原标签名>`，34 个 PR 版本位于 `backup/glsl-studies/pull/<编号>/head`；后两组在 `hi` 中以备份分支保存。完整 Git bundle 还保留全部原始 ref 名称与类型。

## 下载内容

| 文件 | 用途 | 大小 |
| --- | --- | ---: |
| `glsl-studies-source-fbd8580.zip` | 原样源码、目录和静态预览 | 226.3 MB |
| `glsl-studies-complete.bundle` | 完整 Git 对象、历史、分支、标签与 PR refs | 390.9 MB |
| `glsl-studies-readme-previews-v1.zip` | 653 个 README 动画预览 | 220.7 MB |
| `glsl-studies-showcase-previews-v1.zip` | 347 个 showcase 动画预览 | 75.4 MB |
| `glsl-studies-animated-previews-v1.zip` | 653 个全尺寸动画预览 | 1,124.1 MB |
| `SHA256SUMS` | 下载包校验清单 | 小文件 |
| 其余 JSON / Markdown | 原始快照清单、归档执行记录和恢复说明 | 小文件 |

MB 按十进制计。README 内原作者的链接按原样保留；全部动画附件另有独立副本，保存在上述三个 ZIP 中。备份范围为截图所链接的 `glsl-studies`，不包含独立的 `shader-skills` 仓库、GitHub 讨论、账号设置或星标数据。

## 拉取使用

```sh
git clone --single-branch --branch backup/glsl-studies/main https://github.com/jianbaorui07-dot/hi.git glsl-studies
```

从完整 bundle 恢复原始 refs：

```sh
git clone --mirror glsl-studies-complete.bundle glsl-studies.git
git clone glsl-studies.git glsl-studies
```

原项目提供离线画廊生成命令，详见备份分支中的 README。此次验收确认的是备份完整性，没有重新渲染或修改着色器。

## 验证记录说明

归档任务负责生成并核验 bundle、源码 ZIP 和动画 ZIP。其 `BACKUP-VERIFICATION.json` 记录了该任务使用 `GITHUB_TOKEN` 推送工作流文件时的权限拒绝。随后，已授权的 GitHub 连接成功建立了全部 71 个原始对象引用，并完成远端读回检查；最终状态以本页和 `GLSL-STUDIES-REFS.json` 为准。

`hi/main` 在本次操作前后均为 `0fc0f312c418507819f6e15cf23b8c68d5d24e87`。
