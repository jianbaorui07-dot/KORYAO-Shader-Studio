"""Fetch and load the fixed Shader Studio toolchain outside this repository.

The lock contains identities, not upstream shader or catalogue bytes. Downloaded
code is checked before import. Setup is explicit; discovery never installs code.
"""
from __future__ import annotations

import builtins
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import types
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parent.parent
LOCK_PATH = ROOT / "templates" / "toolchain.lock.json"
MAX_FILE_BYTES = 4 * 1024 * 1024


class ToolchainError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code

    def as_dict(self):
        return {"code": self.code, "message": str(self)}


def _under(path, parent):
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False


def blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def _require(condition):
    if not condition:
        raise ValueError("Invalid toolchain lock field")


def read_lock():
    try:
        lock = json.loads(LOCK_PATH.read_text(encoding="utf-8"))
        _require(lock["schema_version"] == 1)
        _require(re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", lock["repository"]))
        _require(re.fullmatch(r"[0-9a-f]{40}", lock["commit"]))
        _require(re.fullmatch(r"[0-9a-f]{40}", lock["source_commit"]))
        _require(lock["skill_path"] == "skills/koryao-shader-studio")
        _require(isinstance(lock["files"], list) and 1 <= len(lock["files"]) <= 100)
        seen = set()
        for record in lock["files"]:
            name = record["path"]
            path = PurePosixPath(name)
            _require(isinstance(name, str) and name not in ("", ".") and "\\" not in name and ":" not in name)
            _require(not any(ord(character) < 32 or ord(character) == 127 for character in name))
            _require(not path.is_absolute() and ".." not in path.parts and str(path) == name)
            _require(name not in seen)
            seen.add(name)
            _require(type(record["size"]) is int and 0 < record["size"] <= MAX_FILE_BYTES)
            _require(re.fullmatch(r"[0-9a-f]{40}", record["git_blob_sha"]))
        _require({"SKILL.md", "scripts/shader_core.py", "scripts/shader_render.py", "assets/catalog.json", "assets/source-files.json"} <= seen)
    except (OSError, ValueError, KeyError, TypeError, AssertionError) as error:
        raise ToolchainError("invalid_toolchain_lock", "The toolchain lock is invalid; restore it from a reviewed commit.") from error
    return lock


def cache_root(cache_dir=None):
    configured = cache_dir or os.environ.get("KORYAO_STUDIO_CACHE")
    if configured:
        root = Path(configured).expanduser().resolve()
    else:
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME")
        root = (Path(base).expanduser() if base else Path.home() / ".cache") / "koryao-shader-studio"
        root = root.resolve()
    if _under(root, ROOT):
        raise ToolchainError("cache_in_repository", "Choose a cache directory outside the repository.")
    return root


def installed_path(cache_dir=None, lock=None):
    return cache_root(cache_dir) / "toolchains" / (lock or read_lock())["commit"]


def _verified_bytes(data, record):
    if len(data) != record["size"] or blob_sha(data) != record["git_blob_sha"]:
        raise ToolchainError("toolchain_hash_mismatch", "Toolchain identity check failed for " + record["path"] + "; no code was loaded.")
    return data


def _safe_file(root, relative):
    file = root / relative
    current = file
    while current != root:
        if current.is_symlink():
            raise ToolchainError("toolchain_symlink", "Toolchain files and directories cannot be symbolic links.")
        current = current.parent
    if root.is_symlink() or not _under(file.resolve(), root.resolve()):
        raise ToolchainError("toolchain_symlink", "Toolchain paths must stay inside their installation.")
    return file


def _verified_files(root, lock=None):
    """Return the exact checked bytes, including delayed Python dependencies."""
    lock = lock or read_lock()
    root = Path(root).expanduser().absolute()
    if root.is_symlink() or not root.is_dir():
        raise ToolchainError("toolchain_missing", "Run python tools/studio.py setup, or supply --skill-root with the pinned Skill folder.")
    if root.parent.is_symlink():
        raise ToolchainError("toolchain_symlink", "The toolchain storage directory cannot be a symbolic link.")
    files = {}
    try:
        for record in lock["files"]:
            file = _safe_file(root, record["path"])
            if not file.is_file() or file.stat().st_size != record["size"]:
                raise ToolchainError("toolchain_hash_mismatch", "Missing or changed toolchain file: " + record["path"])
            with file.open("rb") as handle:
                files[record["path"]] = _verified_bytes(handle.read(record["size"] + 1), record)
    except OSError as error:
        raise ToolchainError("toolchain_read_failed", str(error)) from error
    return files


def verify_toolchain(root, lock=None):
    return _verified_files(root, lock)["scripts/shader_core.py"]


def _download(url, record):
    request = urllib.request.Request(url, headers={"User-Agent": "KORYAO-Shader-Studio-Templates/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = response.read(record["size"] + 1)
    except (OSError, urllib.error.URLError) as error:
        raise ToolchainError("toolchain_download_failed", "Could not download " + record["path"] + ". Retry setup or provide --skill-root. " + str(error)) from error
    return _verified_bytes(data, record)


def install_toolchain(cache_dir=None, offline=False):
    """Install only the locked files, atomically; never replace an existing tree."""
    lock = read_lock()
    target = installed_path(cache_dir, lock)
    if target.parent.is_symlink():
        raise ToolchainError("toolchain_symlink", "The toolchain storage directory cannot be a symbolic link.")
    if target.exists() or target.is_symlink():
        verify_toolchain(target, lock)
        return target
    if offline:
        raise ToolchainError("offline_toolchain_missing", "The pinned toolchain is not installed. Run setup once online, or use --skill-root.")
    if target.parent.is_symlink():
        raise ToolchainError("toolchain_symlink", "The toolchain storage directory cannot be a symbolic link.")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".setup-", dir=target.parent))
    try:
        base = "https://raw.githubusercontent.com/" + lock["repository"] + "/" + lock["commit"] + "/" + lock["skill_path"] + "/"
        for record in lock["files"]:
            data = _download(base + record["path"], record)
            file = staging / record["path"]
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        verify_toolchain(staging, lock)
        # Another setup may have finished while these downloads were running.
        if target.exists() or target.is_symlink():
            verify_toolchain(target, lock)
        else:
            try:
                staging.rename(target)
            except OSError:
                if not target.exists():
                    raise
                verify_toolchain(target, lock)
        return target
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def _verified_core(root, files):
    """Resolve sibling imports inside one private, verified module graph.

    shader_core imports shader_render lazily, and shader_render imports the
    core's error class and helpers. A global sys.path/sys.modules entry could
    select another Skill or unchecked Python/pyc, so neither is modified here.
    Each library captures its own checked source bytes and module identities.
    """
    sources = {
        PurePosixPath(name).stem: (root / name, data)
        for name, data in files.items()
        if PurePosixPath(name).parent == PurePosixPath("scripts") and name.endswith(".py")
    }
    modules = {}
    siblings = set(sources) | {"shader_core", "shader_render", "shader_tool", "mcp_server"}

    def verified_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level == 0 and name.partition(".")[0] in siblings:
            if name not in sources:
                raise ToolchainError("toolchain_module_missing", "The locked toolchain does not contain " + name + ".")
            return load(name)
        return builtins.__import__(name, globals, locals, fromlist, level)

    def load(name):
        if name in modules:
            return modules[name]
        filename, code = sources[name]
        module = types.ModuleType("koryao_verified_" + name)
        module.__file__ = str(filename)
        module.__dict__["__builtins__"] = {**vars(builtins), "__import__": verified_import}
        modules[name] = module
        try:
            # Execute checked bytes only; never ask Python to load cached pyc.
            exec(compile(code, module.__file__, "exec"), module.__dict__)
        except BaseException:
            modules.pop(name, None)
            raise
        return module

    return load("shader_core")


def make_library(skill_root=None, source_root=None, cache_dir=None, offline=False):
    lock = read_lock()
    root = Path(skill_root).expanduser().absolute() if skill_root else installed_path(cache_dir, lock)
    module = _verified_core(root, _verified_files(root, lock))
    library = module.ShaderLibrary(source_root=source_root, cache_dir=cache_root(cache_dir) / "sources", offline=offline)
    if library.commit != lock["source_commit"]:
        raise ToolchainError("source_version_mismatch", "The toolchain source snapshot differs from the lock.")
    # The repository was renamed from hi. The source commit and blob identities
    # stay fixed; this updates only the download host path in runtime memory.
    library.catalog["backup_repository"] = lock["repository"]
    return library
