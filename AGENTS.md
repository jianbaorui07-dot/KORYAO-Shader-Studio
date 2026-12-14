# Working on KORYAO Shader Studio

This branch provides a lightweight project-template CLI. It contains original
tooling, documentation and synthetic test fixtures. The upstream shader snapshot
and the existing Skill implementation remain in their separately attributed
branches; `templates/toolchain.lock.json` records the exact external toolchain.

## Start with the actual contract

- Read `README.md`, `docs/TEMPLATES.md` and the relevant CLI code.
- Keep `templates` and `plan` usable offline without installing the toolchain.
- `setup` is the explicit toolchain download step. Verify locked sizes and Git
  blob identities before loading executable code. Do not silently update pins.
- Export user projects outside the repository, source checkout and tool cache.
  Preserve existing work, upstream attribution and generated provenance records.
- Keep `PUBLICATION_POLICY.md` and `PROVENANCE.md` in scope. Add new distribution
  files explicitly to `repository-files.txt`; do not weaken the manifest check.

## Make one reviewable improvement

1. Inspect the current branch and choose a concrete behavior or usability gap.
2. Reuse the project manifest and existing CLI before adding another interface.
3. Add behavior tests when code changes introduce a meaningful regression risk.
4. Run `python -m unittest discover -s tests -v`. After staging the intended
   files, run `python tools/check_repository.py` and `git diff --cached --check`.
5. For project generation or runtime changes, run the documented integration
   smoke test. Its output directory must be new and outside the repository.
6. Review the exact commit's CI before merging. Keep backup branches and the
   fixed source snapshot intact. Do not force-push or rewrite history.

## Report evidence precisely

A generated HTML page, a compiler pass, a WebGL2 draw and a visual review are
different results. Missing tools remain `not_run`. A four-template smoke test
does not establish coverage of all 1,000 shaders, real-time performance, an MP4
export or end-to-end compatibility with a particular model provider.

Keep provider API keys and model IDs in the host configuration. The repository
does not call a model API. Prefer short JSON input/output contracts and reusable
briefs so that different model hosts can follow the same workflow.
