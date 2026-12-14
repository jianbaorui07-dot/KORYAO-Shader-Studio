#!/usr/bin/env python3
"""Exercise the published CLI against real sources and optional real WebGL2.

This script is an integration gate, separate from the offline unit suite.
Generated projects and evidence must be placed outside the repository.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback


ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "tools" / "studio.py"
TEMPLATES = ("shader-study", "material-study", "web-background", "motion-study")


def cli(arguments, options):
    process = subprocess.run([sys.executable, str(CLI), *options, *arguments], cwd=ROOT, text=True, capture_output=True, timeout=240)
    try:
        result = json.loads(process.stdout)
    except ValueError as error:
        raise RuntimeError("CLI did not return JSON: " + process.stdout + process.stderr) from error
    return process.returncode, result


RESOLUTION_FIXTURE = r"""(() => {
  const lookup = Document.prototype.getElementById;
  Document.prototype.getElementById = function(id) {
    const element = lookup.call(this, id);
    if (this === document && id === 'resolution' && element instanceof HTMLSelectElement) {
      element.add(new Option('CI render: 64 pixels', '64'));
      element.value = '64';
      Document.prototype.getElementById = lookup;
    }
    return element;
  };
})();"""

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
                page.add_init_script(RESOLUTION_FIXTURE)
                try:
                    page.goto((Path(item["project_dir"]) / "index.html").as_uri(), wait_until="load", timeout=90000)
                    page.wait_for_function("window.__KORYAO_SHADER_REPORT__?.drawn === true || window.__KORYAO_SHADER_REPORT__?.error", timeout=90000)
                    first = page.evaluate(PIXELS)
                    first_pixels = check_frame(first)
                    item["webgl"] = {"status": "checking", "first_frame": first, "software_rendering_requested": True, "visual_review": "not_run"}
                    screenshot = Path(item["project_dir"]) / "smoke.png"
                    page.screenshot(path=str(screenshot))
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True)
    parser.add_argument("--cache-dir")
    parser.add_argument("--skill-root")
    parser.add_argument("--source-root")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--browser-executable")
    parser.add_argument("--require-compiler", action="store_true")
    args = parser.parse_args()
    out = Path(args.out).expanduser().resolve()
    if out == ROOT or ROOT in out.parents or out.exists():
        parser.error("--out must be a new directory outside the repository")
    out.mkdir(parents=True)
    options = []
    for key in ("cache_dir", "skill_root", "source_root"):
        if getattr(args, key):
            options.extend(["--" + key.replace("_", "-"), str(Path(getattr(args, key)).expanduser().resolve())])
    if args.offline:
        options.append("--offline")
    evidence = {"schema_version": 1, "status": "failed", "created_at": datetime.now(timezone.utc).isoformat(), "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(), "projects": [], "visual_review": "not_run", "coverage": "Four template defaults; 64-pixel software WebGL2 samples when requested. No all-catalogue or provider-client claim."}
    try:
        if not args.skill_root:
            code, result = cli(["setup"], options)
            if code:
                raise RuntimeError("Toolchain setup failed: " + json.dumps(result))
        for template in TEMPLATES:
            project = out / template
            code, result = cli(["init", "--template", template, "--name", "Template smoke", "--out", str(project)], options)
            if code:
                raise RuntimeError("Project creation failed: " + json.dumps(result))
            required = ("main.frag", "project.json", "index.html", "brief.md", "delivery.json", "README.md", "upstream/LICENSE.txt", "upstream/credit.md", "upstream/THIRD_PARTY_NOTICES.md")
            for name in required:
                if not (project / name).is_file():
                    raise RuntimeError("Missing deliverable: " + name)
            metadata = json.loads((project / "project.json").read_text(encoding="utf-8"))
            if metadata.get("modified_from_upstream") is not False:
                raise RuntimeError("Template unexpectedly changed the upstream shader")
            code, compiled = cli(["validate", str(project / "main.frag")], options)
            if code not in (0, 2) or (args.require_compiler and code != 0):
                raise RuntimeError("Compiler validation failed: " + json.dumps(compiled))
            evidence["projects"].append({"template": template, "shader_id": metadata["id"], "project_dir": str(project), "source_commit": metadata["source_commit"], "compile": compiled, "webgl": {"status": "not_run"}})
        if args.browser:
            render(evidence["projects"], args.browser_executable)
        evidence["status"] = "passed"
    except Exception as error:
        evidence["error"] = str(error)
        traceback.print_exc(file=sys.stderr)
    (out / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": evidence["status"], "projects": len(evidence["projects"]), "evidence": str(out / "evidence.json"), "browser_requested": args.browser}, indent=2))
    return 0 if evidence["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
