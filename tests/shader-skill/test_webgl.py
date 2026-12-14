#!/usr/bin/env python3
"""Eight real-browser integration cases for KORYAO Shader Studio.

Python 3.10+, with the Python Playwright package and its matching Chromium:
  python -m pip install playwright
  python -m playwright install --with-deps chromium
  python test_webgl.py --skill-root PATH --source-root PATH --out PATH

The source checkout must contain the pinned upstream files. The Skill may live
anywhere. Export projects use an independent temporary directory, so --out may
be a CI artifact directory inside the checkout. No source or Skill is edited.

Exit codes: 0 = all eight cases passed, 1 = a case/setup failed, 2 = browser or
WebGL2 unavailable (NOT a pass). PNGs, actual driver state and readPixels
statistics are written to --out. These tests establish sampled runtime behavior,
not a visual match against the upstream previews or coverage of all 1000 works.

The sole page fixture adds a small Resolution option before the first draw.
It never replaces WebGL methods, shaders, uniforms, draw calls, or the report.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
from datetime import datetime, timezone
import functools
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
import traceback


PIN = "fbd8580b87b6b29578f3a4a0f9249128a7de64c9"
FLOAT, INT, UINT, BOOL = 5126, 5124, 5125, 35670
VEC2, VEC3, SAMPLER2D = 35664, 35665, 35678
CASES = (
    {"name": "01-mechanical", "id": "mechanical/02", "family": "numbered",
     "kind": "standalone", "time": 1.2,
     "purpose": "Original standalone; editable rebuild and intentional compiler failure."},
    {"name": "02-fibres-uint", "id": "fibres/09", "family": "numbered",
     "kind": "standalone", "time": 1.2,
     "purpose": "Original uint uniform and nonzero fibre camera/light defaults."},
    {"name": "03-terrain-bool", "id": "terrain/02", "family": "numbered",
     "kind": "standalone", "time": 1.2,
     "purpose": "Original standalone bool uniform."},
    {"name": "04-hosted", "id": "sculpt/21", "family": "numbered",
     "kind": "hosted", "time": 1.2,
     "purpose": "Hosted playable source, with camera/light/open controls."},
    {"name": "05-interface", "id": "interfaces/01", "family": "numbered",
     "kind": "hosted", "time": 1.2,
     "purpose": "Camera-only interface; real bool false and bound receiver sampler."},
    {"name": "06-atlas-fallback", "id": "showcases/sdf3d/fn-100-sampleSdfAtlas",
     "family": "showcase", "time": 0.85,
     "purpose": "Real sampler2D and analytic fallback without the optional atlas."},
    {"name": "07-hero-time", "id": "showcases/examples/example-lensed-disk",
     "family": "showcase", "time": 4.0,
     "purpose": "Unchanged DISK_PASS=0 and default hero time greater than three seconds."},
    {"name": "08-animation", "id": "showcases/common/fn-005-rot2",
     "family": "showcase", "time": 0.46,
     "purpose": "Two real readPixels frames at opposite needle oscillation half-cycles."},
)


# This temporary DOM fixture selects a smaller real render target before draw().
# The native lookup is restored immediately after locating the existing select.
# Generated HTML and its shader payload remain unchanged on disk and on the wire.
RESOLUTION_FIXTURE = r"""(() => {
  const nativeLookup = Document.prototype.getElementById;
  Document.prototype.getElementById = function(id) {
    const element = nativeLookup.call(this, id);
    if (this === document && id === 'resolution' && element instanceof HTMLSelectElement) {
      const option = new Option('CI small render', String(__WIDTH__));
      element.add(option); element.value = String(__WIDTH__);
      window.__KORYAO_TEST_RESOLUTION__ = {width: __WIDTH__, configured: true};
      Document.prototype.getElementById = nativeLookup;
    }
    return element;
  };
})();"""


# Read the actual current program and GPU pixels independently of the viewer's
# report. gl.finish/readPixels synchronizes submitted work; no mock draw is used.
CAPTURE = r"""() => {
  const canvas = document.getElementById('canvas');
  const gl = canvas && canvas.getContext('webgl2');
  if (!gl || gl.isContextLost()) throw new Error('No live WebGL2 context');
  const program = gl.getParameter(gl.CURRENT_PROGRAM);
  if (!program) throw new Error('No current WebGL program');
  const serialize = value => ArrayBuffer.isView(value) ? Array.from(value) : value;
  const uniforms = {};
  for (let i = 0; i < gl.getProgramParameter(program, gl.ACTIVE_UNIFORMS); i++) {
    const item = gl.getActiveUniform(program, i);
    uniforms[item.name.replace(/\[0\]$/, '')] = {
      gl_name: item.name, type: item.type, size: item.size,
      value: serialize(gl.getUniform(program, gl.getUniformLocation(program, item.name)))
    };
  }
  const shaders = gl.getAttachedShaders(program).map(shader => ({
    type: gl.getShaderParameter(shader, gl.SHADER_TYPE),
    compiled: gl.getShaderParameter(shader, gl.COMPILE_STATUS),
    source: gl.getShaderSource(shader), log: gl.getShaderInfoLog(shader)
  }));
  const samplers = {};
  const priorUnit = gl.getParameter(gl.ACTIVE_TEXTURE);
  for (const [name, uniform] of Object.entries(uniforms)) {
    if (uniform.type !== gl.SAMPLER_2D) continue;
    const units = Array.isArray(uniform.value) ? uniform.value : [uniform.value];
    samplers[name] = units.map(unit => {
      gl.activeTexture(gl.TEXTURE0 + unit);
      const bound = !!gl.getParameter(gl.TEXTURE_BINDING_2D);
      return {unit, bound,
        min_filter: bound ? gl.getTexParameter(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER) : null,
        mag_filter: bound ? gl.getTexParameter(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER) : null,
        wrap_s: bound ? gl.getTexParameter(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S) : null,
        wrap_t: bound ? gl.getTexParameter(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T) : null};
    });
  }
  gl.activeTexture(priorUnit);
  const errorBeforeRead = gl.getError();
  gl.finish();
  const pixels = new Uint8Array(canvas.width * canvas.height * 4);
  gl.readPixels(0, 0, canvas.width, canvas.height, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
  const errorAfterRead = gl.getError();
  let binary = '';
  for (let start = 0; start < pixels.length; start += 8192)
    binary += String.fromCharCode(...pixels.subarray(start, start + 8192));
  const payload = JSON.parse(document.getElementById('shader-payload').textContent);
  const extension = gl.getExtension('WEBGL_debug_renderer_info');
  return {
    report: JSON.parse(JSON.stringify(window.__KORYAO_SHADER_REPORT__)),
    actual: {width: canvas.width, height: canvas.height,
      viewport: Array.from(gl.getParameter(gl.VIEWPORT)),
      linked: gl.getProgramParameter(program, gl.LINK_STATUS),
      renderer: gl.getParameter(extension ? extension.UNMASKED_RENDERER_WEBGL : gl.RENDERER),
      version: gl.getParameter(gl.VERSION), shaders, uniforms, samplers,
      gl_error_before_read: errorBeforeRead, gl_error_after_read: errorAfterRead},
    fixture: window.__KORYAO_TEST_RESOLUTION__,
    payload_modified: payload.modified, payload_fragment: payload.fragment,
    edition: document.getElementById('edition').textContent,
    injected_script_ran: globalThis.__KORYAO_INJECTED_TEST__ === true,
    controls: Object.fromEntries(['camera-field', 'light-field', 'open-field', 'camera-note']
      .map(id => [id, !document.getElementById(id).hidden])),
    rgba_base64: btoa(binary), png: canvas.toDataURL('image/png')
  };
}"""


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def close_enough(actual, expected):
    if isinstance(expected, (list, tuple)):
        return isinstance(actual, list) and len(actual) == len(expected) and all(
            close_enough(a, b) for a, b in zip(actual, expected))
    if isinstance(expected, bool):
        return actual is expected or type(actual) is int and actual == int(expected)
    return isinstance(actual, (int, float)) and math.isclose(actual, expected, rel_tol=1e-5, abs_tol=1e-5)


def uniform(frame, name, gl_type, value=None):
    item = frame["actual"]["uniforms"].get(name)
    require(item is not None, f"Expected an active {name} uniform")
    require(item["type"] == gl_type, f"{name}: actual GL type {item['type']} != {gl_type}")
    if value is not None:
        require(close_enough(item["value"], value), f"{name}: {item['value']!r} != {value!r}")


def pixel_statistics(data):
    require(len(data) >= 4 and len(data) % 4 == 0, "Invalid RGBA byte count")
    count = len(data) // 4
    minima = [min(data[channel::4]) for channel in range(3)]
    maxima = [max(data[channel::4]) for channel in range(3)]
    colors = len({data[index:index + 3] for index in range(0, len(data), 4)})
    luma = [.2126 * data[i] + .7152 * data[i + 1] + .0722 * data[i + 2]
            for i in range(0, len(data), 4)]
    mean = sum(luma) / count
    return {"pixel_count": count, "rgb_min": minima, "rgb_max": maxima,
            "unique_rgb": colors, "luma_mean": mean,
            "luma_variance": sum((value - mean) ** 2 for value in luma) / count,
            "rgba_sha256": hashlib.sha256(data).hexdigest(),
            "nonuniform": colors >= 8 and max(b - a for a, b in zip(minima, maxima)) >= 4}


def pixel_difference(first, second):
    require(len(first) == len(second), "Animation frame dimensions differ")
    total, changed, maximum = 0, 0, 0
    for i in range(0, len(first), 4):
        differences = [abs(first[i + c] - second[i + c]) for c in range(3)]
        total += sum(differences)
        maximum = max(maximum, *differences)
        changed += max(differences) >= 2
    count = len(first) // 4
    return {"changed_pixels_at_least_2": changed, "changed_fraction": changed / count,
            "rgb_mean_absolute_difference": total / (3 * count), "max_difference": maximum}


def write_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def load_core(skill_root):
    specification = importlib.util.spec_from_file_location(
        "koryao_real_webgl_core", skill_root / "scripts/shader_core.py")
    require(specification is not None and specification.loader is not None, "Cannot load Skill core")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


async def wait_for_viewer(page):
    await page.wait_for_function("""() => {
      const r = window.__KORYAO_SHADER_REPORT__;
      return r && (r.status === 'ready' || (r.status === 'error' && typeof r.error === 'string'));
    }""")


async def capture(page, directory, label, expected_fragment, expected_width, aspect, expected_time):
    frame = await page.evaluate(CAPTURE)
    data = base64.b64decode(frame.pop("rgba_base64"), validate=True)
    png = frame.pop("png")
    require(png.startswith("data:image/png;base64,"), "Canvas did not return a PNG")
    (directory / f"{label}.png").write_bytes(base64.b64decode(png.split(",", 1)[1], validate=True))
    frame["png"] = f"{label}.png"
    frame["pixels"] = pixel_statistics(data)
    payload_fragment = frame.pop("payload_fragment")
    frame["payload_fragment_sha256"] = hashlib.sha256(payload_fragment.encode()).hexdigest()
    fragment_matches = []
    for shader in frame["actual"]["shaders"]:
        source = shader.pop("source")
        shader["sha256"] = hashlib.sha256(source.encode()).hexdigest()
        if shader["type"] == 35632:  # GL_FRAGMENT_SHADER
            fragment_matches.append(source.encode() == expected_fragment)
    # Save evidence even if an assertion below fails.
    write_json(directory / f"{label}.json", frame)
    report, actual = frame["report"], frame["actual"]
    require(frame["fixture"] == {"width": expected_width, "configured": True}, "Small-render fixture did not run")
    require(payload_fragment.encode() == expected_fragment, "Viewer payload did not use the exported/edited source bytes")
    require(fragment_matches == [True], "The actual GL fragment source differs from main.frag")
    require(actual["linked"] and len(actual["shaders"]) == 2
            and all(shader["compiled"] for shader in actual["shaders"]), "Actual shader compile/link failed")
    require(report["status"] == "ready" and all(report[key] for key in ("compiled", "linked", "drawn")),
            f"Viewer did not report a completed real draw: {report}")
    require(report["gl_error"] == actual["gl_error_before_read"] == actual["gl_error_after_read"] == 0,
            "The actual draw/readPixels sequence produced a GL error")
    height = max(1, math.floor(expected_width * aspect[1] / aspect[0] + .5))
    require((actual["width"], actual["height"]) == (expected_width, height), "Unexpected render target size")
    require((report["width"], report["height"]) == (actual["width"], actual["height"]), "Report dimensions differ from canvas")
    require(actual["viewport"] == [0, 0, expected_width, height], "Actual viewport differs from canvas")
    require(len(data) == expected_width * height * 4, "readPixels returned an unexpected byte count")
    require(report["frames"] >= 1 and close_enough(report["time"], expected_time), "Wrong frame count or time")
    require(frame["pixels"]["nonuniform"], "Actual pixels are uniform or nearly uniform")
    require(not frame["injected_script_ran"], "Source comment escaped its JSON payload and executed HTML")
    reported = {item["name"] for item in report["active_uniforms"]}
    require(reported == set(actual["uniforms"]), "Reported uniforms differ from actual GL reflection")
    return frame, data


async def run_case(browser, library, source_root, projects, artifact_root, origin, case, width, timeout):
    result = {**case, "status": "failed", "checks": [], "frames": [], "visual_match": "not_tested"}
    directory = artifact_root / case["name"]
    directory.mkdir()
    context = None
    page = None
    started = time.monotonic()
    logs, errors, external_requests = [], [], []
    try:
        entry = library.inspect(case["id"])
        require(entry["family"] == case["family"], "Unexpected catalog family")
        if "kind" in case:
            require(entry["kind"] == case["kind"], "Unexpected standalone/hosted classification")
        project = projects / case["name"]
        result["export"] = library.export(case["id"], project)
        original = (source_root / entry["source_path"]).read_bytes()
        require((project / "main.frag").read_bytes() == original, "Export differs from the pinned source checkout")
        result["source_sha256"] = hashlib.sha256(original).hexdigest()
        result["build"] = library.build(project)
        require(result["build"]["modified_from_upstream"] is False, "An original export was marked as modified")
        result["checks"].append("real_core_export_build_and_source_identity")
        context = await browser.new_context(viewport={"width": 1000, "height": 800}, device_scale_factor=1)
        context.set_default_timeout(timeout * 1000)

        async def offline_route(route):
            if route.request.url.startswith(origin + "/"):
                await route.continue_()
            else:
                external_requests.append(route.request.url)
                await route.abort()

        await context.route("**/*", offline_route)
        page = await context.new_page()
        page.on("console", lambda message: logs.append({"type": message.type, "text": message.text}))
        page.on("pageerror", lambda error: errors.append(str(error)))
        await page.add_init_script(RESOLUTION_FIXTURE.replace("__WIDTH__", str(width)))
        await page.goto(f"{origin}/{case['name']}/index.html", wait_until="load")
        await wait_for_viewer(page)
        frame, first_pixels = await capture(page, directory, "original", original, width,
                                            entry["aspect_ratio"], case["time"])
        result["frames"].append("original.json")
        require(frame["payload_modified"] is False and frame["edition"] == "Original GLSL", "Original provenance label is wrong")
        time_name = "uTime" if case["family"] == "numbered" else "iTime"
        resolution_name = "uResolution" if case["family"] == "numbered" else "iResolution"
        resolution = [frame["actual"]["width"], frame["actual"]["height"]]
        uniform(frame, time_name, FLOAT, case["time"])
        uniform(frame, resolution_name, VEC2 if case["family"] == "numbered" else VEC3,
                resolution if case["family"] == "numbered" else resolution + [1])
        result["checks"].append("driver_compile_link_exact_source_readpixels_nonuniform")

        if case["id"] == "fibres/09":
            uniform(frame, "uWindID", UINT, 0)
            uniform(frame, "uCamPos", VEC3, [.22, .28, 2.4])
            uniform(frame, "uCamTarget", VEC3, [.05, 0, 0])
            uniform(frame, "uCamFov", FLOAT, 35)
            uniform(frame, "uLightMask", INT, 7)
            uniform(frame, "uInternalLight", FLOAT, .35)
            result["checks"].append("actual_uint_reflection_and_fibre_defaults")
            result["coverage_limit"] = "uWindID is the original zero default; this case does not prove nonzero uint setter behavior."
        elif case["id"] == "terrain/02":
            uniform(frame, "uReference", BOOL, False)
            result["checks"].append("actual_standalone_bool_default")
        elif case["id"] == "sculpt/21":
            for control in ("camera-field", "light-field", "open-field"):
                require(frame["controls"][control], f"Expected active control: {control}")
            result["checks"].append("hosted_live_source_and_supported_controls")
        elif case["id"] == "interfaces/01":
            require(entry["render_policy"] == "camera_only", "Interface policy is not camera_only")
            uniform(frame, "uHasReceiver", BOOL, False)
            uniform(frame, "uReceiver", SAMPLER2D)
            require(frame["controls"]["camera-note"], "Camera-only limitation is not visible")
            require(any("receiver" in item.lower() for item in frame["report"]["warnings"]), "Receiver limitation is missing from report")
            require(all(item["bound"] for item in frame["actual"]["samplers"]["uReceiver"]), "Receiver sampler is incomplete/unbound")
            result["checks"].append("camera_only_false_receiver_and_visible_limitation")
        elif case["id"] == "showcases/sdf3d/fn-100-sampleSdfAtlas":
            uniform(frame, "iChannel0", SAMPLER2D)
            samplers = frame["actual"]["samplers"]["iChannel0"]
            require(all(item["bound"] and item["min_filter"] == 9728 and item["wrap_s"] == 33071
                        and item["wrap_t"] == 33071 for item in samplers), "Fallback sampler is not bound with nearest/clamp parameters")
            require(any("placeholder" in item.lower() for item in frame["report"]["warnings"]), "Placeholder input is not disclosed")
            result["checks"].append("original_atlas_fallback_draw_with_bound_placeholder")
        elif case["id"] == "showcases/examples/example-lensed-disk":
            require(re.search(rb"#define\s+DISK_PASS\s+0\b", original) is not None, "Expected original direct disk pass")
            result["checks"].append("actual_hero_time_4_seconds_not_modulo_3")
        elif case["id"] == "showcases/common/fn-005-rot2":
            await page.locator("#time-number").fill("1.96")
            await page.locator("#time-number").dispatch_event("change")
            await wait_for_viewer(page)
            second, second_pixels = await capture(page, directory, "time-1.96", original, width,
                                                  entry["aspect_ratio"], 1.96)
            result["frames"].append("time-1.96.json")
            uniform(second, "iTime", FLOAT, 1.96)
            difference = pixel_difference(first_pixels, second_pixels)
            result["animation_difference"] = difference
            require(difference["changed_fraction"] >= .001
                    and difference["rgb_mean_absolute_difference"] >= .01,
                    f"The two requested animation times have no meaningful pixel change: {difference}")
            result["checks"].append("actual_pixels_differ_at_0.46_and_1.96_seconds")

        if case["id"] == "mechanical/02":
            require(not frame["controls"]["camera-field"] and not frame["controls"]["light-field"],
                    "A shader without camera/light uniforms has invented controls")
            # A comment is a deliberate source edit with no visual change expected.
            # It also checks JSON escaping in a real browser, not just string tests.
            edited = original + b"\n// edited source: </script><script>globalThis.__KORYAO_INJECTED_TEST__=true</script>\n"
            (project / "main.frag").write_bytes(edited)
            rebuilt = library.build(project)
            require(rebuilt["modified_from_upstream"] is True, "Edited source was not marked as a derivative")
            metadata = json.loads((project / "project.json").read_text())
            require(metadata["modified_from_upstream"] is True
                    and metadata["current_fragment_sha256"] == hashlib.sha256(edited).hexdigest(),
                    "Rebuilt metadata did not track the edited source")
            await page.reload(wait_until="load")
            await wait_for_viewer(page)
            changed, _ = await capture(page, directory, "edited", edited, width, entry["aspect_ratio"], 1.2)
            result["frames"].append("edited.json")
            require(changed["payload_modified"] is True and changed["edition"] == "Edited derivative",
                    "The rebuilt viewer did not expose the derivative provenance")
            result["checks"].append("edited_main_rebuild_actual_compilation_provenance_and_json_safety")

            (project / "main.frag").write_bytes(original + b"\n#error KORYAO_EXPECTED_COMPILATION_FAILURE\n")
            library.build(project)
            await page.reload(wait_until="load")
            await wait_for_viewer(page)
            failure = await page.evaluate("""() => {
              const gl = document.getElementById('canvas').getContext('webgl2');
              return {report: window.__KORYAO_SHADER_REPORT__,
                visible_error: !document.getElementById('failure').hidden,
                error_text: document.getElementById('error-text').textContent,
                has_current_program: !!(gl && gl.getParameter(gl.CURRENT_PROGRAM))};
            }""")
            write_json(directory / "expected-compile-error.json", failure)
            await page.screenshot(path=str(directory / "expected-compile-error.png"))
            failed_report = failure["report"]
            require(failed_report["status"] == "error" and not any(failed_report[key]
                    for key in ("compiled", "linked", "drawn")) and failed_report["frames"] == 0,
                    "Invalid GLSL was incorrectly reported as ready/compiled/drawn")
            require(failure["visible_error"] and not failure["has_current_program"],
                    "Compile error did not stop the viewer visibly")
            require("Fragment shader compilation failed" in failure["error_text"]
                    and "KORYAO_EXPECTED_COMPILATION_FAILURE" in failure["error_text"],
                    "Failure was not the deliberate GLSL compiler diagnostic")
            result["checks"].append("intentional_glsl_compile_error_is_error_never_ready")

        require(not errors, f"Uncaught page errors: {errors}")
        require(not external_requests, f"Offline viewer attempted external requests: {external_requests}")
        require((source_root / entry["source_path"]).read_bytes() == original, "Pinned upstream source was modified")
        result["status"] = "passed"
    except Exception as error:
        result["error"] = f"{type(error).__name__}: {error}"
        result["traceback"] = traceback.format_exc()
        if page and not page.is_closed():
            try:
                result["last_report"] = await asyncio.wait_for(
                    page.evaluate("() => window.__KORYAO_SHADER_REPORT__ || null"), timeout=5)
                await asyncio.wait_for(page.screenshot(path=str(directory / "failure.png")), timeout=5)
            except Exception:
                pass
    finally:
        if context:
            try:
                await asyncio.wait_for(context.close(), timeout=10)
            except Exception:
                pass
        result["elapsed_seconds"] = round(time.monotonic() - started, 3)
        result["console"] = logs
        result["page_errors"] = errors
        result["external_requests"] = external_requests
        write_json(directory / "result.json", result)
    return result


async def run(arguments, summary):
    try:
        from playwright.async_api import async_playwright
    except ImportError as error:
        summary.update(status="not_run", environment_error=str(error),
                       next_step="Install the Python playwright package and matching Chromium.")
        return 2
    core = load_core(arguments.skill_root)
    with tempfile.TemporaryDirectory(prefix="koryao-webgl-") as temporary:
        work = Path(temporary)
        projects = work / "projects"
        projects.mkdir()
        library = core.ShaderLibrary(source_root=arguments.source_root,
                                     cache_dir=work / "cache", offline=True)
        require(library.commit == PIN, "These pinned test cases need review for a different source version")
        handler = functools.partial(QuietHandler, directory=str(projects))
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        try:
            async with async_playwright() as playwright:
                browser = None
                try:
                    options = {"headless": True, "args": ["--use-gl=angle", "--use-angle=swiftshader",
                               "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"], "timeout": 60000}
                    if arguments.browser:
                        options["executable_path"] = str(arguments.browser)
                    browser = await playwright.chromium.launch(**options)
                    probe = await browser.new_page()
                    environment = await probe.evaluate("""() => {
                      const canvas = document.createElement('canvas');
                      const gl = canvas.getContext('webgl2');
                      if (!gl) return {webgl2: false};
                      const ext = gl.getExtension('WEBGL_debug_renderer_info');
                      return {webgl2: true, version: gl.getParameter(gl.VERSION),
                        renderer: gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER)};
                    }""")
                    await probe.close()
                    summary["browser"] = {"version": browser.version, **environment,
                                          "launch_args": options["args"], "software_rendering_requested": True}
                    if not environment["webgl2"]:
                        summary.update(status="not_run", environment_error="Chromium cannot create a WebGL2 context")
                        return 2
                except Exception as error:
                    summary.update(status="not_run", environment_error=f"{type(error).__name__}: {error}",
                                   next_step="Run python -m playwright install --with-deps chromium; a wrapper without a binary is insufficient.")
                    if browser:
                        await browser.close()
                    return 2
                try:
                    for case in CASES:
                        print(f"RUN  {case['id']} at {arguments.width}px", flush=True)
                        try:
                            result = await asyncio.wait_for(run_case(browser, library, arguments.source_root,
                                projects, arguments.out, origin, case, arguments.width, arguments.timeout),
                                timeout=arguments.timeout + 25)
                        except asyncio.TimeoutError:
                            result = {**case, "status": "failed", "error": "Case exceeded its total time budget",
                                      "visual_match": "not_tested"}
                            write_json(arguments.out / case["name"] / "result.json", result)
                        summary["cases"].append(result)
                        write_json(arguments.out / "results.json", summary)
                        print(f"{result['status'].upper()} {case['id']}" +
                              (f": {result['error']}" if "error" in result else ""), flush=True)
                finally:
                    await browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
    summary["status"] = "passed" if len(summary["cases"]) == len(CASES) and all(
        case["status"] == "passed" for case in summary["cases"]) else "failed"
    return 0 if summary["status"] == "passed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--skill-root", default=os.environ.get("KORYAO_SKILL_ROOT"), type=Path)
    parser.add_argument("--source-root", default=os.environ.get("KORYAO_GLSL_SOURCE"), type=Path)
    parser.add_argument("--out", required=True, type=Path, help="A new/empty artifact directory")
    parser.add_argument("--browser", type=Path, help="Optional actual Chromium executable; defaults to Playwright's installed browser")
    parser.add_argument("--width", type=int, default=64, choices=(64, 96, 128, 160, 320), help="Real initial framebuffer width (default: 64)")
    parser.add_argument("--timeout", type=int, default=180, help="Per-case browser budget in seconds (default: 180)")
    arguments = parser.parse_args()
    if not arguments.skill_root or not arguments.source_root:
        parser.error("--skill-root and --source-root are required (or their KORYAO environment variables)")
    arguments.skill_root = arguments.skill_root.expanduser().resolve(strict=True)
    arguments.source_root = arguments.source_root.expanduser().resolve(strict=True)
    arguments.out = arguments.out.expanduser().resolve()
    if arguments.timeout < 10:
        parser.error("--timeout must be at least 10 seconds")
    if arguments.out.exists() and (not arguments.out.is_dir() or any(arguments.out.iterdir())):
        parser.error("--out must be new or empty; existing artifacts will not be overwritten")
    arguments.out.mkdir(parents=True, exist_ok=True)
    sys.dont_write_bytecode = True
    summary = {"schema_version": 1, "status": "running", "source_commit": PIN,
               "started_utc": datetime.now(timezone.utc).isoformat(),
               "skill_root": str(arguments.skill_root), "source_root": str(arguments.source_root),
               "test_framebuffer_width": arguments.width,
               "resolution_fixture": "DOM option selected before first draw; no WebGL or shader mocks",
               "visual_match": "not_tested", "scope": "Eight original sources; sampled real runtime behavior only",
               "planned_cases": [{"id": case["id"], "purpose": case["purpose"]} for case in CASES], "cases": []}
    write_json(arguments.out / "results.json", summary)
    started = time.monotonic()
    try:
        code = asyncio.run(run(arguments, summary))
    except Exception as error:
        summary.update(status="failed", setup_error=f"{type(error).__name__}: {error}", traceback=traceback.format_exc())
        code = 1
    summary["finished_utc"] = datetime.now(timezone.utc).isoformat()
    summary["elapsed_seconds"] = round(time.monotonic() - started, 3)
    summary["passed_cases"] = sum(case["status"] == "passed" for case in summary["cases"])
    summary["exit_code"] = code
    write_json(arguments.out / "results.json", summary)
    print(json.dumps({"status": summary["status"], "passed_cases": summary["passed_cases"],
                      "planned_cases": len(CASES), "results": str(arguments.out / "results.json")}), flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
