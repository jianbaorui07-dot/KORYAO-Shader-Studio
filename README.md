# HI — Offline Visual Reference Toolkit

**A small local-first tool for validating, searching and summarizing visual reference metadata.**

HI accepts a JSON Lines file that you supply. It runs locally with the Python standard library. No datasets, image collections, external credentials or downloaded design references are included in the current release candidate.

## Status

Early-stage, newly opening software. The current code is an AI-assisted implementation commissioned by the maintainer. No claim of external adoption, download volume or production maturity is made. This is a code-only revision of an existing repository, not a new Git history. See [provenance and exclusions](PROVENANCE.md).

## Quick start

Python 3.10 or later; no runtime packages are required. From the repository root:

```sh
python examples/generate_demo.py > demo.jsonl
python tools/catalog.py check demo.jsonl
python tools/catalog.py stats demo.jsonl
python tools/catalog.py search demo.jsonl blue --category layout --limit 2
python -m unittest discover -s tests -v
```

The example generator produces three invented records. It does not read or download any external data. For other files, supply only metadata that you are permitted to use.

## Input schema

Each line must contain a JSON object with a unique nonempty string `id`, a nonempty `title` and `category`, and a `tags` list of nonempty strings. An optional string `description` is allowed. Unknown fields are rejected.

```json
{"id":"demo-001","title":"Synthetic blue grid","category":"layout","tags":["blue","grid"]}
```

Commands:
- `check INPUT` validates fields, JSON syntax and unique identifiers, returning a nonzero exit code if errors exist.
- `stats INPUT` reports record and category counts.
- `search INPUT QUERY` matches all whitespace-separated search terms without regard to case. Options include `--category`, `--limit` and `--format jsonl`.

## License

[MIT](LICENSE) applies to the newly authored repository software and its associated original documentation and synthetic examples in the current source tree. It does not relicense previous Git history, user-supplied inputs, or any third-party artworks, datasets or works. See [publication policy](PUBLICATION_POLICY.md). There are no vendored third-party code dependencies.

## 中文

HI 是面向设计资料元数据的本地检索与校验工具。用户自行提供有权使用的 JSONL 文件；本项目只交付代码、文档和合成示例，不附带真实语料或图片。当前为早期开发版本。

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Provenance](PROVENANCE.md)
