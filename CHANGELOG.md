# Changelog

## 2026-12-15 — Guarded editing and PNG rendering

- Upgrade the explicit toolchain lock from `18f59d179ff17966e3bd93277ae3af71ea507ab3` to the verified v1.1 commit `07cc6a9f05ddb35359634de0b12bda1323cddc3f`, including all 19 files; preserve the original shader source pin.
- Expose project reads, source-hash guarded updates and fixed-frame PNG rendering through the existing main CLI.
- Preserve previous source/metadata snapshots, persistent preview settings, attribution and template delivery evidence.
- Load verified sibling Python modules in a private namespace so rendering uses the locked code without mixing other installations.
- Extend template integration checks through edits, settings, real PNG output and honest unavailable-runtime reporting.
- The Skill commit passed 45 integration tests, 8 sampled WebGL2 cases and 3 function-tool rendering scenarios in [run 49342131594](https://github.com/jianbaorui07-dot/KORYAO-Shader-Studio/actions/runs/49342131594). Main-entry integration results belong to this change's own CI run.

## 2026-12-15 — Reusable project templates

- Add one main-branch CLI for setup, template discovery, dry-run plans, project creation, search, inspection, rebuild and validation.
- Add four reusable project recipes: shader study, material study, web background and motion study.
- Generate consistent design briefs and delivery records while preserving original source and attribution.
- Pin and verify the existing 16-file Skill toolchain in an external cache; keep upstream shader/catalogue bytes out of main.
- Add transactional generation, offline behavior, integrity regression tests, and real compiler/WebGL2 integration evidence in CI.
- Refresh project navigation and contributor issue/PR forms. Preserve the old JSONL utility and all backup branches.
- Test outcomes belong to the exact CI run; an HTML build is not a video export or a visual approval.

## Unreleased — 2026-12-14

- Replace bundled-source browsing with a generic offline JSONL metadata toolkit.
- Add a strict record schema, duplicate detection, case-insensitive search, category filters, result limits, and JSON/JSONL output.
- Generate only invented example data and add eight regression tests.
- Remove all real reference rows, source registries, artwork gallery and local image previews from the current tree.
- Add a root MIT license, an exhaustive included-file register and an exclusion register.
- Retain existing Git history; this is not a fresh-history publication.
- CI outcome must be read from the run associated with the actual commit.
