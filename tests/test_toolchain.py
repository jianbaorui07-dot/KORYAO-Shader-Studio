"""Offline behavior checks for the explicit, pinned external toolchain."""

import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock
import urllib.error

from tools import toolchain


def git_record(path, data):
    identity = b"blob " + str(len(data)).encode("ascii") + b"\0" + data
    return {"path": path, "size": len(data), "git_blob_sha": hashlib.sha1(identity).hexdigest()}


class CheckedInLockTests(unittest.TestCase):
    def test_lock_pins_the_complete_skill_snapshot(self):
        lock = toolchain.read_lock()
        self.assertEqual(lock["repository"], "jianbaorui07-dot/KORYAO-Shader-Studio")
        self.assertEqual(lock["commit"], "07cc6a9f05ddb35359634de0b12bda1323cddc3f")
        self.assertEqual(lock["source_commit"], "fbd8580b87b6b29578f3a4a0f9249128a7de64c9")
        self.assertEqual(lock["skill_path"], "skills/koryao-shader-studio")
        expected = {
            ".gitignore", "LICENSE", "SKILL.md", "agents/openai.yaml",
            "assets/catalog.json", "assets/icon.svg", "assets/source-files.json", "assets/viewer.html",
            "references/UPSTREAM-LICENSE.txt", "references/UPSTREAM-NOTICES.md",
            "references/clients.md", "references/origin.md", "references/project-editing.md",
            "references/source-contracts.md", "references/validation.md",
            "scripts/mcp_server.py", "scripts/shader_core.py", "scripts/shader_render.py", "scripts/shader_tool.py",
        }
        self.assertEqual({record["path"] for record in lock["files"]}, expected)
        self.assertEqual(len(lock["files"]), len(expected))
        for record in lock["files"]:
            self.assertEqual(set(record), {"path", "size", "git_blob_sha"})
            self.assertIs(type(record["size"]), int)
            self.assertGreater(record["size"], 0)
            self.assertRegex(record["git_blob_sha"], r"^[0-9a-f]{40}$")


class ToolchainTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="koryao-toolchain-test-")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.cache = self.base / "cache"
        self.source_commit = "b" * 40
        core = (
            "CORE_IDENTITY = object()\n"
            "class ShaderLibrary:\n"
            "    def __init__(self, source_root=None, cache_dir=None, offline=False):\n"
            "        self.source_root = source_root\n"
            "        self.cache_dir = cache_dir\n"
            "        self.offline = offline\n"
            f"        self.commit = {self.source_commit!r}\n"
            "        self.catalog = {'backup_repository': 'original/upstream'}\n"
            "        self.loaded_from = __file__\n"
            "        self.core_identity = CORE_IDENTITY\n"
            "    def render(self):\n"
            "        from shader_render import render_project\n"
            "        return render_project(self)\n"
        )
        renderer = (
            "from shader_core import CORE_IDENTITY\n"
            "def render_project(library):\n"
            "    return {'core_identity': CORE_IDENTITY, 'loaded_from': __file__}\n"
        )
        self.files = {
            "SKILL.md": b"# Synthetic toolchain fixture\n",
            "LICENSE": b"Synthetic license fixture.\n",
            "assets/catalog.json": json.dumps({"commit": self.source_commit}).encode(),
            "assets/source-files.json": b"{}\n",
            "assets/viewer.html": b"<!doctype html><title>Fixture</title>\n",
            "references/UPSTREAM-LICENSE.txt": b"Synthetic upstream license.\n",
            "references/UPSTREAM-NOTICES.md": b"Synthetic upstream notices.\n",
            "scripts/shader_core.py": core.encode(),
            "scripts/shader_render.py": renderer.encode(),
        }
        self.lock = {
            "schema_version": 1,
            "repository": "example/pinned-toolchain",
            "commit": "a" * 40,
            "source_commit": self.source_commit,
            "skill_path": "skills/koryao-shader-studio",
            "files": [git_record(path, data) for path, data in self.files.items()],
        }
        self.lock_path = self.base / "toolchain.lock.json"
        self.write_lock()
        lock_patch = mock.patch.object(toolchain, "LOCK_PATH", self.lock_path)
        lock_patch.start()
        self.addCleanup(lock_patch.stop)
        network_patch = mock.patch.object(toolchain.urllib.request, "urlopen")
        self.urlopen = network_patch.start()
        self.urlopen.side_effect = AssertionError("Tests must never use the network")
        self.addCleanup(network_patch.stop)

    @property
    def target(self):
        return self.cache / "toolchains" / self.lock["commit"]

    @property
    def download_base(self):
        return (
            "https://raw.githubusercontent.com/"
            + self.lock["repository"] + "/" + self.lock["commit"] + "/"
            + self.lock["skill_path"] + "/"
        )

    def write_lock(self, lock=None):
        self.lock_path.write_text(json.dumps(self.lock if lock is None else lock), encoding="utf-8")

    def write_tree(self, root=None):
        root = self.target if root is None else root
        for relative, data in self.files.items():
            file = root / relative
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(data)
        return root

    def serve_locked_file(self, request, **kwargs):
        self.assertTrue(request.full_url.startswith(self.download_base), request.full_url)
        relative = request.full_url[len(self.download_base):]
        self.assertIn(relative, self.files)
        return io.BytesIO(self.files[relative])

    def allow_fixture_downloads(self):
        self.urlopen.side_effect = self.serve_locked_file

    def assert_error(self, code, function, *args, **kwargs):
        with self.assertRaises(toolchain.ToolchainError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def assert_no_staging(self, parent=None):
        parent = self.target.parent if parent is None else parent
        self.assertEqual(list(parent.glob(".setup-*")), [])

    def symlink(self, link, target, directory=False):
        try:
            link.symlink_to(target, target_is_directory=directory)
        except (NotImplementedError, OSError) as error:
            self.skipTest("Symbolic links are unavailable: " + str(error))

    def test_missing_or_malformed_lock_fails_closed(self):
        self.lock_path.unlink()
        self.assert_error("invalid_toolchain_lock", toolchain.read_lock)
        for raw in ("{", "null", "[]", '{"schema_version": 1}'):
            with self.subTest(raw=raw):
                self.lock_path.write_text(raw, encoding="utf-8")
                self.assert_error("invalid_toolchain_lock", toolchain.read_lock)

    def test_invalid_lock_fields_are_rejected(self):
        cases = [
            ("schema_version", 2),
            ("repository", "https://example.invalid/repository"),
            ("commit", "main"),
            ("source_commit", "b" * 39),
            ("skill_path", "different/skill"),
            ("files", []),
            ("files", self.lock["files"] + [self.lock["files"][0]]),
            ("files", [record for record in self.lock["files"] if record["path"] != "scripts/shader_core.py"]),
            ("files", [record for record in self.lock["files"] if record["path"] != "scripts/shader_render.py"]),
        ]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                invalid = copy.deepcopy(self.lock)
                invalid[field] = value
                self.write_lock(invalid)
                self.assert_error("invalid_toolchain_lock", toolchain.read_lock)
        for field, value in (
            ("size", 0), ("size", True), ("size", "10"),
            ("size", toolchain.MAX_FILE_BYTES + 1), ("git_blob_sha", "bad"),
        ):
            with self.subTest(record_field=field, value=value):
                invalid = copy.deepcopy(self.lock)
                invalid["files"][0][field] = value
                self.write_lock(invalid)
                self.assert_error("invalid_toolchain_lock", toolchain.read_lock)

    def test_unsafe_lock_paths_are_rejected_before_installation(self):
        paths = (
            "../escape", "/absolute", "C:/absolute", "scripts\\escape.py",
            "scripts/../escape", "./alias", "assets//alias", "assets/",
            ".", "embedded\0name", "line\nbreak",
        )
        for path in paths:
            with self.subTest(path=path):
                invalid = copy.deepcopy(self.lock)
                invalid["files"].append(git_record(path, b"outside\n"))
                self.write_lock(invalid)
                self.assert_error("invalid_toolchain_lock", toolchain.install_toolchain, self.cache)
                self.assertFalse(self.cache.exists())
        self.urlopen.assert_not_called()

    def test_optimized_python_still_rejects_path_traversal(self):
        invalid = copy.deepcopy(self.lock)
        invalid["files"].append(git_record("../escape", b"outside\n"))
        self.write_lock(invalid)
        script = (
            "from pathlib import Path\n"
            "import sys\n"
            "from tools import toolchain\n"
            "toolchain.LOCK_PATH = Path(sys.argv[1])\n"
            "try:\n"
            "    toolchain.read_lock()\n"
            "except toolchain.ToolchainError as error:\n"
            "    print(error.code)\n"
            "    raise SystemExit(0 if error.code == 'invalid_toolchain_lock' else 2)\n"
            "raise SystemExit('Unsafe lock was accepted with Python optimization')\n"
        )
        result = subprocess.run(
            [sys.executable, "-B", "-O", "-c", script, str(self.lock_path)],
            cwd=toolchain.ROOT, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.strip(), "invalid_toolchain_lock")

    def test_repository_cache_and_alias_into_repository_are_rejected(self):
        repository = self.base / "repository"
        repository.mkdir()
        alias = self.base / "repository-alias"
        self.symlink(alias, repository, directory=True)
        with mock.patch.object(toolchain, "ROOT", repository):
            for cache in (repository, repository / "nested", alias / "nested"):
                with self.subTest(cache=cache):
                    self.assert_error("cache_in_repository", toolchain.cache_root, cache)

    def test_explicit_cache_takes_precedence_over_environment(self):
        environment_cache = self.base / "environment-cache"
        with mock.patch.dict(os.environ, {"KORYAO_STUDIO_CACHE": str(environment_cache)}):
            self.assertEqual(toolchain.cache_root(), environment_cache.resolve())
            self.assertEqual(toolchain.cache_root(self.cache), self.cache.resolve())

    def test_external_cache_alias_is_resolved_and_allowed(self):
        self.cache.mkdir()
        alias = self.base / "cache-alias"
        self.symlink(alias, self.cache, directory=True)
        self.allow_fixture_downloads()
        installed = toolchain.install_toolchain(alias)
        self.assertEqual(installed, self.target)
        self.assertEqual(toolchain.cache_root(alias), self.cache.resolve())

    def test_offline_setup_missing_cache_has_no_side_effects(self):
        self.assert_error(
            "offline_toolchain_missing", toolchain.install_toolchain,
            cache_dir=self.cache, offline=True,
        )
        self.assertFalse(self.cache.exists())
        self.urlopen.assert_not_called()

    def test_library_discovery_does_not_implicitly_install(self):
        self.assert_error("toolchain_missing", toolchain.make_library, cache_dir=self.cache)
        self.assertFalse(self.cache.exists())
        self.urlopen.assert_not_called()

    def test_setup_downloads_only_locked_files_at_the_locked_commit(self):
        self.allow_fixture_downloads()
        installed = toolchain.install_toolchain(self.cache)
        self.assertEqual(installed, self.target)
        files = {str(path.relative_to(installed)).replace(os.sep, "/")
                 for path in installed.rglob("*") if path.is_file()}
        self.assertEqual(files, set(self.files))
        self.assertEqual(toolchain.verify_toolchain(installed), self.files["scripts/shader_core.py"])
        self.assertEqual(
            {call.args[0].full_url for call in self.urlopen.call_args_list},
            {self.download_base + relative for relative in self.files},
        )
        self.assertEqual(self.urlopen.call_count, len(self.files))
        self.assert_no_staging()

    def test_repeated_setup_verifies_and_reuses_existing_installation(self):
        self.allow_fixture_downloads()
        installed = toolchain.install_toolchain(self.cache)
        mtimes = {name: (installed / name).stat().st_mtime_ns for name in self.files}
        self.urlopen.reset_mock()
        self.urlopen.side_effect = AssertionError("Cached setup must not fetch again")
        for offline in (False, True):
            self.assertEqual(toolchain.install_toolchain(self.cache, offline=offline), installed)
        self.assertEqual(mtimes, {name: (installed / name).stat().st_mtime_ns for name in self.files})
        self.urlopen.assert_not_called()
        self.assert_no_staging()

    def test_same_size_tampering_is_rejected_without_repair(self):
        self.write_tree()
        path = self.target / "assets/catalog.json"
        changed = b"!" + path.read_bytes()[1:]
        path.write_bytes(changed)
        for offline in (False, True):
            self.assert_error(
                "toolchain_hash_mismatch", toolchain.install_toolchain,
                self.cache, offline=offline,
            )
        self.assert_error("toolchain_hash_mismatch", toolchain.make_library, cache_dir=self.cache)
        self.assertEqual(path.read_bytes(), changed)
        self.urlopen.assert_not_called()
        self.assert_no_staging()

    def test_missing_or_resized_files_are_rejected(self):
        self.write_tree()
        path = self.target / "SKILL.md"
        for changed in (None, b"short\n", self.files["SKILL.md"] + b"extra"):
            with self.subTest(changed=changed):
                if changed is None:
                    path.unlink()
                else:
                    path.write_bytes(changed)
                self.assert_error("toolchain_hash_mismatch", toolchain.verify_toolchain, self.target)

    def test_failed_download_removes_partial_installation(self):
        calls = []

        def fail_after_two_files(request, **kwargs):
            calls.append(request.full_url)
            if len(calls) == 3:
                raise urllib.error.URLError("simulated offline connection")
            return self.serve_locked_file(request, **kwargs)

        self.urlopen.side_effect = fail_after_two_files
        self.assert_error("toolchain_download_failed", toolchain.install_toolchain, self.cache)
        self.assertEqual(len(calls), 3)
        self.assertFalse(self.target.exists())
        self.assert_no_staging()

    def test_download_hash_mismatch_removes_partial_installation(self):
        def corrupt_response(request, **kwargs):
            if request.full_url.endswith("/assets/catalog.json"):
                original = self.files["assets/catalog.json"]
                return io.BytesIO(b"!" + original[1:])
            return self.serve_locked_file(request, **kwargs)

        self.urlopen.side_effect = corrupt_response
        self.assert_error("toolchain_hash_mismatch", toolchain.install_toolchain, self.cache)
        self.assertFalse(self.target.exists())
        self.assert_no_staging()

    def test_download_reads_only_the_expected_size_plus_one(self):
        record = self.lock["files"][0]
        response = mock.MagicMock()
        response.__enter__.return_value = response

        def bounded_read(size):
            self.assertLessEqual(size, record["size"] + 1)
            return b"x" * size

        response.read.side_effect = bounded_read
        self.urlopen.side_effect = None
        self.urlopen.return_value = response
        self.assert_error(
            "toolchain_hash_mismatch", toolchain._download,
            self.download_base + record["path"], record,
        )
        response.read.assert_called_once()

    def test_write_failure_removes_staging(self):
        self.allow_fixture_downloads()
        original_write = Path.write_bytes

        def fail_catalog_write(path, data):
            if path.name == "catalog.json":
                raise OSError("simulated full disk")
            return original_write(path, data)

        with mock.patch.object(Path, "write_bytes", autospec=True, side_effect=fail_catalog_write):
            with self.assertRaises(OSError):
                toolchain.install_toolchain(self.cache)
        self.assertFalse(self.target.exists())
        self.assert_no_staging()

    def test_symlinked_installation_is_rejected(self):
        real = self.write_tree(self.base / "real-skill")
        self.target.parent.mkdir(parents=True)
        self.symlink(self.target, real, directory=True)
        with self.assertRaises(toolchain.ToolchainError) as caught:
            toolchain.install_toolchain(self.cache, offline=True)
        self.assertIn(caught.exception.code, {"toolchain_missing", "toolchain_symlink"})
        self.urlopen.assert_not_called()

    def test_broken_installation_symlink_is_not_overwritten(self):
        self.target.parent.mkdir(parents=True)
        self.symlink(self.target, self.base / "missing-skill", directory=True)
        with self.assertRaises(toolchain.ToolchainError):
            toolchain.install_toolchain(self.cache)
        self.assertTrue(self.target.is_symlink())
        self.urlopen.assert_not_called()

    def test_symlinked_toolchains_directory_is_always_rejected(self):
        for existing in (False, True):
            for offline in (False, True):
                with self.subTest(existing=existing, offline=offline):
                    suffix = str(int(existing)) + str(int(offline))
                    cache = self.base / ("linked-cache-" + suffix)
                    cache.mkdir()
                    actual = self.base / ("actual-" + suffix)
                    actual.mkdir()
                    if existing:
                        self.write_tree(actual / self.lock["commit"])
                    self.symlink(cache / "toolchains", actual, directory=True)
                    self.assert_error(
                        "toolchain_symlink", toolchain.install_toolchain,
                        cache, offline=offline,
                    )
                    self.assertEqual(
                        sorted(path.name for path in actual.iterdir()),
                        [self.lock["commit"]] if existing else [],
                    )
        self.urlopen.assert_not_called()

    def test_internal_file_symlink_is_rejected_even_when_hash_matches(self):
        self.write_tree()
        file = self.target / "SKILL.md"
        outside = self.base / "same-bytes.md"
        outside.write_bytes(file.read_bytes())
        file.unlink()
        self.symlink(file, outside)
        self.assert_error("toolchain_symlink", toolchain.verify_toolchain, self.target)

    def test_internal_directory_symlink_is_rejected(self):
        self.write_tree()
        assets = self.target / "assets"
        outside = self.base / "outside-assets"
        shutil.move(str(assets), str(outside))
        self.symlink(assets, outside, directory=True)
        self.assert_error("toolchain_symlink", toolchain.verify_toolchain, self.target)

    def test_another_valid_setup_wins_without_being_overwritten(self):
        marker = self.target / "other-setup-marker"

        def another_setup_finishes(request, **kwargs):
            if request.full_url.endswith("/scripts/shader_core.py"):
                self.write_tree()
                marker.write_text("preserve", encoding="utf-8")
            return self.serve_locked_file(request, **kwargs)

        self.urlopen.side_effect = another_setup_finishes
        self.assertEqual(toolchain.install_toolchain(self.cache), self.target)
        self.assertEqual(marker.read_text(encoding="utf-8"), "preserve")
        self.assertEqual(toolchain.verify_toolchain(self.target), self.files["scripts/shader_core.py"])
        self.assert_no_staging()

    def test_another_corrupt_setup_is_rejected_and_preserved(self):
        def corrupt_setup_finishes(request, **kwargs):
            if request.full_url.endswith("/scripts/shader_core.py"):
                self.write_tree()
                (self.target / "SKILL.md").write_bytes(b"changed")
            return self.serve_locked_file(request, **kwargs)

        self.urlopen.side_effect = corrupt_setup_finishes
        self.assert_error("toolchain_hash_mismatch", toolchain.install_toolchain, self.cache)
        self.assertEqual((self.target / "SKILL.md").read_bytes(), b"changed")
        self.assert_no_staging()

    def test_external_verified_skill_is_loaded_with_the_requested_locations(self):
        skill = self.write_tree(self.base / "external-skill")
        source = self.base / "external-source"
        source.mkdir()
        library = toolchain.make_library(
            skill_root=skill, source_root=source, cache_dir=self.cache, offline=True,
        )
        self.assertEqual(library.source_root, source)
        self.assertEqual(library.cache_dir, self.cache.resolve() / "sources")
        self.assertIs(library.offline, True)
        self.assertEqual(library.loaded_from, str(skill / "scripts/shader_core.py"))
        self.assertEqual(library.catalog["backup_repository"], self.lock["repository"])
        self.assertEqual((skill / "assets/catalog.json").read_bytes(), self.files["assets/catalog.json"])
        self.assertFalse(self.target.exists())
        self.urlopen.assert_not_called()

    def test_renderer_import_remains_available_after_library_creation(self):
        skill = self.write_tree(self.base / "external-skill")
        original_path = sys.path[:]
        library = toolchain.make_library(skill_root=skill, cache_dir=self.cache, offline=True)
        result = library.render()
        self.assertIs(result["core_identity"], library.core_identity)
        self.assertEqual(result["loaded_from"], str(skill / "scripts/shader_render.py"))
        self.assertEqual(sys.path, original_path)
        self.urlopen.assert_not_called()

    def test_preloaded_shader_modules_cannot_replace_verified_modules(self):
        skill = self.write_tree(self.base / "external-skill")
        foreign_core = types.ModuleType("shader_core")
        foreign_core.CORE_IDENTITY = object()
        foreign_render = types.ModuleType("shader_render")
        foreign_render.render_project = mock.Mock(side_effect=AssertionError("Unverified renderer executed"))
        with mock.patch.dict(sys.modules, {"shader_core": foreign_core, "shader_render": foreign_render}):
            library = toolchain.make_library(skill_root=skill, cache_dir=self.cache, offline=True)
            result = library.render()
            self.assertIs(result["core_identity"], library.core_identity)
            self.assertIsNot(result["core_identity"], foreign_core.CORE_IDENTITY)
            self.assertEqual(result["loaded_from"], str(skill / "scripts/shader_render.py"))
            self.assertIs(sys.modules["shader_core"], foreign_core)
            self.assertIs(sys.modules["shader_render"], foreign_render)
        foreign_render.render_project.assert_not_called()
        self.urlopen.assert_not_called()

    def test_two_verified_roots_keep_their_lazy_imports_isolated(self):
        first_skill = self.write_tree(self.base / "first-skill")
        second_skill = self.write_tree(self.base / "second-skill")
        first = toolchain.make_library(skill_root=first_skill, cache_dir=self.cache, offline=True)
        second = toolchain.make_library(skill_root=second_skill, cache_dir=self.cache, offline=True)
        # Load the second renderer first, then return to the earlier library.
        second_result = second.render()
        first_result = first.render()
        self.assertIs(first_result["core_identity"], first.core_identity)
        self.assertIs(second_result["core_identity"], second.core_identity)
        self.assertIsNot(first.core_identity, second.core_identity)
        self.assertEqual(first_result["loaded_from"], str(first_skill / "scripts/shader_render.py"))
        self.assertEqual(second_result["loaded_from"], str(second_skill / "scripts/shader_render.py"))
        self.assertIs(first.render()["core_identity"], first.core_identity)
        self.urlopen.assert_not_called()

    def test_lazy_renderer_executes_captured_verified_bytes(self):
        skill = self.write_tree(self.base / "external-skill")
        library = toolchain.make_library(skill_root=skill, cache_dir=self.cache, offline=True)
        for name in ("shader_core.py", "shader_render.py"):
            (skill / "scripts" / name).write_text(
                "raise RuntimeError('Unverified replacement executed')\n", encoding="utf-8",
            )
        result = library.render()
        self.assertIs(result["core_identity"], library.core_identity)
        self.assertEqual(result["loaded_from"], str(skill / "scripts/shader_render.py"))
        self.urlopen.assert_not_called()

    def test_tampered_renderer_is_rejected_before_core_execution(self):
        marker = self.base / "unexpected-core-execution"
        prefix = f"from pathlib import Path\nPath({str(marker)!r}).touch()\n".encode()
        self.files["scripts/shader_core.py"] = prefix + self.files["scripts/shader_core.py"]
        self.lock["files"] = [git_record(path, data) for path, data in self.files.items()]
        self.write_lock()
        self.write_tree()
        renderer = self.target / "scripts/shader_render.py"
        original = renderer.read_bytes()
        renderer.write_bytes(b"!" + original[1:])
        self.assert_error("toolchain_hash_mismatch", toolchain.make_library, cache_dir=self.cache)
        self.assertFalse(marker.exists())
        self.urlopen.assert_not_called()

    def test_tampered_executable_is_rejected_before_execution(self):
        self.write_tree()
        marker = self.base / "unexpected-execution"
        malicious = f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
        (self.target / "scripts/shader_core.py").write_text(malicious, encoding="utf-8")
        self.assert_error("toolchain_hash_mismatch", toolchain.make_library, cache_dir=self.cache)
        self.assertFalse(marker.exists())
        self.urlopen.assert_not_called()

    def test_execution_uses_the_verified_bytes(self):
        skill = self.write_tree(self.base / "external-skill")
        original_verify = toolchain._verified_files

        def verify_then_change_disk(root, lock):
            verified = original_verify(root, lock)
            for name in ("shader_core.py", "shader_render.py"):
                (root / "scripts" / name).write_text(
                    "raise RuntimeError('Unverified bytes executed')\n", encoding="utf-8",
                )
            return verified

        with mock.patch.object(toolchain, "_verified_files", side_effect=verify_then_change_disk):
            library = toolchain.make_library(skill_root=skill, cache_dir=self.cache, offline=True)
        self.assertEqual(library.commit, self.source_commit)
        self.assertIs(library.render()["core_identity"], library.core_identity)
        self.urlopen.assert_not_called()

    def test_toolchain_source_snapshot_must_match_the_lock(self):
        name = "scripts/shader_core.py"
        self.files[name] = self.files[name].replace(
            self.source_commit.encode("ascii"), b"c" * 40,
        )
        self.lock["files"] = [git_record(path, data) for path, data in self.files.items()]
        self.write_lock()
        self.write_tree()
        self.assert_error("source_version_mismatch", toolchain.make_library, cache_dir=self.cache)
        self.urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
