"""Model-neutral, pinned and attributed access to GLSL Studies (Python 3.10+)."""
from __future__ import annotations

from collections import Counter
import copy
import difflib
import hashlib
import json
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
        return {"skill": "koryao-shader-studio", "version": "1.0.0", "total": len(values), "families": dict(Counter(x["family"] for x in values)), "collections": dict(sorted(Counter(x["collection"] for x in values).items())), "render_policies": dict(Counter(x["render_policy"] for x in values)), "source_commit": self.commit, "source_tree": self.catalog["tree"], "preview_claim": "Catalogued availability is not a claim that every shader was rendered or visually reviewed."}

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

    def _output_path(self, value):
        path = Path(value).expanduser().resolve()
        for protected in (SKILL_ROOT.resolve(), self.source_root, self.cache_dir):
            if protected and _under(path, protected):
                raise ShaderError("protected_output", "Export work into a separate project directory, outside the skill, pinned source and cache.", str(path))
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
        project = {"schema_version": 1, "generator": "koryao-shader-studio/1.0.0", "id": shader_id, "source_commit": self.commit, "upstream_blob_sha": entry["source_blob_sha"], "source_url": self._source_url(entry["source_path"]), "backup_repository": self.catalog["backup_repository"], "render_policy": entry["render_policy"], "runtime_notes": entry.get("runtime_notes", []), "library_kind": entry.get("library_recipe", {}).get("kind"), "dependencies": dependency_map, "validation": {"source_hash_verified": True, "shader_compile": "not_run", "browser_render": "not_run", "visual_review": "not_run"}}
        contents["project.json"] = (json.dumps(project, ensure_ascii=False, indent=2) + "\n").encode()
        output.mkdir(parents=True, exist_ok=True)
        for relative, data in contents.items():
            _write_atomic(output / relative, data)
        return {"status": "exported", "project_dir": str(output), "id": shader_id, "files": sorted(contents), "render_policy": entry["render_policy"], "runtime_notes": entry.get("runtime_notes", []), "next_step": "build" if entry["render_policy"] not in {"requires_multipass", "known_input_issue"} else "Provide the documented host inputs; the default single-pass viewer refuses this item."}

    def _project(self, project_dir):
        output = self._output_path(project_dir)
        file = output / "project.json"
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 1024 * 1024:
            raise ShaderError("invalid_project", "A project.json created by shader export is required.")
        try:
            project = json.loads(file.read_text(encoding="utf-8"))
        except (ValueError, OSError) as error:
            raise ShaderError("invalid_project", "Cannot read project.json.") from error
        if not isinstance(project, dict):
            raise ShaderError("invalid_project", "project.json must contain an object created by shader export.")
        if project.get("generator") != "koryao-shader-studio/1.0.0" or project.get("source_commit") != self.commit:
            raise ShaderError("project_version_mismatch", "The project must use this skill's pinned source version.")
        entry = self._entry(project.get("id"))
        return output, project, entry

    def build(self, project_dir):
        output, project, entry = self._project(project_dir)
        if entry["render_policy"] in {"requires_multipass", "known_input_issue"}:
            raise ShaderError("unsupported_default_preview", "This shader requires a separate host or missing input; a fake single-pass preview will not be generated.", {"id": entry["id"], "render_policy": entry["render_policy"], "notes": entry.get("runtime_notes", [])})
        fragment = (output / "main.frag").resolve()
        if not _under(fragment, output) or not fragment.is_file() or fragment.stat().st_size > MAX_FRAGMENT_BYTES:
            raise ShaderError("invalid_fragment", "main.frag must be a local fragment inside the project, smaller than 2 MiB.")
        data = fragment.read_bytes()
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ShaderError("invalid_fragment", "Shader source must be UTF-8 text.") from error
        modified = git_blob_sha(data) != entry["source_blob_sha"]
        payload = {"entry": entry, "fragment": text, "modified": modified, "source_url": self._source_url(entry["source_path"])}
        encoded = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
        template = (SKILL_ROOT / "assets/viewer.html").read_text(encoding="utf-8")
        if template.count("__KORYAO_PAYLOAD_JSON__") != 1:
            raise ShaderError("bad_viewer_template", "The viewer template must contain one payload marker.")
        target = output / "index.html"
        if target.is_symlink() or (target.exists() and VIEWER_MARKER not in target.read_text(encoding="utf-8", errors="replace")[:4096]):
            raise ShaderError("existing_html", "Refusing to replace an unrelated index.html.")
        html = "<!-- " + VIEWER_MARKER + " -->\n" + template.replace("__KORYAO_PAYLOAD_JSON__", encoded)
        _write_atomic(target, html.encode("utf-8"))
        project["current_fragment_sha256"] = hashlib.sha256(data).hexdigest()
        project["modified_from_upstream"] = modified
        project["validation"] = {"source_hash_verified": not modified, "shader_compile": "not_run", "browser_render": "not_run", "visual_review": "not_run"}
        _write_atomic(output / "project.json", (json.dumps(project, ensure_ascii=False, indent=2) + "\n").encode())
        return {"status": "built", "html": str(target), "file_url": target.as_uri(), "id": entry["id"], "modified_from_upstream": modified, "render_policy": entry["render_policy"], "runtime_notes": entry.get("runtime_notes", []), "validation": project["validation"], "next_step": "Open index.html in a WebGL2 browser and inspect window.__KORYAO_SHADER_REPORT__. A generated HTML file is not a successful render."}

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
        return {"python": sys.version.split()[0], "python_supported": sys.version_info >= (3, 10), "skill_root": str(SKILL_ROOT), "source_root": str(self.source_root) if self.source_root else None, "cache_dir": str(self.cache_dir), "offline": self.offline, "source_commit": self.commit, "indexed_shaders": len(self.entries), "glslangValidator": shutil.which("glslangValidator"), "browser_render": "not_checked", "browser_note": "A command path alone does not establish a working WebGL2 browser; open a generated viewer for real validation.", "model_api_requests": False, "network_use": "Pinned public source downloads only, on cache misses and when offline=false."}
