"""Model-neutral, pinned and attributed access to GLSL Studies (Python 3.10+)."""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
import copy
import difflib
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

SKILL_ROOT = Path(__file__).resolve().parent.parent
VIEWER_MARKER = "KORYAO_SHADER_STUDIO_VIEWER v1"
MAX_SOURCE_BYTES = 4 * 1024 * 1024
MAX_FRAGMENT_BYTES = 2 * 1024 * 1024
MAX_PROJECT_BYTES = 1024 * 1024
MAX_SETTINGS_BYTES = 16 * 1024
MAX_PROJECT_UNIFORMS = 64
GENERATOR = "koryao-shader-studio/1.1.0"
SUPPORTED_GENERATORS = {"koryao-shader-studio/1.0.0", GENERATOR}


class ShaderError(Exception):
    def __init__(self, code, message, details=None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details

    def as_dict(self):
        result = {"code": self.code, "message": self.message}
        if self.details is not None:
            result["details"] = self.details
        return result


def git_blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def _under(path, parent):
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def _write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".koryao-", delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(data)
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


SYNONYMS = {
    "体积光": "volumetric light beam shaft", "低多边形": "faceted chiseled sculpt",
    "磨砂": "frosted rough glass", "折射": "refraction refract glass optics",
    "玻璃": "glass tumbler interfaces", "焦散": "caustic caustics transport",
    "穿透": "transmission transparency optics", "透明": "glass transparent transmission",
    "齿轮": "gear gears involute mechanical", "螺纹": "screw threads mechanical",
    "轴承": "bearing mechanical", "弹簧": "spring mechanical", "链条": "chain mechanical",
    "机械": "mechanical machine", "金属": "metal metals industrial",
    "铅笔": "pencil graphite print", "纸张": "paper print", "绘画": "paint pigment print",
    "水墨": "ink pigment print", "油画": "paint impasto pigment",
    "雾": "fog mist volumes volumetric", "云": "cloud clouds volumes",
    "水": "water liquid liquids fluids", "河": "river stream water",
    "海": "ocean sea water tidal", "流体": "fluid fluids dynamics",
    "岩石": "rock stone terrain sculpt", "石头": "stone rock sculpt",
    "大理石": "marble minerals", "玉石": "jade minerals subsurface",
    "地形": "terrain landscape", "山": "mountain alpine terrain",
    "植物": "plants leaves growth foliage", "树叶": "leaf leaves foliage",
    "风吹": "wind sway leaves fibres", "生长": "growth growing plants",
    "布料": "textiles fabric fibres", "织物": "textiles fabric weave",
    "毛发": "fur hair fibres", "火焰": "fire flame thermal combustion",
    "烟": "smoke volumes", "粒子": "particle particles vfx",
    "特效": "vfx effect", "霓虹": "neon emission glow",
    "极光": "aurora auroral volumes", "虹彩": "iridescent iridescence",
    "太空": "space astronomy star", "宇宙": "astronomy cosmic space",
    "细胞": "cell cells microscopic", "微观": "microscopic micro",
    "声波": "sound wave resonance", "声音": "sound resonance",
    "晶体": "crystal minerals", "雪": "snow ice", "冰": "ice frost",
    "食物": "food culinary", "蘑菇": "fungi mushroom",
    "相机": "camera lens ray", "镜头": "camera lens optics",
    "磨损": "wear weathered ageing", "生锈": "rust corrosion wear",
    "陶瓷": "ceramics glaze", "泡沫": "foams bubbles", "电子": "electronics circuit",
}


class ShaderLibrary:
    def __init__(self, source_root=None, cache_dir=None, offline=False):
        self.catalog = json.loads((SKILL_ROOT / "assets/catalog.json").read_text(encoding="utf-8"))
        self.files = json.loads((SKILL_ROOT / "assets/source-files.json").read_text(encoding="utf-8"))
        self.commit = self.catalog["commit"]
        self.offline = bool(offline)
        self.entries = {}
        for item in self.catalog["entries"]:
            entry = copy.deepcopy(item)
            profile = entry.get("uniform_profile")
            if profile:
                entry["declared_uniforms"] = copy.deepcopy(self.catalog["uniform_profiles"][profile])
            self.entries[entry["id"]] = entry
        explicit_root = source_root or os.environ.get("KORYAO_GLSL_SOURCE")
        self.source_root = Path(explicit_root).expanduser().resolve() if explicit_root else None
        if not self.source_root:
            candidate = SKILL_ROOT.parent.parent
            if (candidate / "tools/studies.py").is_file() and (candidate / "mechanical/lib").is_dir():
                self.source_root = candidate.resolve()
        if self.source_root and not self.source_root.is_dir():
            raise ShaderError("source_root_missing", "The configured source root does not exist.", str(self.source_root))
        cache_base = cache_dir or os.environ.get("KORYAO_GLSL_CACHE")
        if not cache_base:
            cache_base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / ".cache"))) / "koryao-shader-studio"
        self.cache_dir = Path(cache_base).expanduser().resolve() / self.commit

    def _entry(self, shader_id):
        if not isinstance(shader_id, str) or shader_id not in self.entries:
            choices = difflib.get_close_matches(str(shader_id), self.entries, n=5, cutoff=0.3)
            raise ShaderError("unknown_shader", "Choose an exact ID returned by search.", {"requested": shader_id, "suggestions": choices})
        return copy.deepcopy(self.entries[shader_id])

    def _source_url(self, path):
        return "https://github.com/" + self.catalog["source_repository"] + "/blob/" + self.commit + "/" + path

    def _checked(self, data, path):
        record = self.files[path]
        if len(data) != record["size"] or git_blob_sha(data) != record["sha"]:
            raise ShaderError("source_hash_mismatch", "Source bytes differ from the pinned snapshot; no substitute was used.", {"path": path, "expected_blob": record["sha"], "actual_blob": git_blob_sha(data)})
        return data

    def read_source(self, path):
        if path not in self.files or PurePosixPath(path).is_absolute() or ".." in PurePosixPath(path).parts:
            raise ShaderError("unknown_source_path", "Only paths in the pinned source manifest may be read.")
        record = self.files[path]
        if record["size"] > MAX_SOURCE_BYTES:
            raise ShaderError("source_too_large", "This source exceeds the supported read limit.")
        if self.source_root:
            local = (self.source_root / path).resolve()
            if not _under(local, self.source_root):
                raise ShaderError("source_path_escape", "Source symlinks must remain inside the checkout.")
            if not local.is_file():
                raise ShaderError("source_file_missing", "The configured checkout is incomplete.", path)
            if local.stat().st_size != record["size"]:
                raise ShaderError("source_hash_mismatch", "The configured source file has a different size.", path)
            return self._checked(local.read_bytes(), path)
        bundled = {"LICENSE": "UPSTREAM-LICENSE.txt", "THIRD_PARTY_NOTICES.md": "UPSTREAM-NOTICES.md"}.get(path)
        if bundled:
            return self._checked((SKILL_ROOT / "references" / bundled).read_bytes(), path)
        cached = self.cache_dir / "objects" / record["sha"]
        if cached.is_symlink():
            raise ShaderError("cache_symlink", "Refusing to use a symlink as a cache object.")
        if cached.is_file():
            if cached.stat().st_size != record["size"]:
                raise ShaderError("cache_corrupt", "The cached object has a different size; remove that cache object and retry.", str(cached))
            return self._checked(cached.read_bytes(), path)
        if self.offline:
            raise ShaderError("offline_cache_miss", "This source is not cached. Supply --source-root with the pinned checkout or fetch it once online.", {"path": path, "commit": self.commit})
        url = "https://raw.githubusercontent.com/" + self.catalog["backup_repository"] + "/" + self.commit + "/" + path
        request = urllib.request.Request(url, headers={"User-Agent": "KORYAO-Shader-Studio/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                data = response.read(MAX_SOURCE_BYTES + 1)
        except (OSError, urllib.error.URLError) as error:
            raise ShaderError("source_download_failed", "Could not fetch the pinned public source. A local --source-root also works.", {"path": path, "reason": str(error)}) from error
        self._checked(data, path)
        _write_atomic(cached, data)
        return data

    def stats(self):
        values = list(self.entries.values())
        return {"skill": "koryao-shader-studio", "version": "1.1.0", "total": len(values), "families": dict(Counter(x["family"] for x in values)), "collections": dict(sorted(Counter(x["collection"] for x in values).items())), "render_policies": dict(Counter(x["render_policy"] for x in values)), "source_commit": self.commit, "source_tree": self.catalog["tree"], "preview_claim": "Catalogued availability is not a claim that every shader was rendered or visually reviewed."}

    def search(self, query, limit=8, kind=None, collection=None):
        if not isinstance(query, str) or not query.strip():
            raise ShaderError("empty_query", "Provide a shader ID, English phrase, or Chinese visual/material query.")
        if type(limit) is not int or not 1 <= limit <= 50:
            raise ShaderError("bad_limit", "limit must be an integer from 1 to 50.")
        if kind and kind not in {"numbered", "showcase", "standalone", "hosted"}:
            raise ShaderError("bad_kind", "kind must be numbered, showcase, standalone, or hosted.")
        text = query.strip().lower()
        expanded = text
        for word, alternatives in SYNONYMS.items():
            if word in text:
                expanded += " " + alternatives
        terms = set(re.findall(r"[a-z0-9]+", expanded))
        matches = []
        for entry in self.entries.values():
            if kind and kind not in {entry["family"], entry.get("kind")}:
                continue
            if collection and entry["collection"] != collection:
                continue
            title = re.sub(r"([a-z])([A-Z])", r"\1 \2", entry["title"]).lower()
            haystack = (entry["id"] + " " + title + " " + entry.get("collection_title", "") + " " + entry["source_path"]).lower()
            score = 150 if text == entry["id"].lower() else 0
            score += 30 if text in title else 0
            score += sum(6 if re.search(r"\b" + re.escape(term) + r"\b", title) else 2 if term in haystack else 0 for term in terms)
            if score:
                matches.append((score, entry))
        matches.sort(key=lambda row: (-row[0], row[1]["id"]))
        return {"query": query, "total_matches": len(matches), "results": [{"id": e["id"], "title": e["title"], "collection": e["collection"], "family": e["family"], "score": score, "render_policy": e["render_policy"], "runtime_notes": e.get("runtime_notes", []), "source_url": self._source_url(e["source_path"])} for score, e in matches[:limit]]}

    def inspect(self, shader_id, include_source=False):
        entry = self._entry(shader_id)
        entry["source_commit"] = self.commit
        entry["source_url"] = self._source_url(entry["source_path"])
        if include_source:
            entry["source"] = self.read_source(entry["source_path"]).decode("utf-8")
            entry["source_hash_verified"] = True
        return entry

    def source(self, shader_id, library=False):
        entry = self._entry(shader_id)
        recipe = entry.get("library_recipe") if library else None
        if not recipe:
            return self.read_source(entry["source_path"])
        parts = []
        for segment in recipe["segments"]:
            if "literal" in segment:
                parts.append(segment["literal"])
            elif "join" in segment:
                parts.append("\n".join(self.read_source(p).decode("utf-8") for p in segment["join"]) + "\n")
            elif "read" in segment:
                parts.append(self.read_source(segment["read"]).decode("utf-8"))
            else:
                raise ShaderError("bad_library_recipe", "An unknown assembly segment was found.")
        data = "".join(parts).encode("utf-8")
        if hashlib.sha256(data).hexdigest() != recipe["output_sha256"]:
            raise ShaderError("library_assembly_mismatch", "The assembled library does not match the audited upstream assembly.")
        return data

    def _output_path(self, value, symlink_code="output_symlink"):
        raw = Path(value).expanduser().absolute()
        symlink = next((part for part in (raw, *raw.parents) if part.is_symlink()), None)
        try:
            path = raw.resolve()
        except (OSError, RuntimeError) as error:
            raise ShaderError(symlink_code if symlink else "invalid_output_path", "The output path cannot be resolved safely.", str(raw)) from error
        for protected in (SKILL_ROOT.resolve(), self.source_root, self.cache_dir.parent.resolve(), self.cache_dir.resolve()):
            if protected and _under(path, protected):
                raise ShaderError("protected_output", "Export work into a separate project directory, outside the skill, pinned source and cache.", str(path))
        if symlink is not None:
            raise ShaderError(symlink_code, "Project and output paths must not traverse symlinks.", str(symlink))
        return path

    def export(self, shader_id, output_dir):
        entry = self._entry(shader_id)
        output = self._output_path(output_dir)
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise ShaderError("output_not_empty", "Choose a new or empty output directory; existing work will not be overwritten.", str(output))
        contents = {"main.frag": self.source(shader_id), "upstream/LICENSE.txt": self.read_source("LICENSE"), "upstream/THIRD_PARTY_NOTICES.md": self.read_source("THIRD_PARTY_NOTICES.md"), "upstream/credit.md": self.read_source("credit.md")}
        if entry.get("library_recipe"):
            contents["library.glsl"] = self.source(shader_id, library=True)
        dependency_map = {}
        for dependency in entry.get("dependencies", []):
            dest = "passes/" + PurePosixPath(dependency).name
            contents[dest] = self.read_source(dependency)
            dependency_map[dependency] = dest
        project = {"schema_version": 1, "generator": GENERATOR, "id": shader_id, "source_commit": self.commit, "upstream_blob_sha": entry["source_blob_sha"], "source_url": self._source_url(entry["source_path"]), "backup_repository": self.catalog["backup_repository"], "render_policy": entry["render_policy"], "runtime_notes": entry.get("runtime_notes", []), "library_kind": entry.get("library_recipe", {}).get("kind"), "dependencies": dependency_map, "revision": 0, "settings": {}, "current_fragment_sha256": hashlib.sha256(contents["main.frag"]).hexdigest(), "modified_from_upstream": False, "html_stale": True, "validation": {"source_hash_verified": True, "shader_compile": "not_run", "browser_render": "not_run", "visual_review": "not_run"}}
        contents["project.json"] = (json.dumps(project, ensure_ascii=False, indent=2) + "\n").encode()
        output.mkdir(parents=True, exist_ok=True)
        for relative, data in contents.items():
            _write_atomic(output / relative, data)
        return {"status": "exported", "project_dir": str(output), "id": shader_id, "files": sorted(contents), "render_policy": entry["render_policy"], "runtime_notes": entry.get("runtime_notes", []), "next_step": "build" if entry["render_policy"] not in {"requires_multipass", "known_input_issue"} else "Provide the documented host inputs; the default single-pass viewer refuses this item."}

    def _project(self, project_dir):
        output = self._output_path(project_dir, symlink_code="project_symlink")
        data = self._project_file(output, "project.json", MAX_PROJECT_BYTES, "invalid_project")
        try:
            project = json.loads(data.decode("utf-8"))
        except (ValueError, OSError) as error:
            raise ShaderError("invalid_project", "Cannot read project.json.") from error
        if not isinstance(project, dict):
            raise ShaderError("invalid_project", "project.json must contain an object created by shader export.")
        if not isinstance(project.get("generator"), str) or project["generator"] not in SUPPORTED_GENERATORS or project.get("source_commit") != self.commit or type(project.get("schema_version")) is not int or project["schema_version"] != 1:
            raise ShaderError("project_version_mismatch", "The project must use this skill's pinned source version.")
        if type(project.get("revision", 0)) is not int or project.get("revision", 0) < 0:
            raise ShaderError("invalid_project", "The project revision must be a nonnegative integer.")
        entry = self._entry(project.get("id"))
        return output, project, entry

    @staticmethod
    def _project_file(output, name, limit, code):
        path = output / name
        if path.is_symlink() or not _under(path.resolve(), output) or not path.is_file() or path.stat().st_size > limit:
            raise ShaderError(code, name + " must be a regular file inside the exported project, no larger than " + str(limit) + " bytes.")
        try:
            with path.open("rb") as handle:
                data = handle.read(limit + 1)
        except OSError as error:
            raise ShaderError(code, "Cannot read " + name + ".") from error
        if len(data) > limit:
            raise ShaderError(code, name + " exceeds the supported size limit.")
        return data

    def _fragment(self, output):
        data = self._project_file(output, "main.frag", MAX_FRAGMENT_BYTES, "invalid_fragment")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ShaderError("invalid_fragment", "Shader source must be UTF-8 text.") from error
        return data, text

    @staticmethod
    def _finite_number(value):
        try:
            return type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            return False

    def _settings(self, value, entry):
        if not isinstance(value, dict) or set(value) - {"width", "height", "time", "uniforms"}:
            raise ShaderError("invalid_settings", "settings accepts only width, height, time and uniforms.")
        if ("width" in value) != ("height" in value):
            raise ShaderError("invalid_settings", "Provide width and height together.")
        for name in ("width", "height"):
            if name in value and (type(value[name]) is not int or not 1 <= value[name] <= 4096):
                raise ShaderError("invalid_settings", name + " must be an integer from 1 to 4096.")
        if "time" in value and (not self._finite_number(value["time"]) or not 0 <= value["time"] <= 86400):
            raise ShaderError("invalid_settings", "time must be a finite number from 0 to 86400 seconds.")
        overrides = value.get("uniforms", {})
        if not isinstance(overrides, dict) or len(overrides) > MAX_PROJECT_UNIFORMS:
            raise ShaderError("invalid_settings", "uniforms must be an object with at most 64 entries.")
        reserved = {"resolution", "uresolution", "iresolution", "time", "utime", "itime", "itimedelta", "iframerate", "iframe", "imouse", "idate", "receiver", "hasreceiver", "ureceiver", "uhasreceiver"}
        declared = entry.get("declared_uniforms", {})
        for name, uniform in overrides.items():
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name) or name.startswith("gl_") or name in {"__proto__", "prototype", "constructor"}:
                raise ShaderError("invalid_settings", "Uniform names must be GLSL identifiers of at most 64 characters.")
            normalized = name.replace("_", "").lower()
            if normalized in reserved or normalized.startswith(("ichannel", "uchannel")) or "sampler" in str(declared.get(name, "")).lower():
                raise ShaderError("reserved_uniform", "This uniform is controlled by the viewer's runtime contract; use dimensions/time settings or a separate host for external inputs.", {"uniform": name})
            if isinstance(uniform, list):
                valid = 1 <= len(uniform) <= 16 and all(self._finite_number(component) for component in uniform)
            else:
                valid = type(uniform) is bool or self._finite_number(uniform)
            if not valid:
                raise ShaderError("invalid_settings", "Uniform values must be finite numbers, booleans, or numeric vectors with 1 to 16 components.", {"uniform": name})
        if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")) > MAX_SETTINGS_BYTES:
            raise ShaderError("invalid_settings", "settings must fit within 16 KiB of UTF-8 JSON.")
        return copy.deepcopy(value)

    def _effective_settings(self, project, entry):
        overrides = self._settings(project.get("settings", {}), entry)
        numbered = entry["family"] in {"numbered", "study"}
        aspect = entry.get("aspect_ratio", [4, 3] if numbered else [16, 9])
        defaults = {"width": 320, "height": max(1, round(320 * aspect[1] / aspect[0])), "time": entry.get("defaults", {}).get("uTime" if numbered else "iTime", 1.2 if numbered else 0), "uniforms": {}}
        defaults.update(overrides)
        return defaults

    @staticmethod
    def _settings_sha256(settings):
        return hashlib.sha256(json.dumps(settings, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()

    @staticmethod
    def _unvalidated(modified):
        return {"source_hash_verified": not modified, "shader_compile": "not_run", "browser_render": "not_run", "visual_review": "not_run"}

    def _html_stale(self, output, project, source_sha256, settings):
        target = output / "index.html"
        if target.is_symlink() or not target.is_file() or project.get("html_stale", True):
            return True
        if project.get("built_fragment_sha256") != source_sha256 or project.get("built_settings_sha256") != self._settings_sha256(settings) or project.get("built_revision") != project.get("revision", 0):
            return True
        try:
            with target.open("rb") as handle:
                return VIEWER_MARKER.encode("utf-8") not in handle.read(4096)
        except OSError:
            return True

    @contextmanager
    def _project_lock(self, output):
        lock = output / ".koryao-project.lock"
        try:
            descriptor = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError as error:
            raise ShaderError("project_busy", "Another project write is in progress. Retry after it completes; an abandoned .koryao-project.lock must be reviewed before removal.", str(lock)) from error
        identity = os.fstat(descriptor)
        try:
            os.write(descriptor, str(os.getpid()).encode("ascii"))
            yield
        finally:
            os.close(descriptor)
            try:
                current = lock.lstat()
                if (current.st_dev, current.st_ino) == (identity.st_dev, identity.st_ino):
                    lock.unlink()
            except FileNotFoundError:
                pass

    def project_read(self, project_dir):
        output, project, entry = self._project(project_dir)
        data, text = self._fragment(output)
        source_sha256 = hashlib.sha256(data).hexdigest()
        settings = self._effective_settings(project, entry)
        modified = git_blob_sha(data) != entry["source_blob_sha"]
        stale = self._html_stale(output, project, source_sha256, settings)
        validation = self._unvalidated(modified) if stale or project.get("current_fragment_sha256") != source_sha256 else copy.deepcopy(project.get("validation", self._unvalidated(modified)))
        return {"status": "read", "project_dir": str(output), "id": entry["id"], "fragment_source": text, "source_sha256": source_sha256, "current_fragment_sha256": source_sha256, "revision": project.get("revision", 0), "settings": copy.deepcopy(project.get("settings", {})), "effective_settings": settings, "metadata": project, "modified_from_upstream": modified, "validation": validation, "html_stale": stale, "build_needed": stale}

    def project_update(self, project_dir, expected_sha256, fragment_source=None, settings=None):
        if not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected_sha256):
            raise ShaderError("invalid_expected_sha256", "expected_sha256 must be the 64-character source SHA256 from project_read.")
        if fragment_source is None and settings is None:
            raise ShaderError("no_update", "Provide fragment_source, settings, or both.")
        output, _, _ = self._project(project_dir)
        with self._project_lock(output):
            output, project, entry = self._project(output)
            previous_data, _ = self._fragment(output)
            previous_sha256 = hashlib.sha256(previous_data).hexdigest()
            if previous_sha256 != expected_sha256.lower():
                raise ShaderError("stale_project_hash", "main.frag has changed. Read the current project and reapply your edit using its SHA256.", {"expected_sha256": expected_sha256.lower(), "actual_sha256": previous_sha256, "revision": project.get("revision", 0)})
            data = previous_data
            if fragment_source is not None:
                if not isinstance(fragment_source, str):
                    raise ShaderError("invalid_fragment", "fragment_source must be UTF-8 text.")
                try:
                    data = fragment_source.encode("utf-8")
                except UnicodeEncodeError as error:
                    raise ShaderError("invalid_fragment", "fragment_source must be valid UTF-8 text.") from error
                if len(data) > MAX_FRAGMENT_BYTES:
                    raise ShaderError("invalid_fragment", "fragment_source exceeds the 2 MiB UTF-8 size limit.")
            updated_settings = self._settings(project.get("settings", {}), entry)
            if settings is not None:
                updated_settings.update(self._settings(settings, entry))
            updated_settings = self._settings(updated_settings, entry)
            previous_metadata = self._project_file(output, "project.json", MAX_PROJECT_BYTES, "invalid_project")
            if json.loads(previous_metadata.decode("utf-8")) != project:
                raise ShaderError("project_changed_during_update", "The project metadata changed during preparation; read it again before editing.")
            source_sha256 = hashlib.sha256(data).hexdigest()
            modified = git_blob_sha(data) != entry["source_blob_sha"]
            updated = copy.deepcopy(project)
            updated.update({"revision": project.get("revision", 0) + 1, "settings": updated_settings, "current_fragment_sha256": source_sha256, "modified_from_upstream": modified, "html_stale": True, "validation": self._unvalidated(modified)})
            metadata = (json.dumps(updated, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
            if len(metadata) > MAX_PROJECT_BYTES:
                raise ShaderError("invalid_project", "Updated project metadata exceeds the 1 MiB size limit.")
            history = output / ".koryao-history"
            if history.is_symlink() or (history.exists() and not history.is_dir()) or not _under(history.resolve(), output):
                raise ShaderError("unsafe_history", "The project history must be a real directory inside the project.")
            snapshot = None
            try:
                history.mkdir(exist_ok=True)
                snapshot = Path(tempfile.mkdtemp(prefix="r" + str(project.get("revision", 0)).zfill(6) + "-", dir=history))
                _write_atomic(snapshot / "main.frag", previous_data)
                _write_atomic(snapshot / "project.json", previous_metadata)
            except OSError as error:
                if snapshot is not None:
                    shutil.rmtree(snapshot, ignore_errors=True)
                raise ShaderError("snapshot_failed", "Could not snapshot the previous source and metadata; no project files were replaced.") from error
            if self._fragment(output)[0] != previous_data or self._project_file(output, "project.json", MAX_PROJECT_BYTES, "invalid_project") != previous_metadata:
                raise ShaderError("project_changed_during_update", "The project changed while its snapshot was prepared; read it again before editing.", {"snapshot_dir": str(snapshot)})
            try:
                _write_atomic(output / "main.frag", data)
                _write_atomic(output / "project.json", metadata)
            except OSError as error:
                try:
                    _write_atomic(output / "main.frag", previous_data)
                    _write_atomic(output / "project.json", previous_metadata)
                except OSError as restore_error:
                    raise ShaderError("project_update_incomplete", "The update and automatic restoration failed. Recover the previous source and metadata from the snapshot.", {"snapshot_dir": str(snapshot), "reason": str(restore_error)}) from error
                raise ShaderError("project_update_failed", "The update failed and the previous source and metadata were restored.", {"snapshot_dir": str(snapshot)}) from error
            return {"status": "updated", "project_dir": str(output), "id": entry["id"], "revision": updated["revision"], "previous_sha256": previous_sha256, "source_sha256": source_sha256, "current_fragment_sha256": source_sha256, "snapshot_dir": str(snapshot), "settings": updated_settings, "effective_settings": self._effective_settings(updated, entry), "modified_from_upstream": modified, "validation": updated["validation"], "html_stale": True, "build_needed": True, "next_step": "build"}

    def build(self, project_dir):
        output, _, _ = self._project(project_dir)
        with self._project_lock(output):
            output, project, entry = self._project(output)
            previous_metadata = self._project_file(output, "project.json", MAX_PROJECT_BYTES, "invalid_project")
            if json.loads(previous_metadata.decode("utf-8")) != project:
                raise ShaderError("project_changed_during_build", "The project metadata changed during preparation; build the current project again.")
            if entry["render_policy"] in {"requires_multipass", "known_input_issue"}:
                raise ShaderError("unsupported_default_preview", "This shader requires a separate host or missing input; a fake single-pass preview will not be generated.", {"id": entry["id"], "render_policy": entry["render_policy"], "notes": entry.get("runtime_notes", [])})
            data, text = self._fragment(output)
            source_sha256 = hashlib.sha256(data).hexdigest()
            modified = git_blob_sha(data) != entry["source_blob_sha"]
            settings = self._effective_settings(project, entry)
            runtime_entry = copy.deepcopy(entry)
            runtime_entry.setdefault("defaults", {}).update(settings["uniforms"])
            runtime_entry["defaults"]["uTime" if entry["family"] in {"numbered", "study"} else "iTime"] = settings["time"]
            runtime_entry["aspect_ratio"] = [settings["width"], settings["height"]]
            payload = {"entry": runtime_entry, "fragment": text, "modified": modified, "source_url": self._source_url(entry["source_path"]), "settings": settings, "source_sha256": source_sha256, "revision": project.get("revision", 0)}
            encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
            template = (SKILL_ROOT / "assets/viewer.html").read_text(encoding="utf-8")
            if template.count("__KORYAO_PAYLOAD_JSON__") != 1:
                raise ShaderError("bad_viewer_template", "The viewer template must contain one payload marker.")
            target = output / "index.html"
            if target.is_symlink() or (target.exists() and not target.is_file()):
                raise ShaderError("existing_html", "Refusing to replace an unrelated index.html.")
            if target.exists():
                with target.open("rb") as handle:
                    if VIEWER_MARKER.encode("utf-8") not in handle.read(4096):
                        raise ShaderError("existing_html", "Refusing to replace an unrelated index.html.")
            html = "<!-- " + VIEWER_MARKER + " -->\n" + template.replace("__KORYAO_PAYLOAD_JSON__", encoded)
            if self._fragment(output)[0] != data or self._project_file(output, "project.json", MAX_PROJECT_BYTES, "invalid_project") != previous_metadata:
                raise ShaderError("project_changed_during_build", "The project changed while its viewer was built. Build the current project again.")
            _write_atomic(target, html.encode("utf-8"))
            project.update({"current_fragment_sha256": source_sha256, "modified_from_upstream": modified, "built_fragment_sha256": source_sha256, "built_settings_sha256": self._settings_sha256(settings), "built_revision": project.get("revision", 0), "html_stale": False, "validation": self._unvalidated(modified)})
            _write_atomic(output / "project.json", (json.dumps(project, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8"))
            return {"status": "built", "html": str(target), "file_url": target.as_uri(), "id": entry["id"], "source_sha256": source_sha256, "revision": project.get("revision", 0), "settings": settings, "html_stale": False, "build_needed": False, "modified_from_upstream": modified, "render_policy": entry["render_policy"], "runtime_notes": entry.get("runtime_notes", []), "validation": project["validation"], "next_step": "Run shader_render or open index.html in a WebGL2 browser and inspect window.__KORYAO_SHADER_REPORT__. A generated HTML file is not a successful render."}

    def render(self, project_dir, output_dir, width=None, height=None, time=None, timeout=90):
        self._project(project_dir)
        self._output_path(output_dir)
        from shader_render import render_project
        return render_project(self, project_dir, output_dir, width=width, height=height, time=time, timeout=timeout)

    def record_render(self, project_dir, expected_sha256, expected_revision, expected_settings_sha256, report_path, result):
        """Record evidence only while it still describes the same project inputs."""
        output, _, _ = self._project(project_dir)
        report_file = self._output_path(report_path)
        if Path(report_path).expanduser().is_symlink() or not report_file.is_file():
            raise ShaderError("invalid_render_report", "The render report must be a saved regular file outside protected source and cache directories.")
        with self._project_lock(output):
            output, project, entry = self._project(output)
            data, _ = self._fragment(output)
            source_sha256 = hashlib.sha256(data).hexdigest()
            settings_sha256 = self._settings_sha256(self._effective_settings(project, entry))
            if source_sha256 != expected_sha256 or project.get("revision", 0) != expected_revision or settings_sha256 != expected_settings_sha256:
                return {"recorded": False, "reason": "project_changed", "source_sha256": source_sha256, "revision": project.get("revision", 0)}
            status = result.get("status")
            if status not in {"rendered", "failed", "not_run"}:
                raise ShaderError("invalid_render_report", "The renderer must report rendered, failed, or not_run.")
            webgl = result.get("webgl") if isinstance(result.get("webgl"), dict) else {}
            compiled = webgl.get("compiled") is True and webgl.get("linked") is True
            compile_status = "passed" if compiled else "failed" if webgl.get("compile_attempted") is True else "not_run"
            png_file = result.get("png_file")
            png_exists = isinstance(png_file, str) and not Path(png_file).is_symlink() and self._output_path(png_file).is_file()
            rendered = status == "rendered" and compiled and webgl.get("status") == "ready" and webgl.get("drawn") is True and type(webgl.get("gl_error")) is int and webgl["gl_error"] == 0 and png_exists
            if status == "rendered" and not rendered:
                raise ShaderError("invalid_render_report", "A rendered result requires saved PNG evidence and successful WebGL compile, link, and draw results.")
            validation = self._unvalidated(git_blob_sha(data) != entry["source_blob_sha"])
            validation["shader_compile"] = "not_run" if status == "not_run" else compile_status
            validation["browser_render"] = "passed" if rendered else "failed" if status == "failed" and webgl else "not_run"
            project["validation"] = validation
            project["last_render"] = {"status": status, "source_sha256": source_sha256, "revision": expected_revision, "settings_sha256": settings_sha256, "report_file": str(report_file), "width": result.get("width"), "height": result.get("height"), "time": result.get("time"), "renderer": result.get("renderer"), "png_file": png_file if rendered else None}
            _write_atomic(output / "project.json", (json.dumps(project, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8"))
            return {"recorded": True, "validation": validation}

    def validate(self, fragment_path):
        path = Path(fragment_path).expanduser().resolve()
        if not path.is_file() or path.stat().st_size > MAX_FRAGMENT_BYTES:
            raise ShaderError("invalid_fragment", "Choose a fragment file smaller than 2 MiB.")
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise ShaderError("invalid_fragment", "Shader source must be UTF-8.") from error
        clean = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
        checks = {"glsl_es_300": bool(re.search(r"^\s*#version\s+300\s+es\b", clean)), "main_entry": bool(re.search(r"\bvoid\s+main\s*\(", clean)), "no_unresolved_includes": not bool(re.search(r"^\s*#\s*include\b", clean, re.M))}
        if not all(checks.values()):
            return {"status": "failed", "checks": checks, "compiler": "not_run", "visual_review": "not_run"}
        compiler = shutil.which("glslangValidator")
        if not compiler:
            return {"status": "not_run", "checks": checks, "compiler": "glslangValidator_missing", "next_step": "Install glslangValidator or use the generated WebGL2 viewer to obtain actual compile/link/draw results.", "visual_review": "not_run"}
        try:
            result = subprocess.run([compiler, "-S", "frag", str(path)], text=True, capture_output=True, timeout=45)
        except subprocess.TimeoutExpired as error:
            raise ShaderError("compiler_timeout", "The compiler exceeded 45 seconds.") from error
        return {"status": "passed" if result.returncode == 0 else "failed", "checks": checks, "compiler": compiler, "return_code": result.returncode, "log": (result.stdout + result.stderr)[-12000:], "browser_render": "not_run", "visual_review": "not_run"}

    def doctor(self):
        return {"python": sys.version.split()[0], "python_supported": sys.version_info >= (3, 10), "skill_root": str(SKILL_ROOT), "source_root": str(self.source_root) if self.source_root else None, "cache_dir": str(self.cache_dir), "offline": self.offline, "source_commit": self.commit, "indexed_shaders": len(self.entries), "glslangValidator": shutil.which("glslangValidator"), "playwright_python": importlib.util.find_spec("playwright") is not None, "browser_render": "not_checked", "browser_note": "A command or package path alone does not establish a working WebGL2 browser; run shader_render or open a generated viewer for real validation.", "model_api_requests": False, "network_use": "Pinned public source downloads only, on cache misses and when offline=false."}
