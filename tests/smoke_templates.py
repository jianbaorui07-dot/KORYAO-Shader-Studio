#!/usr/bin/env python3
"""Exercise the published CLI against real sources and optional real WebGL2.

This script is an integration gate, separate from the offline unit suite.
Generated projects and evidence must be placed outside the repository.
It always attempts one CLI PNG capture; --require-browser makes unavailable
execution fail the gate. --browser additionally samples all original templates.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import traceback


ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "tools" / "studio.py"
TEMPLATES = {
    "shader-study": "mechanical/02",
    "material-study": "sculpt/14",
    "web-background": "volumes/13",
    "motion-study": "mechanical/02",
}
PREVIEW_SETTINGS = {"width": 64, "height": 48, "time": 1.2, "uniforms": {}}
PAYLOAD_PATTERN = re.compile(r'<script id="shader-payload" type="application/json">(.*?)</script>', re.S)


def cli(arguments, options):
    process = subprocess.run([sys.executable, str(CLI), *options, *arguments], cwd=ROOT, text=True, capture_output=True, timeout=240)
    try:
        result = json.loads(process.stdout)
    except ValueError as error:
        raise RuntimeError("CLI did not return JSON: " + process.stdout + process.stderr) from error
    return process.returncode, result


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def successful_cli(arguments, options):
    code, result = cli(arguments, options)
    require(code == 0 and "error" not in result,
            "CLI " + arguments[0] + " failed: " + json.dumps(result)[:8000])
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def git_blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def verified_skill(options):
    """Independently check the exact external files used by the public CLI."""
    doctor = successful_cli(["doctor"], options)
    skill = Path(doctor["skill_root"])
    lock = read_json(ROOT / "templates/toolchain.lock.json")
    for record in lock["files"]:
        data = (skill / record["path"]).read_bytes()
        require(len(data) == record["size"] and git_blob_sha(data) == record["git_blob_sha"],
                "The CLI loaded an unpinned toolchain file: " + record["path"])
    catalogue = read_json(skill / "assets/catalog.json")
    require(doctor["source_commit"] == catalogue["commit"] == lock["source_commit"],
            "The toolchain and source snapshot pins differ")
    return {
        "status": "passed", "commit": lock["commit"], "files_verified": len(lock["files"]),
        "source_commit": lock["source_commit"], "skill_root": str(skill),
    }, {entry["id"]: entry for entry in catalogue["entries"]}, read_json(skill / "assets/source-files.json")


def check_read(project, result, source, settings, revision, stale):
    require(result["status"] == "read", "project-read did not return a read result")
    require((project / "main.frag").read_bytes() == source == result["fragment_source"].encode("utf-8"),
            "project-read source differs from the actual saved bytes")
    expected_hash = sha256(source)
    require(result["source_sha256"] == result["current_fragment_sha256"] == expected_hash,
            "project-read returned the wrong source hash")
    require(result["metadata"] == read_json(project / "project.json"),
            "project-read metadata differs from the saved project")
    require(result["metadata"]["current_fragment_sha256"] == expected_hash,
            "The source hash was not persisted in project.json")
    require(result["settings"] == result["metadata"]["settings"] == settings,
            "Project settings did not persist")
    require(all(result["effective_settings"][key] == value for key, value in settings.items()),
            "Effective settings differ from persistent overrides")
    require(result["revision"] == result["metadata"]["revision"] == revision,
            "The project revision did not persist")
    require(result["html_stale"] is stale and result["build_needed"] is stale,
            "The project build status does not match the source/settings change")
    return result


def check_payload(project, current):
    html = (project / "index.html").read_text(encoding="utf-8")
    require("KORYAO_SHADER_STUDIO_VIEWER v1" in html[:4096], "Generated HTML has no viewer marker")
    matches = PAYLOAD_PATTERN.findall(html)
    require(len(matches) == 1, "Generated HTML must contain exactly one shader payload")
    payload = json.loads(matches[0])
    require(payload["fragment"] == current["fragment_source"] and
            payload["source_sha256"] == sha256(payload["fragment"].encode("utf-8")) == current["source_sha256"],
            "HTML embeds different source bytes or source hash")
    require(payload["revision"] == current["revision"] and payload["settings"] == current["effective_settings"],
            "HTML does not embed the persisted revision and settings")
    require(payload["entry"]["id"] == current["id"], "HTML embeds the wrong shader")


def update_project(project, before, source, settings, inputs, options, source_file=None):
    """Use the public guarded update and check its exact previous-byte snapshot."""
    previous_source = (project / "main.frag").read_bytes()
    previous_metadata = (project / "project.json").read_bytes()
    settings_file = inputs / (project.name + "-r" + str(before["revision"] + 1) + ".json")
    settings_file.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    arguments = ["project-update", str(project), "--expected-sha256", before["source_sha256"],
                 "--settings-file", str(settings_file)]
    if source_file:
        arguments.extend(["--source-file", str(source_file)])
    result = successful_cli(arguments, options)
    require(result["status"] == "updated" and result["previous_sha256"] == sha256(previous_source),
            "project-update did not identify the replaced source")
    require(result["source_sha256"] == sha256(source), "project-update returned the wrong new source hash")
    snapshot = Path(result["snapshot_dir"])
    require(snapshot.parent == project / ".koryao-history" and snapshot.is_dir(),
            "The update snapshot was not saved in this project's history")
    require((snapshot / "main.frag").read_bytes() == previous_source and
            (snapshot / "project.json").read_bytes() == previous_metadata,
            "The snapshot does not preserve exact previous source and metadata bytes")
    current = check_read(project, successful_cli(["project-read", str(project)], options),
                         source, settings, before["revision"] + 1, True)
    for key in ("shader_compile", "browser_render", "visual_review"):
        require(current["validation"][key] == "not_run", "Project update retained stale validation: " + key)
    delivery = read_json(project / "delivery.json")
    require(result.get("delivery_updated") is True and delivery["validation"] == current["validation"],
            "Template delivery validation was not invalidated with the project update")
    return current, {
        "status": "passed", "previous_sha256": sha256(previous_source),
        "source_sha256": current["source_sha256"], "revision": current["revision"],
        "snapshot_dir": str(snapshot), "snapshot_bytes_verified": True, "settings": settings,
    }


def rebuild(project, current, source, settings, options):
    built = successful_cli(["build", str(project)], options)
    require(built["status"] == "built" and built.get("delivery_updated") is True,
            "The template build did not update its delivery record")
    current = check_read(project, successful_cli(["project-read", str(project)], options),
                         source, settings, current["revision"], False)
    check_payload(project, current)
    return current

PIXELS = r"""() => {
  const canvas = document.getElementById('canvas');
  const gl = canvas.getContext('webgl2');
  if (!gl || gl.isContextLost()) throw new Error('WebGL2 context unavailable');
  gl.finish();
  const pixels = new Uint8Array(canvas.width * canvas.height * 4);
  gl.readPixels(0, 0, canvas.width, canvas.height, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
  const error = gl.getError();
  if (error !== gl.NO_ERROR) throw new Error('readPixels error: ' + error);
  const debug = gl.getExtension('WEBGL_debug_renderer_info');
  return {pixels: Array.from(pixels), width: canvas.width, height: canvas.height,
    renderer: debug ? gl.getParameter(debug.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
    report: JSON.parse(JSON.stringify(window.__KORYAO_SHADER_REPORT__))};
}"""


def check_frame(frame):
    report = frame["report"]
    if not (report.get("status") == "ready" and report.get("compiled") and report.get("linked") and report.get("drawn") and report.get("gl_error") == 0):
        raise RuntimeError("Render failed: " + json.dumps(report))
    pixels = bytes(frame.pop("pixels"))
    rgb = {pixels[i:i + 3] for i in range(0, len(pixels), 4)}
    if len(rgb) < 3:
        raise RuntimeError("The frame is effectively blank; fewer than three RGB values.")
    frame["unique_rgb"] = len(rgb)
    frame["rgba_sha256"] = hashlib.sha256(pixels).hexdigest()
    return pixels


def render(projects, browser_executable=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        launch = {"headless": True, "args": ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--no-sandbox"]}
        if browser_executable:
            launch["executable_path"] = browser_executable
        browser = playwright.chromium.launch(**launch)
        try:
            for item in projects:
                page = browser.new_page(viewport={"width": 1040, "height": 780})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                try:
                    page.goto((Path(item["project_dir"]) / "index.html").as_uri(), wait_until="load", timeout=90000)
                    page.wait_for_function("window.__KORYAO_SHADER_REPORT__?.drawn === true || window.__KORYAO_SHADER_REPORT__?.error", timeout=90000)
                    first = page.evaluate(PIXELS)
                    first_pixels = check_frame(first)
                    require((first["width"], first["height"]) == (64, 48),
                            "The browser did not use the persisted 64 × 48 settings")
                    require(first["report"]["source_sha256"] == item["source_sha256"] and
                            first["report"]["revision"] == item["settings_update"]["revision"] and
                            first["report"]["time"] == PREVIEW_SETTINGS["time"],
                            "The browser drew a different source revision or time")
                    item["webgl"] = {"status": "checking", "first_frame": first, "software_rendering_requested": True, "visual_review": "not_run"}
                    screenshot = Path(item["project_dir"]) / "smoke.png"
                    page.screenshot(path=str(screenshot))
                    item["webgl"]["screenshot"] = str(screenshot)
                    if item["template"] == "motion-study":
                        time_control = page.locator("#time-number")
                        time_control.fill("2.20")
                        time_control.dispatch_event("change")
                        page.wait_for_function("window.__KORYAO_SHADER_REPORT__?.time === 2.2", timeout=90000)
                        second = page.evaluate(PIXELS)
                        second_pixels = check_frame(second)
                        changed = sum(a != b for a, b in zip(first_pixels, second_pixels))
                        if changed == 0:
                            raise RuntimeError("The motion template produced identical pixels at two distinct times.")
                        item["webgl"]["second_frame"] = second
                        item["webgl"]["changed_rgba_components"] = changed
                    if errors:
                        raise RuntimeError("Browser page errors: " + "; ".join(errors))
                    item["webgl"]["status"] = "passed"
                except Exception as error:
                    item["webgl"]["status"] = "failed"
                    item["webgl"]["error"] = str(error)
                    raise
                finally:
                    page.close()
        finally:
            browser.close()


def prepare_template(template, shader_id, out, inputs, options, source_commit, entries, source_files, require_compiler):
    project = out / template
    result = successful_cli(["init", "--template", template, "--name", "Template smoke", "--out", str(project)], options)
    require(result["status"] == "created" and result["shader_id"] == shader_id,
            "The template initialized an unexpected shader")
    required = ("main.frag", "project.json", "index.html", "brief.md", "delivery.json", "README.md",
                "upstream/LICENSE.txt", "upstream/credit.md", "upstream/THIRD_PARTY_NOTICES.md")
    for name in required:
        require((project / name).is_file(), "Missing deliverable: " + name)
    source = (project / "main.frag").read_bytes()
    metadata = read_json(project / "project.json")
    entry = entries[shader_id]
    inspected = successful_cli(["inspect", shader_id], options)
    require(metadata["id"] == shader_id and metadata["source_commit"] == source_commit and
            metadata["generator"] == "koryao-shader-studio/1.1.0",
            "The template did not use the pinned v1.1 source contract")
    require(metadata.get("modified_from_upstream") is False and
            git_blob_sha(source) == metadata["upstream_blob_sha"] == entry["source_blob_sha"] == inspected["source_blob_sha"],
            "Template source bytes differ from the pinned original shader")
    require(metadata["source_url"] == inspected["source_url"], "The template lost its original source URL")
    attribution = {}
    for exported, original in (("LICENSE.txt", "LICENSE"), ("THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md"),
                               ("credit.md", "credit.md")):
        data = (project / "upstream" / exported).read_bytes()
        record = source_files[original]
        require(len(data) == record["size"] and git_blob_sha(data) == record["sha"],
                "Exported attribution differs from the pinned source: " + original)
        attribution[exported] = record["sha"]
    if entry.get("library_recipe"):
        data = (project / "library.glsl").read_bytes()
        require(sha256(data) == entry["library_recipe"]["output_sha256"],
                "The exported library differs from its pinned assembly")
    delivery = read_json(project / "delivery.json")
    require(delivery["design_intent_applied"] is False and delivery["video_encoding"] == "not_run",
            "The template claimed design changes or video encoding during initialization")
    before = check_read(project, successful_cli(["project-read", str(project)], options), source, {}, 0, False)
    check_payload(project, before)
    # Persist test dimensions through the public API. The source stays original,
    # and the saved snapshot makes the original initialization reviewable.
    current, update = update_project(project, before, source, PREVIEW_SETTINGS, inputs, options)
    rebuild(project, current, source, PREVIEW_SETTINGS, options)
    code, compiled = cli(["validate", str(project / "main.frag")], options)
    require((code, compiled.get("status")) in ((0, "passed"), (2, "not_run")),
            "Compiler validation failed: " + json.dumps(compiled))
    require(not require_compiler or code == 0, "The required real compiler did not run: " + json.dumps(compiled))
    return {
        "template": template, "shader_id": shader_id, "project_dir": str(project),
        "source_commit": metadata["source_commit"], "source_sha256": sha256(source),
        "source_git_blob_sha": git_blob_sha(source), "original_source_verified": True,
        "attribution_git_blobs": attribution, "html_payload_verified": True,
        "settings_update": update, "compile": compiled, "webgl": {"status": "not_run"},
    }


def edit_and_render(out, inputs, options, evidence, require_browser):
    """Exercise edit/build/render through the launcher, including its lazy import."""
    project = out / "shader-study"
    before = successful_cli(["project-read", str(project)], options)
    source = (project / "main.frag").read_bytes() + b"\n// Template smoke: edited through project-update.\n"
    source_file = inputs / "edited-gear.frag"
    source_file.write_bytes(source)
    settings = {"width": 80, "height": 60, "time": 1.75, "uniforms": {}}
    current, update = update_project(project, before, source, settings, inputs, options, source_file)
    require(current["modified_from_upstream"] is True and current["validation"]["source_hash_verified"] is False,
            "The edited source was incorrectly reported as the upstream original")
    evidence["project_edit"] = {**update, "project_dir": str(project), "html_payload_verified": False}
    saved = {path.relative_to(project).as_posix(): sha256(path.read_bytes())
             for path in project.rglob("*") if path.is_file()}
    code, stale = cli(["project-update", str(project), "--expected-sha256", before["source_sha256"],
                       "--source-file", str(source_file)], options)
    require(code == 1 and stale.get("error", {}).get("code") == "stale_project_hash",
            "The public CLI did not reject an outdated source hash")
    require(saved == {path.relative_to(project).as_posix(): sha256(path.read_bytes())
                      for path in project.rglob("*") if path.is_file()},
            "A rejected stale-hash update changed project files")
    evidence["project_edit"]["stale_hash_rejected_without_changes"] = True
    current = rebuild(project, current, source, settings, options)
    evidence["project_edit"]["html_payload_verified"] = True

    output = out / "cli-render"
    code, result = cli(["render", str(project), "--out", str(output), "--width", "64", "--height", "48",
                        "--time", "2.2", "--timeout", "90"], options)
    evidence["cli_render"] = {**result, "cli_exit_code": code}
    status = result.get("status")
    require(status in {"rendered", "failed", "not_run"} and code == {"rendered": 0, "failed": 1, "not_run": 2}[status],
            "Render status and CLI exit code disagree: " + json.dumps(result))
    report_path = output / "render-report.json"
    require(Path(result["report_file"]) == report_path and report_path.is_file(),
            "The CLI did not save its render evidence")
    saved_report = read_json(report_path)
    require(all(result.get(key) == value for key, value in saved_report.items()),
            "Saved render evidence differs from the CLI result")
    require(result["source_sha256"] == current["source_sha256"] and result["revision"] == current["revision"] and
            result["source_commit"] == current["metadata"]["source_commit"],
            "Render evidence describes another source revision")
    require((result["width"], result["height"], result["time"]) == (64, 48, 2.2) and
            result["project_settings"] == current["effective_settings"] and
            result["render_settings"] == {"width": 64, "height": 48, "time": 2.2, "uniforms": {}},
            "The render report lost persistent settings or one-frame overrides")
    require(result["visual_review"] == "not_run" and result.get("project_recording", {}).get("recorded") is True,
            "The render attempt was not honestly recorded in the project")
    after = check_read(project, successful_cli(["project-read", str(project)], options),
                       source, settings, current["revision"], False)
    check_payload(project, after)
    delivery = read_json(project / "delivery.json")
    require(result.get("delivery_updated") is True and delivery["validation"] == after["validation"] and
            delivery["last_render"]["status"] == status and delivery["last_render"]["source_sha256"] == current["source_sha256"],
            "Template delivery evidence does not reflect the actual render attempt")
    evidence["project_edit"]["render_overrides_did_not_change_settings"] = True
    if status == "rendered":
        png = output / "preview.png"
        require(Path(result["png_file"]) == png and png.is_file(), "A rendered result has no actual PNG")
        data = png.read_bytes()
        require(len(data) >= 33 and data[:8] == b"\x89PNG\r\n\x1a\n" and
                data[12:16] == b"IHDR" and struct.unpack(">II", data[16:24]) == (64, 48),
                "The PNG header does not match the requested dimensions")
        require(result["png_bytes"] == len(data) and result["png_sha256"] == sha256(data),
                "The saved PNG bytes differ from their recorded identity")
        webgl = result["webgl"]
        require(webgl["status"] == "ready" and all(webgl[key] is True for key in ("compiled", "linked", "drawn")) and
                webgl["gl_error"] == 0 and webgl["read_pixels_gl_error"] == 0 and
                webgl["compiled_fragment_sha256"] == webgl["source_sha256"] == current["source_sha256"] and
                webgl["revision"] == current["revision"] and
                (webgl["width"], webgl["height"], webgl["time"], webgl["frame"]) == (64, 48, 2.2, 0),
                "The PNG lacks matching real compile/link/draw evidence")
        require(re.fullmatch(r"[0-9a-f]{64}", result["pixel_sha256"]) and
                result["pixel_sha256"] == webgl["pixel_sha256"], "The framebuffer hash is missing or inconsistent")
    elif status == "not_run":
        require(result.get("reason") in {"playwright_missing", "chromium_unavailable", "webgl2_unavailable", "browser_runtime_error"},
                "The required gear shader was skipped for an unexpected reason: " + json.dumps(result))
        require(not (output / "preview.png").exists() and not result.get("png_file"),
                "An unavailable render incorrectly produced a PNG claim")
        require(after["validation"]["browser_render"] == "not_run", "Unavailable browser execution was recorded as rendered")
        require(not require_browser, "The required CLI PNG render could not run (" + result["reason"] + "); see " + str(report_path))
    else:
        raise RuntimeError("The CLI PNG render failed (" + str(result.get("reason", "unknown")) + "); see " + str(report_path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--cache-dir")
    parser.add_argument("--skill-root")
    parser.add_argument("--source-root")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--browser", action="store_true", help="Also draw all four original template shaders and two motion times")
    parser.add_argument("--browser-executable", help="Chromium path for the four-template browser checks only")
    parser.add_argument("--require-browser", action="store_true", help="Require the CLI PNG attempt to render instead of reporting unavailable")
    parser.add_argument("--require-compiler", action="store_true")
    args = parser.parse_args()
    out = Path(args.out).expanduser().resolve()
    if out == ROOT or ROOT in out.parents or out.exists():
        parser.error("--out must be a new directory outside the repository")
    out.mkdir(parents=True)
    inputs = out / "inputs"
    inputs.mkdir()
    options = []
    for key in ("cache_dir", "skill_root", "source_root"):
        if getattr(args, key):
            options.extend(["--" + key.replace("_", "-"), str(Path(getattr(args, key)).expanduser().resolve())])
    if args.offline:
        options.append("--offline")
    evidence = {
        "schema_version": 2, "status": "failed", "created_at": datetime.now(timezone.utc).isoformat(),
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "projects": [], "visual_review": "not_run",
        "cli_render": {"status": "not_run", "reason": "not_attempted"},
        "browser_required": args.require_browser,
        "coverage": "Four original template sources, attribution, HTML and persistent settings; optional 64 × 48 WebGL2 samples. One source edit and CLI PNG attempt for mechanical/02. No all-catalogue, visual-review, video or provider-client claim.",
    }
    try:
        if not args.skill_root:
            successful_cli(["setup"], options)
        toolchain, entries, source_files = verified_skill(options)
        evidence["toolchain"] = toolchain
        for template, shader_id in TEMPLATES.items():
            evidence["projects"].append(prepare_template(
                template, shader_id, out, inputs, options, toolchain["source_commit"],
                entries, source_files, args.require_compiler,
            ))
        if args.browser:
            render(evidence["projects"], args.browser_executable)
        edit_and_render(out, inputs, options, evidence, args.require_browser)
        evidence["status"] = "passed"
    except Exception as error:
        evidence["error"] = str(error)
        traceback.print_exc(file=sys.stderr)
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": evidence["status"], "projects": len(evidence["projects"]), "evidence": str(out / "evidence.json"),
                      "browser_requested": args.browser, "browser_required": args.require_browser,
                      "cli_render": evidence["cli_render"]["status"]}, indent=2))
    return 0 if evidence["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
