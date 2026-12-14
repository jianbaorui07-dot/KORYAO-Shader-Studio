"""Capture a real, fixed WebGL2 frame with optional local Playwright/Chromium.

The public entry point is ShaderLibrary.render(). No browser is downloaded,
no signed-in browser is reused, and the page cannot load external resources.
The browser worker has a process-tree deadline so a stuck GPU compile does not
leave a tool call waiting indefinitely. All images come from its drawing buffer.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import struct
import subprocess
import sys
import tempfile
import time as clock

from shader_core import ShaderError, _under, _write_atomic


MAX_HTML_BYTES = 16 * 1024 * 1024
MAX_PNG_BYTES = 72 * 1024 * 1024
RENDER_URL = "http://127.0.0.1/koryao-shader-render.html"
PAYLOAD_PATTERN = re.compile(r'(<script id="shader-payload" type="application/json">)(.*?)(</script>)', re.S)
CAPTURE_DATE = [2000, 0, 1, 0]


def _arguments(width, height, time, timeout):
    if (width is None) != (height is None):
        raise ShaderError("bad_render_dimensions", "Supply width and height together.")
    for value in (width, height):
        if value is not None and (type(value) is not int or not 1 <= value <= 4096):
            raise ShaderError("bad_render_dimensions", "Render dimensions must be integers from 1 to 4096.")
    if time is not None and (type(time) not in (int, float) or not 0 <= time <= 86400 or not math.isfinite(time)):
        raise ShaderError("bad_render_time", "Render time must be finite and between 0 and 86400 seconds.")
    if type(timeout) is not int or not 1 <= timeout <= 300:
        raise ShaderError("bad_render_timeout", "timeout must be an integer from 1 to 300 seconds.")


def _check_output(library, value, project):
    output = library._output_path(value)
    # Core rejects symlinks before resolving; retain the project boundary too.
    if _under(output, project) or _under(project, output):
        raise ShaderError("render_output_in_project", "Choose a separate render directory outside the exported project.", str(output))
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ShaderError("output_not_empty", "Choose a new or empty render directory; existing files are never overwritten.", str(output))
    output.mkdir(parents=True, exist_ok=True)
    lock = output / ".koryao-render.lock"
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as error:
        raise ShaderError("render_output_busy", "Another render is already using this output directory.", str(output)) from error
    os.close(descriptor)
    return output, lock


def _payload_html(path, before, settings):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_HTML_BYTES:
        raise ShaderError("invalid_render_html", "The generated viewer is missing, is a symlink, or exceeds 16 MiB.")
    html = path.read_text(encoding="utf-8")
    matches = list(PAYLOAD_PATTERN.finditer(html))
    if len(matches) != 1:
        raise ShaderError("invalid_render_html", "The generated viewer must contain one shader payload.")
    match = matches[0]
    try:
        payload = json.loads(match[2])
        fragment_hash = hashlib.sha256(payload["fragment"].encode("utf-8")).hexdigest()
    except (ValueError, KeyError, AttributeError, TypeError) as error:
        raise ShaderError("invalid_render_html", "Cannot read the generated shader payload.") from error
    if fragment_hash != before["source_sha256"] or payload.get("revision") != before["revision"]:
        raise ShaderError("project_changed", "The project changed while its render snapshot was being prepared. Retry from project_read.")
    # Overrides affect this render only. The source bytes and project settings
    # stay intact; the report records both the project and effective settings.
    payload["settings"] = settings
    payload["capture"] = True
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    return html[:match.start(2)] + encoded + html[match.end(2):]


def _stop_worker(process):
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    elif os.name == "nt":
        # Kill only this newly created worker and its descendants.
        try:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            process.kill()
    else:
        process.kill()


def _worker(html, temporary, timeout):
    request = {"html": html, "output_dir": str(temporary), "timeout": timeout}
    options = {"stdin": subprocess.PIPE, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE,
               "text": True, "encoding": "utf-8"}
    if os.name == "posix":
        options["start_new_session"] = True
    elif os.name == "nt":
        options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    process = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--worker"], **options)
    try:
        stdout, stderr = process.communicate(json.dumps(request, ensure_ascii=False), timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop_worker(process)
        _, stderr = process.communicate()
        return {"status": "failed", "reason": "render_timeout", "error": f"The browser worker exceeded {timeout} seconds.",
                "webgl": None, "worker_log": stderr[-8000:]}
    try:
        result = json.loads(stdout)
    except ValueError:
        return {"status": "failed", "reason": "render_worker_error", "error": "The browser worker did not return a JSON report.",
                "webgl": None, "worker_return_code": process.returncode, "worker_log": (stderr + stdout)[-8000:]}
    if not isinstance(result, dict) or result.get("status") not in {"rendered", "failed", "not_run"}:
        return {"status": "failed", "reason": "render_worker_error", "error": "The browser worker returned an invalid report.", "webgl": None}
    if process.returncode:
        result.update(status="failed", reason="render_worker_error", worker_return_code=process.returncode)
    if stderr.strip():
        result["worker_log"] = stderr[-8000:]
    return result


def _png_dimensions(data):
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise ShaderError("invalid_capture", "The browser did not return a valid PNG header.")
    return struct.unpack(">II", data[16:24])


def render_project(library, project_dir, output_dir, width=None, height=None, time=None, timeout=90):
    """Build and capture one actual frame, returning rendered/failed/not_run.

    width/height/time are per-render overrides. Persistent changes belong in
    project_update(settings=...). Outputs must be a separate new/empty folder.
    A rendered result describes this source hash; visual_review stays not_run.
    """
    _arguments(width, height, time, timeout)
    before = library.project_read(project_dir)
    project = Path(before["project_dir"])
    settings = dict(before["effective_settings"])
    settings["uniforms"] = dict(settings.get("uniforms", {}))
    if width is not None:
        settings.update(width=width, height=height)
    if time is not None:
        settings["time"] = time
    settings_hash = library._settings_sha256(before["effective_settings"])
    output, lock = _check_output(library, output_dir, project)
    report_file = output / "render-report.json"
    result = {"schema_version": 1, "tool": "koryao-shader-studio/render", "status": "not_run",
              "created_at": datetime.now(timezone.utc).isoformat(), "project_dir": str(project),
              "id": before["id"], "source_commit": library.commit, "source_sha256": before["source_sha256"],
              "revision": before["revision"], "project_settings_sha256": settings_hash,
              "project_settings": before["effective_settings"], "render_settings": settings,
              "width": settings["width"], "height": settings["height"], "time": settings["time"],
              "frame": 0, "capture_date": CAPTURE_DATE, "renderer": None, "webgl": None,
              "renderer_requested": "Chromium ANGLE SwiftShader", "report_file": str(report_file),
              "visual_review": "not_run"}
    started = clock.monotonic()
    try:
        try:
            built = library.build(project)
            after = library.project_read(project)
            if (after["source_sha256"] != before["source_sha256"] or after["revision"] != before["revision"] or
                    library._settings_sha256(after["effective_settings"]) != settings_hash):
                raise ShaderError("project_changed", "The project changed while rendering was being prepared. Retry from project_read.")
            html = _payload_html(Path(built["html"]), before, settings)
            with tempfile.TemporaryDirectory(prefix=".koryao-capture-", dir=output) as temporary:
                capture = _worker(html, Path(temporary), timeout)
                result.update(capture)
                webgl = result.get("webgl") or {}
                result["renderer"] = webgl.get("renderer")
                if result["status"] == "rendered":
                    valid = (webgl.get("status") == "ready" and webgl.get("compiled") is True and
                             webgl.get("linked") is True and webgl.get("drawn") is True and webgl.get("gl_error") == 0 and
                             webgl.get("read_pixels_gl_error") == 0 and webgl.get("compiled_fragment_sha256") == before["source_sha256"] and
                             webgl.get("source_sha256") == before["source_sha256"] and webgl.get("revision") == before["revision"] and
                             webgl.get("width") == settings["width"] and webgl.get("height") == settings["height"] and
                             webgl.get("time") == settings["time"] and webgl.get("frame") == 0)
                    if not valid:
                        raise ShaderError("capture_evidence_mismatch", "The actual WebGL evidence does not match the requested project frame.")
                    captured_png = Path(temporary) / "preview.png"
                    if captured_png.is_symlink() or not captured_png.is_file() or captured_png.stat().st_size > MAX_PNG_BYTES:
                        raise ShaderError("invalid_capture", "The browser capture is missing or exceeds the PNG size limit.")
                    data = captured_png.read_bytes()
                    if _png_dimensions(data) != (settings["width"], settings["height"]):
                        raise ShaderError("capture_evidence_mismatch", "The PNG dimensions differ from the requested frame.")
                    png_file = output / "preview.png"
                    _write_atomic(png_file, data)
                    result.update(png_file=str(png_file), png_sha256=hashlib.sha256(data).hexdigest(),
                                  png_bytes=len(data), pixel_sha256=webgl["pixel_sha256"],
                                  pixel_format="RGBA8", pixel_origin="top-left")
        except ShaderError as error:
            result.update(status="not_run" if error.code == "unsupported_default_preview" else "failed", reason=error.code,
                          error=error.message, details=error.details)
        except (OSError, ValueError, UnicodeError) as error:
            result.update(status="failed", reason="render_io_error", error=str(error))
        result["elapsed_seconds"] = round(clock.monotonic() - started, 3)
        _write_atomic(report_file, (json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8"))
        try:
            result["project_recording"] = library.record_render(project, before["source_sha256"], before["revision"],
                                                              settings_hash, str(report_file), result)
        except ShaderError as error:
            result["project_recording"] = {"recorded": False, "reason": error.code, "error": error.message}
        except OSError as error:
            result["project_recording"] = {"recorded": False, "reason": "project_recording_io_error", "error": str(error)}
        _write_atomic(report_file, (json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8"))
        return result
    finally:
        lock.unlink(missing_ok=True)


def _capture_browser(request):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return {"status": "not_run", "reason": "playwright_missing", "webgl": None,
                "error": "The Python Playwright package is not installed on this render host.",
                "next_step": "Install Playwright and its matching Chromium on the host, then rerun render. The tool never installs dependencies automatically."}
    console, page_errors, blocked = [], [], []
    result = {"status": "not_run", "webgl": None, "console": console, "page_errors": page_errors, "blocked_requests": blocked}
    browser = None
    try:
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(headless=True, timeout=request["timeout"] * 1000,
                    args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"])
            except Exception as error:
                result.update(reason="chromium_unavailable", error=str(error)[-8000:],
                              next_step="Install the Chromium build matching the host's Playwright package (python -m playwright install chromium), including required system libraries, then retry. No browser was downloaded by this tool.")
                return result
            result["browser_version"] = browser.version
            context = browser.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1,
                locale="en-US", timezone_id="UTC", reduced_motion="reduce", accept_downloads=False, service_workers="block")

            def route_request(route):
                if route.request.url == RENDER_URL and route.request.method == "GET" and route.request.resource_type == "document":
                    route.fulfill(status=200, content_type="text/html; charset=utf-8", body=request["html"],
                        headers={"Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"})
                else:
                    if len(blocked) < 32:
                        blocked.append(route.request.url[:512])
                    route.abort()

            context.route("**/*", route_request)
            page = context.new_page()
            page.on("console", lambda message: console.append({"type": message.type, "text": message.text[:2000]}) if len(console) < 64 else None)
            page.on("pageerror", lambda error: page_errors.append(str(error)[:4000]) if len(page_errors) < 16 else None)
            try:
                page.goto(RENDER_URL, wait_until="load", timeout=request["timeout"] * 1000)
                page.wait_for_function("window.__KORYAO_SHADER_REPORT__ && ['ready','error'].includes(window.__KORYAO_SHADER_REPORT__.status)", timeout=request["timeout"] * 1000)
                result["webgl"] = page.evaluate("window.__KORYAO_SHADER_REPORT__")
                if result["webgl"]["status"] != "ready":
                    message = result["webgl"].get("error", "The WebGL viewer did not draw successfully.")
                    unavailable = message.startswith("WebGL2 is unavailable")
                    result.update(status="not_run" if unavailable else "failed", reason="webgl2_unavailable" if unavailable else "viewer_error", error=message)
                else:
                    captured = page.evaluate("async () => await window.__KORYAO_SHADER_CAPTURE_FRAME__()")
                    result["webgl"] = captured["report"]
                    png_url = captured["png"]
                    if not png_url.startswith("data:image/png;base64,"):
                        raise ValueError("The capture bridge returned a non-PNG image.")
                    data = base64.b64decode(png_url.split(",", 1)[1], validate=True)
                    if len(data) > MAX_PNG_BYTES:
                        raise ValueError("The PNG capture exceeds the size limit.")
                    _png_dimensions(data)
                    if page_errors:
                        result.update(status="failed", reason="page_error", error="The page raised JavaScript errors during rendering.")
                    else:
                        _write_atomic(Path(request["output_dir"]) / "preview.png", data)
                        result["status"] = "rendered"
            except Exception as error:
                try:
                    result["webgl"] = page.evaluate("window.__KORYAO_SHADER_REPORT__ || null")
                except Exception:
                    pass
                result.update(status="failed", reason="browser_capture_failed", error=str(error)[-12000:])
            finally:
                context.close()
                browser.close()
                browser = None
    except Exception as error:
        result.update(status="failed" if result.get("browser_version") else "not_run",
                      reason="browser_runtime_error", error=str(error)[-8000:])
    return result


def _main():
    if sys.argv[1:] != ["--worker"]:
        raise SystemExit("Use shader_tool.py render; this module's worker is internal.")
    try:
        raw = sys.stdin.read(MAX_HTML_BYTES * 2 + 1)
        if len(raw) > MAX_HTML_BYTES * 2:
            raise ValueError("The internal render request exceeds its size limit.")
        request = json.loads(raw)
        if not isinstance(request, dict) or not isinstance(request.get("html"), str):
            raise ValueError("The internal render request is invalid.")
        result = _capture_browser(request)
    except Exception as error:
        result = {"status": "failed", "reason": "render_worker_error", "webgl": None, "error": str(error)[-8000:]}
    sys.stdout.write(json.dumps(result, ensure_ascii=False, allow_nan=False) + "\n")


if __name__ == "__main__":
    _main()
