# HI — Visual Reference Catalog

**A searchable visual reference catalog for design education and creative research.**

HI organizes illustration and museum references into small, machine-readable collections. A dependency-free Python command-line utility supports offline search, collection statistics, and structural validation.

## Collections / 资源目录

| Collection | Records | Source |
| --- | ---: | --- |
| Open Doodles | 33 | [Publisher](https://opendoodles.com/about) · [Catalog](catalog/open-doodles.jsonl) |
| Open Peeps | 108 | [Publisher](https://www.openpeeps.com/) · [Catalog](catalog/open-peeps.jsonl) |
| Cleveland Museum of Art | 170 | [Open Access](https://www.clevelandart.org/open-access) · [Catalog](catalog/cleveland.jsonl) |

311 indexed records, three source registries and 24 local museum artwork previews in this snapshot. [Browse the artwork gallery](GALLERY.md).

## Quick start

Requirements: Python 3.10 or later. No external packages or API credentials are required.

```sh
git clone --branch release/public-catalog-20261214 https://github.com/jianbaorui07-dot/hi.git
cd hi
python tools/catalog.py stats
python tools/catalog.py search portrait --collection cleveland --limit 10 --format json
python tools/catalog.py check
python -m unittest discover -s tests
```

Search supports case-insensitive multi-keyword queries, collection filters, result limits, and JSONL (default) or JSON array output. The check command validates field allowlists, source registry consistency, duplicate identifiers, declared CC0 labels, HTTPS references, and missing or unlisted local previews. It reports malformed rows without abandoning the rest of a collection. It does not contact publishers or independently determine legal rights.

See [contribution guidelines](CONTRIBUTING.md) and [development changelog](CHANGELOG.md).

## Project scope / 项目范围

- A lightweight public reference index, not a mirror of upstream datasets.
- Publisher links, structured metadata and selected museum previews.
- Local catalog discovery and validation for repeatable maintenance.
- Illustration files are linked to publishers rather than bundled.

## License and attribution

The proposed MIT license in [LICENSE-CODE](LICENSE-CODE) applies only to the newly authored Python utility and tests under `tools/` and `tests/`. Third-party metadata, artwork and illustration references retain their respective source terms. Catalog license labels record source information and are not a guarantee of independent asset-level clearance. See [publication scope and source terms](PUBLICATION_POLICY.md).

## Contributing

Report invalid URLs, metadata errors or reproducible utility bugs through GitHub issues. Include the collection name, record ID or asset URL and relevant publisher evidence. Run the validation command and tests before proposing changes. Do not include credentials, nonpublic datasets or unapproved third-party assets.

## 中文简介

HI 是面向视觉传达、插画与设计教育的结构化参考目录，提供公开资源发现、离线检索、统计与数据格式校验。每条记录保留来源链接和许可标签，便于复查与维护。
