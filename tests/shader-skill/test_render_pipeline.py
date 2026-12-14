#!/usr/bin/env python3
"""Real tool-only project editing and PNG rendering gate for Shader Studio.

  python test_render_pipeline.py --skill-root PATH --source-root PATH --out PATH --require-browser

The output directory must be new/empty and outside the source and Skill trees.
The test runs the public function-call bridge in real subprocesses. Rendering
uses the Skill's Playwright Chromium implementation; it never fabricates a
browser report or replaces WebGL methods. PNGs are decoded independently using
the Python standard library, so a screenshot hash alone is not sufficient.

Three logical cases: edited gear with persistent settings; a repeatable frame
and a changed animation time; a deliberate GLSL compilation failure. Four valid
PNGs and one failed-render report are expected. This establishes sampled local
tool behavior, not compatibility with a particular remote model or GPU.

Exit codes: 0 passed; 1 failed (including a missing required browser); 2 not_run
because a browser/runtime is missing and --require-browser was not requested.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import traceback
import zlib


PIN = "fbd8580b87b6b29578f3a4a0f9249128a7de64c9"
GEAR = "mechanical/02"
ANIMATION = "showcases/common/fn-005-rot2"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


class RuntimeNotRun(Exception):
    def __init__(self, result):
        self.result = result
        super().__init__(result.get("reason", "browser runtime unavailable"))


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def close(actual, expected):
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(close(a, b) for a, b in zip(actual, expected))
    return type(actual) in (int, float) and math.isclose(actual, expected, rel_tol=1e-5, abs_tol=1e-5)


def decode_png(path):
    """Decode real 8-bit RGB/RGBA PNG pixels, checking CRCs and row filters."""
    raw = path.read_bytes()
    require(raw.startswith(PNG_SIGNATURE), "Renderer output is not a PNG")
    position, ihdr, compressed, finished = 8, None, bytearray(), False
    while position + 12 <= len(raw):
        length = struct.unpack_from(">I", raw, position)[0]
        kind = raw[position + 4:position + 8]
        end = position + 12 + length
        require(end <= len(raw), "Truncated PNG chunk")
        data = raw[position + 8:position + 8 + length]
        crc = struct.unpack_from(">I", raw, position + 8 + length)[0]
        require(zlib.crc32(kind + data) & 0xFFFFFFFF == crc, "PNG chunk CRC mismatch")
        if kind == b"IHDR":
            require(ihdr is None and len(data) == 13, "Invalid PNG IHDR")
            ihdr = struct.unpack(">IIBBBBB", data)
        elif kind == b"IDAT":
            compressed.extend(data)
        elif kind == b"IEND":
            finished = True
            require(end == len(raw), "Unexpected data after PNG IEND")
            break
        position = end
    require(finished and ihdr is not None, "Incomplete PNG structure")
    width, height, depth, color, compression, filtering, interlace = ihdr
    require(1 <= width <= 4096 and 1 <= height <= 4096, "PNG size outside renderer contract")
    require(depth == 8 and color in (2, 6) and (compression, filtering, interlace) == (0, 0, 0),
            "Expected a non-interlaced 8-bit RGB/RGBA canvas PNG")
    channels = 4 if color == 6 else 3
    stride = width * channels
    expected = (stride + 1) * height
    decompressor = zlib.decompressobj()
    inflated = decompressor.decompress(compressed, expected + 1)
    require(len(inflated) == expected and decompressor.eof and not decompressor.unused_data,
            "PNG has an invalid decompressed byte count")
    previous, rgba, offset = bytearray(stride), bytearray(), 0
    for _ in range(height):
        filter_type = inflated[offset]
        offset += 1
        row = bytearray(inflated[offset:offset + stride])
        offset += stride
        require(0 <= filter_type <= 4, "Unknown PNG row filter")
        for index in range(stride):
            left = row[index - channels] if index >= channels else 0
            above = previous[index]
            upper_left = previous[index - channels] if index >= channels else 0
            if filter_type == 1:
                prediction = left
            elif filter_type == 2:
                prediction = above
            elif filter_type == 3:
                prediction = (left + above) // 2
            elif filter_type == 4:
                p = left + above - upper_left
                distances = (abs(p - left), abs(p - above), abs(p - upper_left))
                prediction = (left, above, upper_left)[distances.index(min(distances))]
            else:
                prediction = 0
            row[index] = (row[index] + prediction) & 255
        if channels == 4:
            rgba.extend(row)
        else:
            for index in range(0, stride, 3):
                rgba.extend(row[index:index + 3])
                rgba.append(255)
        previous = row
    return width, height, bytes(rgba), hashlib.sha256(raw).hexdigest()


def pixel_stats(rgba):
    colors = len({rgba[index:index + 3] for index in range(0, len(rgba), 4)})
    minima = [min(rgba[channel::4]) for channel in range(3)]
    maxima = [max(rgba[channel::4]) for channel in range(3)]
    return {"pixel_count": len(rgba) // 4, "unique_rgb": colors,
            "rgb_min": minima, "rgb_max": maxima,
            "rgba_sha256": hashlib.sha256(rgba).hexdigest(),
            "nonuniform": colors >= 8 and max(b - a for a, b in zip(minima, maxima)) >= 4}


class Bridge:
    def __init__(self, skill, source, workspace):
        self.workspace = workspace
        self.calls = []
        self.command = [sys.executable, str(skill / "scripts/mcp_server.py"),
                        "--source-root", str(source), "--cache-dir", str(workspace / "cache"),
                        "--offline", "--workspace", str(workspace), "--call-json"]
        self.environment = os.environ.copy()
        for variable in ("KORYAO_GLSL_SOURCE", "KORYAO_GLSL_CACHE"):
            self.environment.pop(variable, None)
        self.environment.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")

    def call(self, name, arguments):
        completed = subprocess.run(self.command, input=json.dumps({"name": name, "arguments": arguments}, allow_nan=False),
                                   text=True, capture_output=True, timeout=330, env=self.environment,
                                   cwd=self.workspace)
        response = json.loads(completed.stdout)
        require(type(response.get("isError")) is bool, "Function bridge omitted isError")
        require(completed.returncode == (1 if response["isError"] else 0), "Function bridge exit code disagrees with isError")
        content = response.get("content")
        require(isinstance(content, list) and len(content) == 1 and content[0].get("type") == "text",
                "Function bridge emitted unexpected content")
        result = json.loads(content[0]["text"])
        logged_arguments = dict(arguments)
        if "fragment_source" in logged_arguments:
            source = logged_arguments.pop("fragment_source").encode("utf-8")
            logged_arguments["fragment_source_evidence"] = {"bytes": len(source), "sha256": hashlib.sha256(source).hexdigest()}
        self.calls.append({"name": name, "arguments": logged_arguments, "returncode": completed.returncode,
                           "isError": response["isError"], "stderr": completed.stderr,
                           "result_status": result.get("status"), "error": result.get("error"),
                           "source_sha256": result.get("source_sha256"), "report_file": result.get("report_file")})
        return response["isError"], result

    def ok(self, name, arguments):
        error, result = self.call(name, arguments)
        require(not error, f"{name} failed: {result}")
        return result

    def render(self, arguments):
        error, result = self.call("shader_render", arguments)
        if result.get("status") == "not_run":
            require(error, "An unavailable render must be a failed function call")
            require(result.get("reason") in {"playwright_missing", "chromium_unavailable", "webgl2_unavailable"},
                    f"A supported project was skipped for an unexpected reason: {result}")
            report = Path(result["report_file"])
            require(report.is_file() and json.loads(report.read_text())["status"] == "not_run",
                    "Unavailable rendering did not save an honest report")
            require(not result.get("png_file") and not (report.parent / "preview.png").exists(),
                    "Unavailable rendering produced a misleading PNG")
            raise RuntimeNotRun(result)
        require(not error and result.get("status") == "rendered", f"Real rendering failed: {result}")
        return result


def check_render(result, output, source_sha256, revision, width=64, height=64, time=1.2):
    report_file = Path(result["report_file"])
    png_file = Path(result["png_file"])
    require(report_file.resolve().is_relative_to(output.resolve()), "Report escaped the requested output directory")
    require(png_file.resolve().is_relative_to(output.resolve()), "PNG escaped the requested output directory")
    require(report_file.name == "render-report.json" and png_file.name == "preview.png", "Unexpected output names")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    for data in (result, report):
        require(data["status"] == "rendered", "Saved report differs from rendered result")
        require(data["source_sha256"] == source_sha256 and data["revision"] == revision,
                "Evidence refers to another source revision")
        require((data["width"], data["height"]) == (width, height), "Report dimensions differ from request")
        require(close(data["time"], time), "Report time differs from requested fixed time")
        require(isinstance(data.get("renderer"), str) and bool(data["renderer"]), "Renderer identity was not captured")
        webgl = data["webgl"]
        require(webgl.get("compiled") is True and webgl.get("linked") is True and webgl.get("drawn") is True,
                "A real compile/link/draw success is missing")
        require(webgl.get("status") == "ready" and type(webgl.get("gl_error")) is int and webgl["gl_error"] == 0,
                "A WebGL error was reported")
    actual_width, actual_height, rgba, png_sha256 = decode_png(png_file)
    require((actual_width, actual_height) == (width, height), "Actual PNG size differs from requested render target")
    statistics = pixel_stats(rgba)
    require(statistics["nonuniform"], f"Actual PNG is empty or implausibly uniform: {statistics}")
    for data in (result, report):
        require(data["png_sha256"] == png_sha256, "Saved PNG bytes do not match recorded checksum")
        require(data["pixel_sha256"] == statistics["rgba_sha256"], "PNG pixels do not match captured WebGL readPixels")
    return report, rgba, statistics


def run(bridge, output, summary):
    bridge.ok("shader_export", {"shader_id": GEAR, "output_dir": "gear"})
    original = bridge.ok("shader_project_read", {"project_dir": "gear"})
    source = original["fragment_source"]
    require(source.count("precision highp float;") == 1, "Gear source precision anchor changed")
    require(source.count("fragColor=vec4((a+b)*.5,1.);") == 1, "Gear source color anchor changed")
    adapted = source.replace("precision highp float;", "precision highp float;\nuniform float uKoryaoGain;", 1)
    adapted = adapted.replace("fragColor=vec4((a+b)*.5,1.);", "fragColor=vec4((a+b)*.5*uKoryaoGain,1.);", 1)
    adapted += "\n// Pipeline adaptation: adjustable final color gain; original source remains pinned.\n"
    updated = bridge.ok("shader_project_update", {"project_dir": "gear", "expected_sha256": original["source_sha256"],
                          "fragment_source": adapted,
                          "settings": {"width": 64, "height": 64, "time": 1.2, "uniforms": {"uKoryaoGain": 0.72}}})
    require(updated["source_sha256"] == hashlib.sha256(adapted.encode()).hexdigest(), "Edited GLSL hash is wrong")
    # No render overrides: this frame must use the project's persisted settings.
    gear = bridge.render({"project_dir": "gear", "output_dir": "frames/gear", "timeout": 90})
    gear_report, _, gear_pixels = check_render(gear, output / "workspace/frames/gear", updated["source_sha256"], updated["revision"])
    uniforms = gear_report["webgl"]["uniform_values"]
    require(close(uniforms.get("uKoryaoGain"), 0.72), "Persisted custom uniform did not reach the actual GL program")
    require(close(uniforms.get("uResolution"), [64, 64]), "Real resolution uniform differs from actual PNG dimensions")
    require(close(uniforms.get("uTime"), 1.2), "Real time uniform differs from the requested frame time")
    checked = bridge.ok("shader_project_read", {"project_dir": "gear"})
    require(checked["validation"]["shader_compile"] == "passed" and checked["validation"]["browser_render"] == "passed",
            "Successful renderer evidence was not saved in project metadata")
    require(checked["validation"]["visual_review"] == "not_run", "Automated rendering invented a visual review")
    require(checked["metadata"]["last_render"]["source_sha256"] == updated["source_sha256"], "Saved evidence points to another source")
    summary["cases"].append({"name": "edited-gear", "status": "passed", "source_sha256": updated["source_sha256"],
                              "revision": updated["revision"], "pixels": gear_pixels,
                              "uniforms_checked": {"uKoryaoGain": 0.72, "uResolution": [64, 64], "uTime": 1.2},
                              "report": "workspace/frames/gear/render-report.json"})

    bridge.ok("shader_export", {"shader_id": ANIMATION, "output_dir": "animated"})
    animation = bridge.ok("shader_project_read", {"project_dir": "animated"})
    configured = bridge.ok("shader_project_update", {"project_dir": "animated", "expected_sha256": animation["source_sha256"],
                            "settings": {"width": 64, "height": 64, "time": 0.46}})
    frames = []
    frame_stats = []
    for label, frame_time in (("first", 0.46), ("repeat", 0.46), ("later", 1.96)):
        arguments = {"project_dir": "animated", "output_dir": "frames/animation-" + label,
                     "width": 64, "height": 64, "time": frame_time, "timeout": 90}
        rendered = bridge.render(arguments)
        report, rgba, statistics = check_render(rendered, output / ("workspace/frames/animation-" + label),
                                                animation["source_sha256"], configured["revision"], time=frame_time)
        require(close(report["webgl"]["uniform_values"].get("iTime"), frame_time), "Actual animation time uniform is wrong")
        frames.append(rgba)
        frame_stats.append({"label": label, "time": frame_time, "pixels": statistics,
                            "report": "workspace/frames/animation-" + label + "/render-report.json"})
    require(frames[0] == frames[1], "Repeated fixed-time renders are not pixel-identical in the same runtime")
    changed = sum(max(abs(frames[0][index + channel] - frames[2][index + channel]) for channel in range(3)) >= 2
                  for index in range(0, len(frames[0]), 4))
    mean_difference = sum(abs(frames[0][index + channel] - frames[2][index + channel])
                          for index in range(0, len(frames[0]), 4) for channel in range(3)) / (64 * 64 * 3)
    require(changed / (64 * 64) >= 0.001 and mean_difference >= 0.01, "Different animation times did not change actual PNG pixels")
    after_render = bridge.ok("shader_project_read", {"project_dir": "animated"})
    require(close(after_render["settings"]["time"], 0.46), "A one-shot render override changed persisted project settings")
    summary["cases"].append({"name": "fixed-and-changing-time", "status": "passed", "frames": frame_stats,
                              "repeat_pixels_identical": True, "changed_pixels": changed,
                              "rgb_mean_absolute_difference": mean_difference})

    invalid = adapted + "\ninvalid_glsl_token_for_negative_pipeline_test\n"
    broken = bridge.ok("shader_project_update", {"project_dir": "gear", "expected_sha256": updated["source_sha256"],
                       "fragment_source": invalid})
    require(broken["validation"]["browser_render"] == "not_run", "Source edit retained an obsolete render pass")
    failed, result = bridge.call("shader_render", {"project_dir": "gear", "output_dir": "frames/invalid-glsl", "timeout": 90})
    require(failed and result.get("status") == "failed", "Intentionally invalid GLSL was not reported as a failed tool call")
    report_file = Path(result["report_file"])
    require(report_file.is_file(), "Compilation failure has no saved report")
    saved = json.loads(report_file.read_text(encoding="utf-8"))
    require(saved["status"] == "failed" and saved["source_sha256"] == broken["source_sha256"], "Failure evidence has the wrong source hash")
    require(saved["webgl"].get("compiled") is False and saved["webgl"].get("drawn") is False,
            "Invalid GLSL falsely claims compiled or drawn output")
    require(not result.get("png_file") and not (output / "workspace/frames/invalid-glsl/preview.png").exists(),
            "Failed GLSL created a misleading PNG")
    final_project = bridge.ok("shader_project_read", {"project_dir": "gear"})
    require(final_project["validation"]["shader_compile"] == "failed", "Failed compiler state did not reach project metadata")
    require(final_project["validation"]["browser_render"] != "passed", "Old successful frame survived a source failure")
    summary["cases"].append({"name": "invalid-glsl", "status": "passed", "expected_render_status": "failed",
                              "source_sha256": broken["source_sha256"], "png_created": False,
                              "report": "workspace/frames/invalid-glsl/render-report.json"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-root", required=True)
    parser.add_argument("--source-root", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--require-browser", action="store_true")
    arguments = parser.parse_args()
    skill = Path(arguments.skill_root).expanduser().resolve(strict=True)
    source = Path(arguments.source_root).expanduser().resolve(strict=True)
    output = Path(arguments.out).expanduser().resolve()
    for protected in (skill, source):
        if output.is_relative_to(protected) or protected.is_relative_to(output):
            parser.error("--out must be separate from the Skill and pinned source directories")
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        parser.error("--out must be new or empty")
    output.mkdir(parents=True, exist_ok=True)
    workspace = output / "workspace"
    workspace.mkdir()
    bridge = Bridge(skill, source, workspace)
    catalog = json.loads((skill / "assets/catalog.json").read_text(encoding="utf-8"))
    source_paths = {entry["id"]: source / entry["source_path"] for entry in catalog["entries"] if entry["id"] in {GEAR, ANIMATION}}
    original_hashes = {shader_id: hashlib.sha256(path.read_bytes()).hexdigest() for shader_id, path in source_paths.items()}
    summary = {"source_commit": PIN, "started_utc": datetime.now(timezone.utc).isoformat(),
               "status": "running", "cases": [], "visual_review": "not_run",
               "scope": "Actual local function tools and Chromium/WebGL2; no remote model-client compatibility claim."}
    code = 1
    try:
        run(bridge, output, summary)
        current_hashes = {shader_id: hashlib.sha256(path.read_bytes()).hexdigest() for shader_id, path in source_paths.items()}
        require(current_hashes == original_hashes, "The original pinned GLSL source was changed")
        summary.update(status="passed", successful_png_count=4, expected_failed_render_count=1,
                       source_files_unchanged=True)
        code = 0
    except RuntimeNotRun as error:
        summary.update(status="not_run", reason=str(error), report_file=error.result["report_file"],
                       runtime_error=error.result.get("error"), required_browser=arguments.require_browser)
        code = 1 if arguments.require_browser else 2
    except Exception as error:
        summary.update(status="failed", error={"type": type(error).__name__, "message": str(error)},
                       traceback=traceback.format_exc())
        code = 1
    finally:
        summary["finished_utc"] = datetime.now(timezone.utc).isoformat()
        write_json(output / "pipeline-results.json", summary)
        write_json(output / "tool-calls.json", bridge.calls)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
