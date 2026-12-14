---
name: koryao-shader-studio
description: Find, inspect, export, edit and render GLSL shaders from a pinned 1000-work GLSL Studies collection. Use for procedural materials, generative art, animated WebGL backgrounds, shader visual references, PNG previews, shader integration, or Chinese requests for 着色器、程序化材质、齿轮、极光、虹彩、玻璃、岩石 and related visual effects. Provides a model-neutral CLI and MCP/function-call bridge for hosts running Opus, Astra, DeepSeek or other models.
---

# KORYAO Shader Studio

Turn a visual request into an attributed, editable shader project. Use the bundled tools to retrieve verified source and the model's judgment to choose or adapt the effect. The source snapshot is fixed; model names are not API identifiers or proof of client compatibility.

## Start here

Resolve `<skill>` to the directory containing this file. Python 3.10+ is required; source, editing and build tools use only the standard library. Automatic PNG rendering additionally requires Playwright and its Chromium binary in the same Python environment. Run commands as argument lists where possible, quoting filesystem paths for the host shell.

```bash
python3 "<skill>/scripts/shader_tool.py" doctor
python3 "<skill>/scripts/shader_tool.py" search "齿轮 金属" --limit 5
python3 "<skill>/scripts/shader_tool.py" inspect mechanical/02
```

Search returns exact IDs. Do not invent an ID or load the full JSON catalogue into model context. Inspect only the shortlisted entries. Read [source-contracts.md](references/source-contracts.md) when interpreting runtime requirements or making a custom host.

Sources are read from a colocated full checkout, `--source-root /absolute/source`, or `KORYAO_GLSL_SOURCE`. Otherwise, the tool downloads only requested files from the pinned public GitHub backup and caches verified blobs. `--offline` requires a local checkout or an already populated cache. Global CLI options go **before** the command.

## Workflow

1. **Infer the deliverable.** Use the user's subject, palette, motion, proportions and target environment. For an unspecified visual task, produce an editable local HTML preview plus GLSL. Ask only for information needed to avoid a materially wrong result.
2. **Find candidates.** Search a concrete visual/material phrase in Chinese or English; inspect two to five relevant entries. Choose by visible structure and runtime requirements, not title alone. Original preview links can guide selection when accessible.
3. **Check the contract.** Inspect uniforms, defaults, aspect ratio, runtime notes, dependencies and `render_policy`. There are 653 numbered studies and 347 showcases. Most are single pass; some require explicit limitations or another host.
4. **Export outside the skill and source checkout.** Choose a new or empty project folder. Keep the source snapshot immutable. Preserve the exported license, credit and third-party notices.
5. **Adapt only when requested.** Read the exported project, then use `project-update` or `shader_project_update` with its current source SHA-256. This saves the previous source and metadata before writing. Start with the smallest change that produces the desired appearance. Store dimensions, time and user uniform overrides in project settings so a rebuild preserves them. Match uniform types exactly. An exact-copy request must retain source bytes.
6. **Build and verify.** Regenerate `index.html` after source edits, or use `render`, which builds and captures a fixed frame. Run the compiler when available, render in real WebGL2 and inspect the PNG and report. Iterate on concrete compile errors, empty frames or visual mismatches. Report unavailable browser execution as `not_run`.
7. **Deliver the artifact and evidence.** Link the real file/project, identify the original shader and pinned commit, summarize modifications and report the checks actually performed. State unresolved host/input requirements clearly.

```bash
python3 "<skill>/scripts/shader_tool.py" export mechanical/02 --out "/absolute/projects/gear-study"
python3 "<skill>/scripts/shader_tool.py" project-read "/absolute/projects/gear-study"
python3 "<skill>/scripts/shader_tool.py" build "/absolute/projects/gear-study"
python3 "<skill>/scripts/shader_tool.py" validate "/absolute/projects/gear-study/main.frag"
python3 "<skill>/scripts/shader_tool.py" render "/absolute/projects/gear-study" --out "/absolute/projects/gear-frame" --width 640 --height 640 --time 1.2
```

`export` includes `main.frag`, project metadata, original attribution, and required pass sources. Hosted studies also include an audited `library.glsl`; a module library is not necessarily a standalone fragment. `build` produces an offline HTML viewer with playback, supported parameter controls and PNG download. `render` writes an actual `preview.png` and `render-report.json` in a new or empty directory outside the project. It never installs a browser automatically and does not encode MP4.

For editing, read [project-editing.md](references/project-editing.md). `project-update` requires a fresh source hash; on `stale_project_hash`, read the current project and reconcile the change. Do not blindly retry using a new hash. History snapshots preserve previous bytes but are not a substitute for backing up the project. Render size/time overrides affect that capture only; use project settings for persistent changes.

## Runtime decisions

| Policy | Action |
|---|---|
| `single_pass` | Use the numbered study's playable source and defaults. |
| `single_pass_procedural` | Use the showcase's supplied standalone/fallback path. Preserve its time and texture assumptions. |
| `camera_only` | Preview the interface material with receiver disabled. Explain that its receiver accumulation/caustic pass is absent. |
| `requires_multipass` | Export dependencies, then implement the documented passes or choose a compatible alternative. Default HTML generation refuses this case. |
| `known_input_issue` | Preserve the source and report the missing input. Do not present an empty texture as the complete original effect. |

Never infer a pass count solely from a directory name. Do not prepend common modules to the already complete playable source. Do not replace `uint` or `bool` uniforms with float calls. A 1×1 placeholder texture must report its actual dimensions. Do not apply the numbered gallery's three-second loop to every showcase.

## Validation and recovery

Read [validation.md](references/validation.md) for exact evidence levels and recovery steps. Generated HTML, compiler success, successful GPU drawing and visual approval are separate outcomes. Missing tools must produce `not_run`, not a fabricated pass.

The viewer exposes `window.__KORYAO_SHADER_REPORT__` after real compilation, linking and drawing. Check `status`, `compiled`, `linked`, `drawn`, `gl_error`, warnings and the visible image. A valid draw can still look wrong; inspect at least two motion times for animation tasks.

For an image, export/capture actual pixels at the requested dimensions. For a video, use an available renderer and encoder, then inspect the resulting MP4's duration, dimensions and playback. Do not rename HTML or binary data to `.png` or `.mp4`. If those execution tools are unavailable, deliver the editable project with an explicit rendering limitation.

## Other model hosts

Read [clients.md](references/clients.md) when installing into a different host or connecting MCP/function calls. Transfer the **whole skill folder**, not only this Markdown file.

The stdio MCP server exposes ten tools: `shader_stats`, `shader_search`, `shader_inspect`, `shader_export`, `shader_project_read`, `shader_project_update`, `shader_build`, `shader_render`, `shader_validate`, `shader_doctor`. Its workspace setting confines model-selected project and capture paths. A tool-only client can read and edit GLSL, build, and request PNG evidence through this interface; the host must have the optional browser dependency for rendering. Function schemas and a one-shot JSON bridge run the same core.

No provider API key or model request is part of this package. A chat-only model cannot execute these tools by reading the instructions. Actual Opus/Astra/DeepSeek client behavior must be tested in the chosen host; the package does not promise identical model decisions.

## Provenance

Read [origin.md](references/origin.md) for the exact source and backup links. Keep this skill's `references/UPSTREAM-LICENSE.txt` and `references/UPSTREAM-NOTICES.md`. Exported projects preserve these as `upstream/LICENSE.txt` and `upstream/THIRD_PARTY_NOTICES.md`, together with the original `upstream/credit.md`. Do not describe the integration layer as the original author's separate `shader-skills` repository. This Skill is KORYAO's tooling around the pinned `gokayfem/glsl-studies` snapshot.
