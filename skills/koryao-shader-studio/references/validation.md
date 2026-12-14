# Validation evidence

Report the strongest evidence actually obtained, separately for each level.

| Level | Evidence | What it does not establish |
|---|---|---|
| Source | Manifest byte length and Git blob SHA match; hosted library assembly SHA-256 matches. | GPU compatibility or desired appearance. |
| Host build | Exported project and generated HTML exist. | Successful shader compilation or drawing. |
| Compile | `glslangValidator` succeeds, or a browser reports actual shader compile and link success. | Nonempty pixels or correct composition. |
| Render | Real `drawArrays`, `gl.NO_ERROR`, and actual pixels/capture. | Artistic quality, complete external passes, or motion across time. |
| Visual | Inspected images at the intended aspect/dimensions and, for motion, multiple times. | Pixel identity to an upstream video without a controlled comparison. |

## CLI

`validate` performs structural checks first: GLSL ES 300, `main`, no unresolved include. If a real `glslangValidator` is available, it invokes the compiler without a shell.

- Exit 0: compiler succeeded.
- Exit 1: structural or compiler failure.
- Exit 2: valid structure but compiler is unavailable, so compilation was not run.

Never turn exit 2 into “all checks passed.” Use a real WebGL2 browser if available or explicitly report the missing execution tool.

## Browser

For repeatable evidence, call `render` or `shader_render`. It builds from the current project, captures a paused fixed-time frame at exact drawing-buffer dimensions, and writes `preview.png` plus `render-report.json` to a new or empty output directory. The report links actual compilation/linking/drawing, pixel and PNG hashes, source SHA-256, project revision and frame settings. A guarded metadata update records the result only while that source, revision and settings remain current. See [project-editing.md](project-editing.md) for setup and field limits.

When the browser is unavailable, the report says `not_run` and no image is created. Compile, link or draw failures say `failed`. A successful `rendered` report establishes captured pixels, not visual approval. Frame time/size overrides are capture-local and leave saved project settings unchanged.

Open the generated `index.html`. Read `window.__KORYAO_SHADER_REPORT__` and inspect the visible result. The report contains `status`, `compiled`, `linked`, `drawn`, `gl_error`, renderer, active uniforms, warnings, dimensions, time and frame count. The viewer reports `ready` only after a real draw without a GL error.

Use modest preview dimensions first for expensive raymarching. Inspect the frame before increasing export size. Check a second time value for animation, and distinguish a loop seam from a continuous showcase. Check camera/light controls only if those uniforms actually exist.

Capture/download a real PNG for an image deliverable. Rendering a real MP4 requires a frame sequence or reliable capture plus an installed encoder; inspect the final file, not only the command exit status.

## Common recoveries

| Error | Next step |
|---|---|
| `unknown_shader` | Search, then reuse the exact returned ID. |
| `source_hash_mismatch` | Point to the fixed snapshot or restore the changed original; do not rewrite the manifest to accept arbitrary source. |
| `offline_cache_miss` | Supply the full pinned checkout or fetch the needed public source once online. |
| `source_download_failed` | Use a reachable public source route or the user's exact local backup. Do not invent credentials. |
| `output_not_empty` | Choose a new project folder or edit the existing project's `main.frag` and rebuild it. |
| `protected_output` | Export outside the skill, fixed source and cache. |
| `stale_project_hash` | Read the current project and reconcile the intended change before another update. |
| `project_busy` | Another local operation is using the project. Let it finish and retry after re-reading. |
| `reserved_uniform` | Set supported time/dimensions through project settings; do not replace runtime-controlled inputs. |
| `unsupported_default_preview` | Implement and validate the documented extra pass/input, or select a compatible work and disclose that choice. |
| Compiler/link error | Use the actual error log and line number; preserve the original and change only the exported project. |
| Draw succeeds but image is empty | Inspect active uniforms, camera/time, framebuffer size, texture inputs and pixels. A draw report is not visual approval. |

When reporting a modified project, include both the pinned original ID and the changed file's SHA-256 from `project.json`. An edit or build resets validation; only the actual render tool can attach its own browser evidence. Standalone `validate` reports its compiler result without treating that as visual approval. Do not carry an old successful render forward after changing source or settings.
