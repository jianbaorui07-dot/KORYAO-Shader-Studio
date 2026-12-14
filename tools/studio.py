#!/usr/bin/env python3
"""Create attributed Shader Studio projects from reusable, editable templates."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

if __package__:
    from .toolchain import ToolchainError, install_toolchain, make_library
else:
    from toolchain import ToolchainError, install_toolchain, make_library


ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = ROOT / "templates" / "projects.json"
GENERATOR = "koryao-studio-template/1"
MAX_DELIVERY_BYTES = 1024 * 1024
MAX_FRAGMENT_BYTES = 2 * 1024 * 1024
MAX_SETTINGS_BYTES = 16 * 1024
PREVIEW_POLICIES = {"single_pass", "single_pass_procedural", "camera_only"}
BASE_FILES = [
    "README.md", "brief.md", "delivery.json", "index.html", "main.frag",
    "project.json", "upstream/LICENSE.txt", "upstream/THIRD_PARTY_NOTICES.md",
    "upstream/credit.md",
]


class StudioError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code

    def as_dict(self):
        return {"code": self.code, "message": str(self)}


def _shader_id(value):
    if not isinstance(value, str) or len(value) > 180 or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_-]*(/[A-Za-z0-9][A-Za-z0-9_-]*)+", value
    ):
        raise StudioError("invalid_shader_id", "Use an exact shader ID from search, such as mechanical/02.")
    return value


def _name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[\w][\w .-]{0,79}", value) or value[-1] in " .":
        raise StudioError("invalid_project_name", "Use 1–80 letters, digits, Chinese characters, underscores, spaces, dots or hyphens; no paths or line breaks.")
    return value


def load_templates(path=None):
    """Read the small local manifest; this does not install or import a backend."""
    try:
        data = json.loads(Path(path or MANIFEST_PATH).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or set(data) != {"schema_version", "templates"} or type(data["schema_version"]) is not int or data["schema_version"] != 1:
            raise ValueError("expected schema_version 1 and templates")
        entries = data["templates"]
        if not isinstance(entries, list) or not 1 <= len(entries) <= 50:
            raise ValueError("expected 1–50 templates")
        seen = set()
        required = {"id", "title", "description", "default_shader", "design_intent", "acceptance"}
        for entry in entries:
            if not isinstance(entry, dict) or set(entry) != required:
                raise ValueError("invalid template fields")
            identifier = entry["id"]
            if not isinstance(identifier, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,47}", identifier) or identifier in seen:
                raise ValueError("invalid or repeated template id")
            seen.add(identifier)
            _shader_id(entry["default_shader"])
            for field in ("title", "description"):
                if not isinstance(entry[field], str) or not entry[field].strip() or len(entry[field]) > 500:
                    raise ValueError("invalid template text")
            intent = entry["design_intent"]
            if not isinstance(intent, dict) or set(intent) != {"use", "composition", "palette", "motion"}:
                raise ValueError("invalid design_intent fields")
            if any(not isinstance(value, str) or not value.strip() or len(value) > 1000 for value in intent.values()):
                raise ValueError("invalid design intent text")
            checks = entry["acceptance"]
            if not isinstance(checks, list) or not 1 <= len(checks) <= 20 or any(not isinstance(value, str) or not value.strip() or len(value) > 1000 for value in checks):
                raise ValueError("invalid acceptance checklist")
    except (OSError, ValueError, KeyError, TypeError, StudioError) as error:
        raise StudioError("invalid_template_manifest", "The local template manifest is invalid: " + str(error)) from error
    return entries


def project_plan(template_id, shader_id=None, name=None):
    template = next((item for item in load_templates() if item["id"] == template_id), None)
    if template is None:
        raise StudioError("unknown_template", "Choose a template ID returned by the templates command.")
    return {
        "status": "planned",
        "name": _name(name if name is not None else template_id),
        "template": template,
        "shader_id": _shader_id(shader_id if shader_id is not None else template["default_shader"]),
        "files": BASE_FILES.copy(),
        "additional_files": "The backend may also export library.glsl or pass dependencies.",
        "design_intent_applied": False,
        "shader_inspected": False,
        "files_written": False,
        "note": "Planning is local only. Initialization verifies the shader and creates an unchanged-source HTML preview; design intentions and video encoding require later work.",
    }


def _under(path, parent):
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _external_path(value):
    # Inspect the lexical path before resolving it, so symlink aliases cannot
    # silently redirect a new project or a build into someone else's files.
    path = Path(value).expanduser().absolute()
    for part in (path, *path.parents):
        if part.is_symlink():
            raise StudioError("output_symlink", "Project paths and their parent directories cannot be symbolic links.")
    path = path.resolve()
    if _under(path, ROOT):
        raise StudioError("output_in_repository", "Keep exported projects outside the source repository, for example --out ../gear-project.")
    return path


def _empty_destination(path):
    if path.exists():
        if not path.is_dir() or any(path.iterdir()):
            raise StudioError("output_not_empty", "Choose a new or empty project directory; existing work will not be replaced.")
        status = path.stat()
        return status.st_dev, status.st_ino
    return None


def _write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def _read_regular_file(path, maximum, code, symlink_code, size_code=None):
    """Read bounded local input without following file or directory symlinks."""
    path = Path(path).expanduser().absolute()
    for part in (path, *path.parents):
        if part.is_symlink():
            raise StudioError(symlink_code, str(path) + " must be a regular local file without symbolic links.")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        with os.fdopen(os.open(path, flags), "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise StudioError(code, str(path) + " must be a regular local file.")
            if info.st_size > maximum:
                raise StudioError(size_code or code, str(path) + " exceeds the supported byte limit.")
            data = handle.read(maximum + 1)
    except OSError as error:
        raise StudioError(code, "Cannot read " + str(path) + ": " + str(error)) from error
    if len(data) > maximum:
        raise StudioError(size_code or code, str(path) + " exceeds the supported byte limit.")
    return data


def _json_pairs(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError("Repeated JSON key: " + name)
        result[name] = value
    return result


def _json_constant(value):
    raise ValueError("Invalid JSON constant: " + value)


def _load_json(text):
    # Parsing is strict; project settings and shader semantics belong to core.
    return json.loads(text, object_pairs_hook=_json_pairs, parse_constant=_json_constant)


def _read_input(path, maximum):
    return _read_regular_file(path, maximum, "invalid_input", "input_symlink", "input_too_large").decode("utf-8")


def _brief(plan, project):
    lines = [
        "# " + plan["name"] + " — 设计简报 / Design brief", "",
        "模板：`" + plan["template"]["id"] + "`  ",
        "起始作品：`" + plan["shader_id"] + "`  ",
        "来源：" + str(project.get("source_url", "See project.json")), "",
        "> 以下是设计意图和验收要求。初始化保留原始 Shader，不自动应用画幅、配色或镜头修改。", "",
        "## 设计意图", "",
    ]
    labels = {"use": "用途", "composition": "构图与画幅", "palette": "配色", "motion": "运动"}
    lines.extend("- **" + labels[key] + "**：" + value for key, value in plan["template"]["design_intent"].items())
    lines.extend(["", "## 验收", ""])
    lines.extend("- [ ] " + text for text in plan["template"]["acceptance"])
    lines.extend([
        "", "## 修改记录", "",
        "记录具体源码、参数与宿主修改，以及实际执行的检查。初始化没有进行视觉修改。", "",
        "## 交付记录", "",
        "`delivery.json` 记录当前文件和验证状态。HTML 生成不代表已经完成 GPU 绘制、视觉审查或视频编码。", "",
    ])
    return "\n".join(lines)


def _readme(plan, project):
    return "\n".join([
        "# " + plan["name"], "",
        "Created with KORYAO Shader Studio template `" + plan["template"]["id"] + "`.", "",
        "1. Open `index.html` in a WebGL2 browser and inspect the actual image and `window.__KORYAO_SHADER_REPORT__`.",
        "2. Edit `main.frag` only in this exported project. Keep `upstream/` attribution files.",
        "3. From the Shader Studio repository, rebuild with `python tools/studio.py build /path/to/this/project` (quote paths containing spaces).",
        "4. Record design decisions in `brief.md` and attach real validation evidence before delivery.", "",
        "The initial GLSL source is unchanged. The brief describes intended work; it does not apply colours, aspect ratios, responsive integration or video encoding.", "",
        "## Source and limitations", "",
        "- Shader: `" + plan["shader_id"] + "`",
        "- Source commit: `" + str(project.get("source_commit", "See project.json")) + "`",
        "- Source: " + str(project.get("source_url", "See project.json")),
        "- Runtime policy: `" + str(project.get("render_policy", "unknown")) + "`",
        "- See `project.json` for runtime notes and `upstream/` for source credits, license and third-party notices.", "",
        "An HTML preview is not an MP4. Rendering frames, encoding video and checking the resulting file are separate steps.", "",
    ])


def _files(path):
    return sorted(item.relative_to(path).as_posix() for item in path.rglob("*") if item.is_file())


def init_project(library, template_id, output_dir, shader_id=None, name=None):
    plan = project_plan(template_id, shader_id, name)
    target = _external_path(output_dir)
    original = _empty_destination(target)
    # The locked backend also protects its Skill, source checkout and cache.
    library._output_path(str(target))
    entry = library.inspect(plan["shader_id"])
    if entry.get("render_policy") not in PREVIEW_POLICIES:
        raise StudioError("unsupported_template_preview", "This shader needs a separate host or missing inputs. Use the original Skill export command and implement those requirements; this template cannot create a complete preview.")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".koryao-project-", dir=target.parent))
    removed_empty_target = False
    try:
        library.export(plan["shader_id"], str(staging))
        library.build(str(staging))
        project = json.loads((staging / "project.json").read_text(encoding="utf-8"))
        (staging / "brief.md").write_text(_brief(plan, project), encoding="utf-8")
        (staging / "README.md").write_text(_readme(plan, project), encoding="utf-8")
        delivery = {
            "schema_version": 1, "generator": GENERATOR,
            "name": plan["name"], "template": template_id, "shader_id": plan["shader_id"],
            "source_commit": project["source_commit"], "source_url": project["source_url"],
            "render_policy": project["render_policy"],
            "design_intent_applied": False,
            "files": sorted(_files(staging) + ["delivery.json"]),
            "validation": project["validation"],
            "video_encoding": "not_run",
            "note": "HTML created; actual browser rendering and visual review still require evidence. Design intent is not automatically applied.",
        }
        _write_json(staging / "delivery.json", delivery)
        # Recheck after source downloads/builds; concurrent work must not be
        # replaced. rmdir only succeeds for the same still-empty destination.
        _external_path(target)
        current = _empty_destination(target)
        if current != original:
            raise StudioError("output_changed", "The destination changed while preparing this project; no project was published.")
        if original is not None:
            target.rmdir()
            removed_empty_target = True
        staging.rename(target)
        return {
            "status": "created", "name": plan["name"], "template": template_id,
            "shader_id": plan["shader_id"], "project_dir": str(target),
            "html": str(target / "index.html"), "files": delivery["files"],
            "validation": delivery["validation"], "video_encoding": "not_run",
            "next_step": "Open index.html in a real WebGL2 browser, inspect the image and report, then follow brief.md.",
        }
    finally:
        if staging.exists():
            shutil.rmtree(staging)
        if removed_empty_target and not target.exists():
            target.mkdir()


def _read_delivery(target):
    delivery_path = target / "delivery.json"
    if not delivery_path.exists() and not delivery_path.is_symlink():
        return None
    data = _read_regular_file(delivery_path, MAX_DELIVERY_BYTES, "invalid_delivery", "delivery_symlink")
    try:
        candidate = _load_json(data.decode("utf-8"))
    except ValueError as error:
        raise StudioError("invalid_delivery", "Cannot read delivery.json: " + str(error)) from error
    if isinstance(candidate, dict) and candidate.get("generator") == GENERATOR:
        return candidate, data
    return None


def _sync_delivery(target, previous, state, render=None):
    if previous is None:
        return False
    delivery, original = previous
    delivery = dict(delivery)
    delivery.update(validation=state["validation"], files=_files(target), video_encoding="not_run")
    for field in ("source_sha256", "current_fragment_sha256", "revision", "settings", "effective_settings",
                  "modified_from_upstream", "html_stale", "build_needed"):
        if field in state:
            delivery[field] = state[field]
    # Old frame evidence cannot stand in for a fresh build or source/settings
    # update. The actual renderer remains responsible for evidence validation.
    delivery.pop("last_render", None)
    if render is not None:
        fields = ("status", "source_sha256", "revision", "report_file", "png_file", "png_sha256", "png_bytes",
                  "pixel_sha256", "width", "height", "time", "renderer", "reason", "project_recording")
        delivery["last_render"] = {field: render[field] for field in fields if field in render}
    data = (json.dumps(delivery, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
    if len(data) > MAX_DELIVERY_BYTES:
        raise StudioError("invalid_delivery", "Updated delivery.json exceeds the supported byte limit; project work was kept.")
    _external_path(target)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=target, prefix=".delivery-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
        current = _read_delivery(target)
        if current is None or current[1] != original:
            raise StudioError("delivery_changed", "delivery.json changed while this operation was running; project work was kept and the edited delivery file was not replaced.")
        os.replace(temporary, target / "delivery.json")
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return True


def _with_delivery(library, target, previous, result, render=False):
    updated = False
    if previous is not None:
        # Re-read current source/settings: a render can finish after a newer
        # edit, and its result must not validate that newer project revision.
        state = library.project_read(str(target))
        updated = _sync_delivery(target, previous, state, result if render else None)
    return {**result, "delivery_updated": updated}


def read_project(library, project_dir):
    return library.project_read(str(_external_path(project_dir)))


def update_project(library, project_dir, expected_sha256, source_file=None, settings_file=None):
    target = _external_path(project_dir)
    delivery = _read_delivery(target)
    updates = {}
    if source_file is not None:
        updates["fragment_source"] = _read_input(source_file, MAX_FRAGMENT_BYTES)
    if settings_file is not None:
        updates["settings"] = _load_json(_read_input(settings_file, MAX_SETTINGS_BYTES))
    result = library.project_update(str(target), expected_sha256, **updates)
    return _with_delivery(library, target, delivery, result)


def build_project(library, project_dir):
    target = _external_path(project_dir)
    delivery = _read_delivery(target)
    result = library.build(str(target))
    return _with_delivery(library, target, delivery, result)


def render_project(library, project_dir, output_dir, width=None, height=None, time=None, timeout=90):
    target = _external_path(project_dir)
    output = _external_path(output_dir)
    delivery = _read_delivery(target)
    try:
        result = library.render(str(target), str(output), width=width, height=height, time=time, timeout=timeout)
    except Exception as error:
        # Core can rebuild before an I/O error stops report publication. Do not
        # leave an earlier delivery success attached to that changed state.
        if delivery is not None:
            try:
                _sync_delivery(target, delivery, library.project_read(str(target)))
            except Exception as sync_error:
                error.delivery_sync_error = str(sync_error)
        raise
    return _with_delivery(library, target, delivery, result, render=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-root", help="Existing pinned Skill folder, instead of the installed cache")
    parser.add_argument("--source-root", help="Optional complete pinned upstream source checkout")
    parser.add_argument("--cache-dir", help="Cache directory outside this repository")
    parser.add_argument("--offline", action="store_true", help="Do not download toolchain or shader sources")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("setup", help="Explicitly install the verified, pinned toolchain")
    sub.add_parser("templates", help="List local project templates without the backend")
    for command in ("plan", "init"):
        child = sub.add_parser(command, help="Show a local plan" if command == "plan" else "Create an attributed project from a template")
        child.add_argument("--template", required=True)
        child.add_argument("--shader", help="Override the template's starting shader ID")
        child.add_argument("--name", help="Short project title; defaults to the template ID")
        if command == "init":
            child.add_argument("--out", required=True, help="New or empty directory outside the repository")
    sub.add_parser("doctor", help="Inspect the installed backend and available compiler")
    search = sub.add_parser("search", help="Search the pinned shader catalogue")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=8)
    inspect = sub.add_parser("inspect", help="Inspect an exact shader ID")
    inspect.add_argument("id")
    project_read = sub.add_parser("project-read", help="Read current source, hash and persistent project settings")
    project_read.add_argument("project_dir")
    project_update = sub.add_parser("project-update", help="Save source/settings with a source-hash guard and snapshot")
    project_update.add_argument("project_dir")
    project_update.add_argument("--expected-sha256", required=True)
    project_update.add_argument("--source-file", help="UTF-8 file containing the complete new main.frag")
    project_update.add_argument("--settings-file", help="JSON file containing width/height, time or uniforms overrides")
    build = sub.add_parser("build", help="Rebuild an exported project's HTML preview")
    build.add_argument("project_dir")
    render = sub.add_parser("render", help="Capture a real PNG and JSON evidence with installed Playwright/Chromium")
    render.add_argument("project_dir")
    render.add_argument("--out", required=True)
    render.add_argument("--width", type=int)
    render.add_argument("--height", type=int)
    render.add_argument("--time", type=float)
    render.add_argument("--timeout", type=int, default=90)
    validate = sub.add_parser("validate", help="Validate GLSL with the real compiler when available")
    validate.add_argument("fragment_path")
    args = parser.parse_args(argv)
    try:
        if args.command == "templates":
            result = {"schema_version": 1, "templates": load_templates()}
        elif args.command == "plan":
            result = project_plan(args.template, args.shader, args.name)
        elif args.command == "setup":
            if args.skill_root:
                raise StudioError("setup_skill_root", "setup installs into --cache-dir. Use --skill-root with doctor or project commands to select an existing toolchain.")
            root = install_toolchain(cache_dir=args.cache_dir, offline=args.offline)
            result = {"status": "ready", "skill_root": str(root), "source_access": "not_checked"}
        else:
            library = make_library(skill_root=args.skill_root, source_root=args.source_root, cache_dir=args.cache_dir, offline=args.offline)
            if args.command == "init":
                result = init_project(library, args.template, args.out, args.shader, args.name)
            elif args.command == "search":
                result = library.search(args.query, args.limit)
            elif args.command == "inspect":
                result = library.inspect(args.id)
            elif args.command == "project-read":
                result = read_project(library, args.project_dir)
            elif args.command == "project-update":
                result = update_project(library, args.project_dir, args.expected_sha256, args.source_file, args.settings_file)
            elif args.command == "build":
                result = build_project(library, args.project_dir)
            elif args.command == "render":
                result = render_project(library, args.project_dir, args.out, args.width, args.height, args.time, args.timeout)
            elif args.command == "validate":
                result = library.validate(args.fragment_path)
            else:
                result = library.doctor()
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 2 if result.get("status") == "not_run" else 1 if result.get("status") == "failed" else 0
    except Exception as error:
        if isinstance(error, (StudioError, ToolchainError)) or callable(getattr(error, "as_dict", None)):
            details = error.as_dict()
        elif isinstance(error, (OSError, ValueError)):
            details = {"code": "local_io_error", "message": str(error)}
        else:
            raise
        if hasattr(error, "delivery_sync_error"):
            details["delivery_sync_error"] = error.delivery_sync_error
        print(json.dumps({"error": details}, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
