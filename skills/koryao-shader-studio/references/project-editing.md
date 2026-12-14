# Editing exported projects

Version 1.1 adds project editing and fixed-frame rendering to the existing CLI, MCP and function bridge. Projects exported by version 1.0 remain readable. The fixed source snapshot, original shader IDs, source hashes and license files are preserved.

## Read, change, render

1. Call `shader_project_read` with the exported `project_dir`. It returns the current `fragment_source`, `source_sha256`, `revision`, raw `settings`, `effective_settings`, and whether HTML needs a rebuild.
2. Call `shader_project_update` with that exact `expected_sha256` and either the complete replacement `fragment_source`, a `settings` object, or both. The tool saves the previous `main.frag` and `project.json` in `.koryao-history/` before replacing them. A successful update resets validation and marks HTML stale.
3. Call `shader_render` with the project and a new or empty `output_dir` outside the project. The tool builds from the current source, renders one paused frame, and records the source hash, revision, frame settings and real browser result. Inspect `preview.png` before judging the visual result.

Source hashes protect against overwriting GLSL that changed since the read. Settings-only changes do not change the source hash; operations are serialized by the local project lock, but the source-hash guard is not a settings-version compare-and-swap. Re-read before coordinating several editors. Render evidence is attached to project metadata only if its source hash, revision and effective settings still match.

If the tool returns `stale_project_hash`, read the current source, compare it with the intended edit and reconcile. Do not overwrite another change merely by substituting the newly returned hash. History keeps exact previous source/metadata bytes; restoration is an explicit reviewed edit using the same update tool.

## Persistent settings

```json
{
  "width": 640,
  "height": 640,
  "time": 1.2,
  "uniforms": {
    "uLightIntensity": 1.4
  }
}
```

The uniform name above is illustrative: inspect the selected shader and use only uniforms it actually declares. The viewer checks override names, types and active uniforms when rendering.

| Field | Contract |
|---|---|
| `width`, `height` | Integers from 1 to 4096, supplied together. Use modest dimensions for expensive raymarching. |
| `time` | Finite seconds from 0 to 86400. The requested frame is paused; it does not drift with wall-clock time. |
| `uniforms` | Up to 64 GLSL identifiers, each at most 64 characters. Values are finite numbers, booleans, or numeric arrays of 1–16 components. |

Settings are limited to 16 KiB of UTF-8 JSON. Supplied top-level keys merge into the existing settings. Supplying `uniforms` replaces the entire override map; `"uniforms": {}` clears it. Time, resolution, channels, frame state and receiver inputs are runtime-owned and cannot be forged through this map. Texture uploads and extra render passes are not introduced by these settings.

`render` also accepts `width`, `height` and `time` as one-capture overrides. Those overrides do not change the saved settings. Its timeout is an integer from 1 to 300 seconds, default 90. Source text is limited to 2 MiB of UTF-8. Output paths must not traverse symbolic links or overwrite the Skill, source checkout or source cache.

## CLI equivalent

Save the desired GLSL in an ordinary UTF-8 file and settings in a JSON file. Read the current hash first:

```bash
python3 "<skill>/scripts/shader_tool.py" project-read "/absolute/projects/gear-study"
python3 "<skill>/scripts/shader_tool.py" project-update "/absolute/projects/gear-study" --expected-sha256 "<source_sha256 from project-read>" --source-file "/absolute/edits/gear.frag" --settings-file "/absolute/edits/preview-settings.json"
python3 "<skill>/scripts/shader_tool.py" render "/absolute/projects/gear-study" --out "/absolute/projects/gear-frame"
```

Either `--source-file` or `--settings-file` can be omitted, but not both. The CLI does not pass shader code through a shell command. MCP/function clients send the code and settings as structured JSON arguments to `shader_project_update`.

## Browser dependency and evidence

Install the optional browser runtime in the same Python environment as the Skill when automatic captures are needed:

```bash
python3 -m pip install playwright==1.55.0
python3 -m playwright install chromium
```

The renderer does not download dependencies during a model tool call. If Playwright or Chromium is unavailable, it writes a report with `status: not_run`, creates no PNG, and preserves that distinction in the tool result. A compile/link/draw error produces `status: failed`. CLI render exits 0 for `rendered`, 1 for failure and 2 for unavailable execution; MCP/function results set `isError` for both failure and unavailable execution.

A successful report includes actual WebGL compile/link/draw state, fixed time and dimensions, source SHA-256, revision, renderer identification, PNG/pixel hashes, warnings and captured browser errors. `rendered` establishes that the browser produced those pixels; it does not establish artistic quality, original-video equivalence, hardware GPU performance or motion quality. For animation, inspect at least two separate frame times. MP4 encoding remains a separate workflow.
