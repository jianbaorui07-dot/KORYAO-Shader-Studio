# Changelog

## Unreleased — 2026-12-14

### Added
- Offline case-insensitive multi-keyword search, collection filtering, positive result limits and JSON array export.
- Structural checks for the source registry, field allowlists, unlisted previews and invalid URLs.
- Eight regression tests covering malformed rows, duplicate IDs, license labels, search, URL handling and CLI output.
- GitHub Actions configuration for Python 3.10–3.13, contribution guidelines and development documentation.

### Changed
- Malformed JSONL lines no longer stop the entire validation pass.
- CLI errors return a nonzero exit status with an actionable message.
- The public release candidate remains limited to three selected source collections; no new third-party data is included.

### Verification
- Local regression tests: 8 passed using synthetic fixtures.
- Remote catalog inspection: 311 records conformed to the field allowlists.
- CI results are not asserted until GitHub reports a completed run.
- This is a development branch; no version tag or public release has been issued.
