#!/usr/bin/env python3
"""Integration gates for the portable shader Skill, using real pinned source.

Run with Python 3.10+ (no third-party test dependency):
  python test_shader_skill.py --skill-root PATH --source-root PATH -v

The suite deliberately separates source/host tests from GPU/visual evidence.
--require-compiler makes a missing glslangValidator a failing CI gate.
No test here claims a browser draw or pixel-level visual match.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock


PIN = "fbd8580b87b6b29578f3a4a0f9249128a7de64c9"
TREE = "c5659d514e4fe6a58d08ec1116bc4d35821884b5"
GEAR = "mechanical/02"
HOSTED = "sculpt/21"
JFA = "showcases/sdf2d/fn-121-jfaStep2D"
CONTACT_FIELD = "showcases/foliage/fn-226-foliageSampleContact"
TOOL_NAMES = {
    "shader_stats", "shader_search", "shader_inspect", "shader_export",
    "shader_build", "shader_validate", "shader_doctor",
    "shader_project_read", "shader_project_update", "shader_render",
}
MODERN_META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
    "io.modelcontextprotocol/clientInfo": {"name": "integration-test", "version": "1.0"},
}
SKILL_ROOT: Path
SOURCE_ROOT: Path
REQUIRE_COMPILER = False
core = None
upstream = None


def load_module(name, path):
    specification = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def blob_digest(data):
    # Independent expected Git blob identity; no Skill helper is called here.
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def tool_content(response):
    content = response["content"]
    if len(content) != 1 or content[0]["type"] != "text":
        raise AssertionError("Expected one JSON text result, not mixed stdout or binary output")
    return json.loads(content[0]["text"])


class ShaderIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.class_temporary = tempfile.TemporaryDirectory(prefix="shader-skill-tests-")
        cls.installation = Path(cls.class_temporary.name) / "isolated-install" / "koryao-shader-studio"
        shutil.copytree(SKILL_ROOT, cls.installation, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        cls.manifest = json.loads((SKILL_ROOT / "assets/source-files.json").read_text(encoding="utf-8"))
        cls.catalog = json.loads((SKILL_ROOT / "assets/catalog.json").read_text(encoding="utf-8"))
        cls.entries = {entry["id"]: entry for entry in cls.catalog["entries"]}
        cls.upstream_studies = upstream.catalog()

    @classmethod
    def tearDownClass(cls):
        cls.class_temporary.cleanup()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="shader-skill-case-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.workspace = self.root / "workspace"
        self.workspace.mkdir()
        self.cache = self.root / "cache"
        self.library = core.ShaderLibrary(source_root=SOURCE_ROOT, cache_dir=self.cache, offline=True)

    def assert_shader_error(self, code, function, *args, **kwargs):
        with self.assertRaises(core.ShaderError) as captured:
            function(*args, **kwargs)
        self.assertEqual(captured.exception.code, code)
        return captured.exception

    def environment(self):
        env = os.environ.copy()
        for variable in ("KORYAO_GLSL_SOURCE", "KORYAO_GLSL_CACHE"):
            env.pop(variable, None)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONUTF8"] = "1"
        return env

    def cli(self, *arguments, skill_root=None, source=True, env=None):
        package = skill_root or SKILL_ROOT
        command = [sys.executable, str(package / "scripts/shader_tool.py"),
                   "--cache-dir", str(self.cache), "--offline"]
        if source:
            command += ["--source-root", str(SOURCE_ROOT)]
        command += list(arguments)
        return subprocess.run(command, capture_output=True, timeout=45,
                              cwd=self.workspace, env=env or self.environment())

    def bridge(self, name, arguments=None, **run_options):
        call = json.dumps({"name": name, "arguments": arguments or {}}, ensure_ascii=False)
        command = [sys.executable, str(SKILL_ROOT / "scripts/mcp_server.py"),
                   "--source-root", str(SOURCE_ROOT), "--cache-dir", str(self.cache),
                   "--offline", "--workspace", str(self.workspace), "--call-json"]
        completed = subprocess.run(command, input=call, text=True, capture_output=True,
                                   timeout=45, env=self.environment(), **run_options)
        self.assertEqual(completed.stderr, "", completed.stderr)
        response = json.loads(completed.stdout)
        self.assertEqual(completed.returncode, 1 if response["isError"] else 0)
        return response, tool_content(response)

    def protocol(self, messages):
        command = [sys.executable, str(SKILL_ROOT / "scripts/mcp_server.py"),
                   "--source-root", str(SOURCE_ROOT), "--cache-dir", str(self.cache),
                   "--offline", "--workspace", str(self.workspace)]
        serialized = "\n".join(json.dumps(message, ensure_ascii=False) for message in messages) + "\n"
        completed = subprocess.run(command, input=serialized, text=True, capture_output=True,
                                   timeout=45, env=self.environment())
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stderr, "", completed.stderr)
        return [json.loads(line) for line in completed.stdout.splitlines()]

    def request(self, request_id, method, params=None, modern=False):
        params = dict(params or {})
        if modern:
            params["_meta"] = dict(MODERN_META)
        return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}

    def initialize(self, version):
        return self.request(1, "initialize", {
            "protocolVersion": version, "capabilities": {},
            "clientInfo": {"name": "integration-test", "version": "1.0"},
        })

    def test_01_catalogue_matches_pinned_inventory(self):
        statistics = self.library.stats()
        self.assertEqual(statistics["total"], 1000)
        self.assertEqual(statistics["families"], {"numbered": 653, "showcase": 347})
        self.assertEqual(statistics["source_commit"], PIN)
        self.assertEqual(statistics["source_tree"], TREE)
        self.assertEqual(len(self.entries), 1000, "duplicate IDs must not silently collapse")
        self.assertEqual(len({entry["source_path"] for entry in self.entries.values()}), 1000)
        self.assertEqual(Counter(entry.get("kind") for entry in self.entries.values()),
                         {"standalone": 556, "hosted": 97, None: 347})
        self.assertEqual(set(self.upstream_studies), {
            entry["id"] for entry in self.entries.values() if entry["family"] == "numbered"
        })

    def test_02_all_manifest_files_match_actual_source_bytes(self):
        self.assertEqual(len(self.manifest), 1175)
        for relative, record in self.manifest.items():
            with self.subTest(path=relative):
                expected = (SOURCE_ROOT / relative).read_bytes()
                self.assertEqual(len(expected), record["size"])
                self.assertEqual(blob_digest(expected), record["sha"])
                self.assertEqual(self.library.read_source(relative), expected)

    def test_03_all_1000_playable_exports_preserve_source_identity(self):
        for shader_id, entry in self.entries.items():
            with self.subTest(shader_id=shader_id):
                expected = (SOURCE_ROOT / entry["source_path"]).read_bytes()
                self.assertEqual(blob_digest(expected), entry["source_blob_sha"])
                self.assertEqual(self.library.source(shader_id), expected)
                if entry["family"] == "numbered":
                    upstream_source, _ = upstream.animated(self.upstream_studies, shader_id)
                    self.assertEqual(expected, upstream_source.encode("utf-8"))

    def test_04_all_653_library_outputs_match_original_assembly(self):
        # The expected source is produced by the reviewed original assembler,
        # not from the new manifest's own assembly recipe.
        hosted = 0
        for shader_id in self.upstream_studies:
            with self.subTest(shader_id=shader_id):
                expected, kind = upstream.assemble(self.upstream_studies, shader_id)
                actual = self.library.source(shader_id, library=True)
                self.assertEqual(actual, expected.encode("utf-8"))
                if self.entries[shader_id].get("kind") == "hosted":
                    hosted += 1
                    self.assertEqual(self.entries[shader_id]["library_recipe"]["kind"], kind)
        self.assertEqual(hosted, 97)

    def test_05_chinese_search_and_filters_find_real_materials(self):
        gears = self.library.search("齿轮", limit=5)
        self.assertEqual(gears["results"][0]["id"], GEAR)
        self.assertIn("gear", gears["results"][0]["title"].lower())
        glass = self.library.search("玻璃", limit=20)
        self.assertTrue(any(row["collection"] == "interfaces" for row in glass["results"]))
        hosted = self.library.search("体积光", kind="hosted", collection="volumes", limit=50)
        self.assertGreater(hosted["total_matches"], 0)
        self.assertTrue(all(row["collection"] == "volumes" for row in hosted["results"]))
        self.assertTrue(all(self.entries[row["id"]]["kind"] == "hosted" for row in hosted["results"]))
        self.assertIn("volumes/13", {row["id"] for row in self.library.search("极光", limit=10)["results"]})
        self.assertIn("fungi_marine/09", {row["id"] for row in self.library.search("虹彩", limit=10)["results"]})

    def test_06_inspect_returns_original_source_and_runtime_contract(self):
        result = self.library.inspect("interfaces/01", include_source=True)
        self.assertEqual(result["render_policy"], "camera_only")
        self.assertTrue(result["source_hash_verified"])
        self.assertEqual(result["source_commit"], PIN)
        self.assertEqual(result["source"].encode("utf-8"),
                         (SOURCE_ROOT / result["source_path"]).read_bytes())
        self.assertIn("uHasReceiver", result["declared_uniforms"])
        self.assertTrue(result["runtime_notes"])

    def test_07_cli_returns_raw_source_and_structured_errors(self):
        completed = self.cli("source", GEAR)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(completed.stderr, b"")
        self.assertEqual(completed.stdout, (SOURCE_ROOT / self.entries[GEAR]["source_path"]).read_bytes())
        invalid = self.cli("inspect", "not-a-shader")
        self.assertEqual(invalid.returncode, 1)
        self.assertEqual(json.loads(invalid.stdout)["error"]["code"], "unknown_shader")
        self.assertNotIn(b"Traceback", invalid.stderr)

    def test_08_export_keeps_bytes_licence_credit_and_honest_status(self):
        output = self.workspace / "gear"
        result = self.library.export(GEAR, output)
        self.assertEqual(result["status"], "exported")
        self.assertEqual((output / "main.frag").read_bytes(),
                         (SOURCE_ROOT / self.entries[GEAR]["source_path"]).read_bytes())
        for local_name, source_name in (("LICENSE.txt", "LICENSE"),
                                        ("THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md"),
                                        ("credit.md", "credit.md")):
            self.assertEqual((output / "upstream" / local_name).read_bytes(),
                             (SOURCE_ROOT / source_name).read_bytes())
        project = json.loads((output / "project.json").read_text())
        self.assertTrue(project["validation"]["source_hash_verified"])
        for name in ("shader_compile", "browser_render", "visual_review"):
            self.assertEqual(project["validation"][name], "not_run")

    def test_09_hosted_export_separates_playable_and_library(self):
        output = self.workspace / "hosted"
        self.library.export(HOSTED, output)
        self.assertEqual((output / "main.frag").read_bytes(),
                         upstream.animated(self.upstream_studies, HOSTED)[0].encode("utf-8"))
        self.assertEqual((output / "library.glsl").read_bytes(),
                         upstream.assemble(self.upstream_studies, HOSTED)[0].encode("utf-8"))
        self.assertNotEqual((output / "main.frag").read_bytes(), (output / "library.glsl").read_bytes())

    def test_10_jfa_export_retains_buffer_but_rejects_fake_single_pass(self):
        output = self.workspace / "jfa"
        result = self.library.export(JFA, output)
        self.assertEqual(result["render_policy"], "requires_multipass")
        project = json.loads((output / "project.json").read_text())
        self.assertEqual(len(project["dependencies"]), 1)
        for source_name, local_name in project["dependencies"].items():
            self.assertEqual((output / local_name).read_bytes(), (SOURCE_ROOT / source_name).read_bytes())
        self.assert_shader_error("unsupported_default_preview", self.library.build, output)
        self.assertFalse((output / "index.html").exists())

    def test_11_missing_contact_texture_is_explicitly_blocked(self):
        output = self.workspace / "missing-input"
        self.library.export(CONTACT_FIELD, output)
        error = self.assert_shader_error("unsupported_default_preview", self.library.build, output)
        self.assertEqual(error.details["render_policy"], "known_input_issue")
        self.assertFalse((output / "index.html").exists())

    def test_12_build_and_regeneration_keep_provenance_and_escape_html(self):
        output = self.workspace / "editable"
        original = (SOURCE_ROOT / self.entries[GEAR]["source_path"]).read_bytes()
        self.library.export(GEAR, output)
        initial = self.library.build(output)
        self.assertFalse(initial["modified_from_upstream"])
        self.assertEqual(initial["validation"]["browser_render"], "not_run")
        self.assertEqual(initial["validation"]["shader_compile"], "not_run")
        self.assertNotIn("__KORYAO_PAYLOAD_JSON__", (output / "index.html").read_text())
        injection = b"\n// </script><script>globalThis.__shader_injected__=1</script>\n"
        (output / "main.frag").write_bytes(original + injection)
        rebuilt = self.library.build(output)
        self.assertTrue(rebuilt["modified_from_upstream"])
        self.assertFalse(rebuilt["validation"]["source_hash_verified"])
        html = (output / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("</script><script>globalThis.__shader_injected__", html)
        self.assertIn("\\u003c/script>", html)
        self.assertEqual((SOURCE_ROOT / self.entries[GEAR]["source_path"]).read_bytes(), original)

    def test_13_export_refuses_nonempty_and_protected_destinations(self):
        output = self.workspace / "existing"
        output.mkdir()
        sentinel = output / "keep.txt"
        sentinel.write_text("user work", encoding="utf-8")
        self.assert_shader_error("output_not_empty", self.library.export, GEAR, output)
        self.assertEqual(sentinel.read_text(), "user work")
        for protected in (SKILL_ROOT / "test-must-not-create", SOURCE_ROOT / "test-must-not-create",
                          self.library.cache_dir / "test-must-not-create"):
            with self.subTest(path=protected):
                self.assert_shader_error("protected_output", self.library.export, GEAR, protected)
                self.assertFalse(protected.exists())

    def test_14_build_refuses_unrelated_html_and_external_fragment(self):
        output = self.workspace / "protected-build"
        self.library.export(GEAR, output)
        target = output / "index.html"
        target.write_text("<h1>User-authored page</h1>", encoding="utf-8")
        self.assert_shader_error("existing_html", self.library.build, output)
        self.assertEqual(target.read_text(), "<h1>User-authored page</h1>")
        target.unlink()
        fragment = output / "main.frag"
        outside = self.root / "outside.frag"
        outside.write_bytes(fragment.read_bytes())
        fragment.unlink()
        fragment.symlink_to(outside)
        self.assert_shader_error("invalid_fragment", self.library.build, output)
        self.assertFalse(target.exists())

    def test_15_project_metadata_cannot_escape_via_symlink(self):
        output = self.workspace / "metadata-boundary"
        self.library.export(GEAR, output)
        metadata = output / "project.json"
        outside = self.root / "external-project.json"
        outside.write_bytes(metadata.read_bytes())
        before = outside.read_bytes()
        metadata.unlink()
        metadata.symlink_to(outside)
        self.assert_shader_error("invalid_project", self.library.build, output)
        self.assertEqual(outside.read_bytes(), before)
        self.assertFalse((output / "index.html").exists())

    def test_16_non_object_project_metadata_has_structured_error(self):
        output = self.workspace / "invalid-metadata"
        self.library.export(GEAR, output)
        (output / "project.json").write_text("[]", encoding="utf-8")
        completed = self.cli("build", str(output))
        self.assertEqual(completed.returncode, 1)
        self.assertNotIn(b"Traceback", completed.stderr)
        self.assertEqual(json.loads(completed.stdout)["error"]["code"], "invalid_project")

    def test_17_corrupt_source_is_not_substituted_or_silently_accepted(self):
        incomplete = self.root / "corrupt-checkout"
        path = self.entries[GEAR]["source_path"]
        expected = (SOURCE_ROOT / path).read_bytes()
        changed = bytes([expected[0] ^ 1]) + expected[1:]
        target = incomplete / path
        target.parent.mkdir(parents=True)
        target.write_bytes(changed)
        library = core.ShaderLibrary(source_root=incomplete, cache_dir=self.cache, offline=True)
        self.assert_shader_error("source_hash_mismatch", library.source, GEAR)
        self.assertEqual(target.read_bytes(), changed)

    def test_18_source_path_and_symlink_escape_are_rejected(self):
        for path in ("../credit.md", "/etc/passwd", "unknown.glsl"):
            with self.subTest(path=path):
                self.assert_shader_error("unknown_source_path", self.library.read_source, path)
        incomplete = self.root / "symlink-checkout"
        relative = self.entries[GEAR]["source_path"]
        target = incomplete / relative
        target.parent.mkdir(parents=True)
        target.symlink_to(SOURCE_ROOT / relative)
        library = core.ShaderLibrary(source_root=incomplete, cache_dir=self.cache, offline=True)
        self.assert_shader_error("source_path_escape", library.source, GEAR)

    def test_19_standalone_install_offline_cache_is_verified(self):
        first = self.cli("source", GEAR, skill_root=self.installation, source=False)
        self.assertEqual(first.returncode, 1)
        self.assertEqual(json.loads(first.stdout)["error"]["code"], "offline_cache_miss")
        entry = self.entries[GEAR]
        expected = (SOURCE_ROOT / entry["source_path"]).read_bytes()
        cached = self.cache / PIN / "objects" / entry["source_blob_sha"]
        cached.parent.mkdir(parents=True)
        cached.write_bytes(expected)
        second = self.cli("source", GEAR, skill_root=self.installation, source=False)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout, expected)
        cached.write_bytes(bytes([expected[0] ^ 1]) + expected[1:])
        third = self.cli("source", GEAR, skill_root=self.installation, source=False)
        self.assertEqual(third.returncode, 1)
        self.assertEqual(json.loads(third.stdout)["error"]["code"], "source_hash_mismatch")

    def test_20_standalone_cache_symlinks_are_rejected(self):
        entry = self.entries[GEAR]
        cached = self.cache / PIN / "objects" / entry["source_blob_sha"]
        cached.parent.mkdir(parents=True)
        cached.symlink_to(SOURCE_ROOT / entry["source_path"])
        result = self.cli("source", GEAR, skill_root=self.installation, source=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["error"]["code"], "cache_symlink")

    def test_21_missing_compiler_reports_not_run_and_exit_two(self):
        fragment = self.workspace / "valid.frag"
        fragment.write_text("#version 300 es\nprecision highp float;\nout vec4 color;\nvoid main(){color=vec4(1.);}\n")
        environment = self.environment()
        environment["PATH"] = ""
        completed = self.cli("validate", str(fragment), env=environment)
        self.assertEqual(completed.returncode, 2)
        result = json.loads(completed.stdout)
        self.assertEqual(result["status"], "not_run")
        self.assertEqual(result["compiler"], "glslangValidator_missing")
        self.assertEqual(result["visual_review"], "not_run")

    def test_22_structural_validation_ignores_comments_and_detects_includes(self):
        fragment = self.workspace / "bad.frag"
        fragment.write_text("// #version 300 es\n/* void main(){} */\n", encoding="utf-8")
        first = self.library.validate(fragment)
        self.assertEqual(first["status"], "failed")
        self.assertFalse(first["checks"]["glsl_es_300"])
        self.assertFalse(first["checks"]["main_entry"])
        fragment.write_text('#version 300 es\n#include "missing.glsl"\nvoid main(){}\n', encoding="utf-8")
        second = self.library.validate(fragment)
        self.assertEqual(second["status"], "failed")
        self.assertFalse(second["checks"]["no_unresolved_includes"])

    def test_23_real_glslang_compile_and_compiler_failure(self):
        if not shutil.which("glslangValidator"):
            if REQUIRE_COMPILER:
                self.fail("--require-compiler was set but glslangValidator is missing")
            self.skipTest("glslangValidator is absent; no compile pass is claimed")
        valid = self.workspace / "valid.frag"
        valid.write_text("#version 300 es\nprecision highp float;\nout vec4 color;\nvoid main(){color=vec4(1.);}\n")
        passed = self.cli("validate", str(valid))
        self.assertEqual(passed.returncode, 0, passed.stdout.decode())
        self.assertEqual(json.loads(passed.stdout)["status"], "passed")
        self.assertEqual(json.loads(passed.stdout)["browser_render"], "not_run")
        valid.write_text("#version 300 es\nprecision highp float;\nout vec4 color;\nvoid main(){color=unknown_variable;}\n")
        failed = self.cli("validate", str(valid))
        self.assertEqual(failed.returncode, 1)
        self.assertEqual(json.loads(failed.stdout)["status"], "failed")

    def test_24_function_schemas_are_available_without_initializing_sources(self):
        command = [sys.executable, str(SKILL_ROOT / "scripts/mcp_server.py"),
                   "--source-root", str(self.root / "does-not-exist"), "--tools-json"]
        completed = subprocess.run(command, text=True, capture_output=True, timeout=20,
                                   env=self.environment())
        self.assertEqual(completed.returncode, 0, completed.stderr)
        functions = json.loads(completed.stdout)
        self.assertEqual({row["function"]["name"] for row in functions}, TOOL_NAMES)
        self.assertEqual(len(functions), 10)
        for row in functions:
            self.assertEqual(row["type"], "function")
            self.assertFalse(row["function"]["parameters"]["additionalProperties"])

    def test_25_function_bridge_runs_search_export_build_with_real_core(self):
        response, found = self.bridge("shader_search", {"query": "齿轮", "limit": 1})
        self.assertFalse(response["isError"])
        self.assertEqual(found["results"][0]["id"], GEAR)
        response, exported = self.bridge("shader_export", {"shader_id": GEAR, "output_dir": "tool-project"})
        self.assertFalse(response["isError"])
        output = self.workspace / "tool-project"
        self.assertEqual(Path(exported["project_dir"]), output)
        self.assertEqual((output / "main.frag").read_bytes(),
                         (SOURCE_ROOT / self.entries[GEAR]["source_path"]).read_bytes())
        response, built = self.bridge("shader_build", {"project_dir": "tool-project"})
        self.assertFalse(response["isError"])
        self.assertTrue(Path(built["html"]).is_file())
        self.assertEqual(built["validation"]["browser_render"], "not_run")

    def test_26_function_bridge_rejects_model_config_injection_and_bad_types(self):
        for arguments in ({"query": "gear", "limit": True},
                          {"query": "gear", "limit": 51},
                          {"query": "gear", "source_root": str(self.root)},
                          {"query": ""}):
            with self.subTest(arguments=arguments):
                response, result = self.bridge("shader_search", arguments)
                self.assertTrue(response["isError"])
                self.assertEqual(result["error"]["code"], "INVALID_ARGUMENTS")

    def test_27_function_bridge_enforces_workspace_including_symlinks(self):
        outside = self.root / "outside"
        outside.mkdir()
        (self.workspace / "link").symlink_to(outside, target_is_directory=True)
        for destination in ("../outside/new-project", str(outside / "absolute"), "link/indirect"):
            with self.subTest(destination=destination):
                response, result = self.bridge("shader_export", {"shader_id": GEAR, "output_dir": destination})
                self.assertTrue(response["isError"])
                self.assertEqual(result["error"]["code"], "PATH_OUTSIDE_WORKSPACE")
        self.assertEqual(list(outside.iterdir()), [])

    def test_28_modern_mcp_discovery_and_tools_use_real_core(self):
        responses = self.protocol([
            self.request("discover", "server/discover", modern=True),
            self.request("list", "tools/list", modern=True),
            self.request("inspect", "tools/call", {"name": "shader_inspect", "arguments": {
                "shader_id": GEAR, "include_source": True}}, modern=True),
        ])
        self.assertEqual(len(responses), 3)
        by_id = {response["id"]: response["result"] for response in responses}
        self.assertEqual(by_id["discover"]["capabilities"], {"tools": {}})
        self.assertIn("2026-07-28", by_id["discover"]["supportedVersions"])
        self.assertEqual({tool["name"] for tool in by_id["list"]["tools"]}, TOOL_NAMES)
        for result in by_id.values():
            self.assertEqual(result["resultType"], "complete")
        inspected = tool_content(by_id["inspect"])
        self.assertTrue(inspected["source_hash_verified"])
        self.assertEqual(inspected["source"].encode("utf-8"),
                         (SOURCE_ROOT / self.entries[GEAR]["source_path"]).read_bytes())

    def test_29_modern_mcp_rejects_missing_or_unknown_versions(self):
        missing = self.request("missing", "tools/list")
        unsupported = self.request("unsupported", "tools/list", modern=True)
        unsupported["params"]["_meta"]["io.modelcontextprotocol/protocolVersion"] = "2099-01-01"
        responses = self.protocol([missing, unsupported])
        by_id = {response["id"]: response["error"] for response in responses}
        self.assertEqual(by_id["missing"]["code"], -32602)
        self.assertEqual(by_id["unsupported"]["code"], -32022)
        self.assertEqual(by_id["unsupported"]["data"]["requested"], "2099-01-01")

    def test_30_legacy_november_handshake_and_tool_errors(self):
        responses = self.protocol([
            self.initialize("2025-11-25"),
            self.request(2, "tools/list"),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            self.request(3, "tools/list"),
            self.request(4, "tools/call", {"name": "shader_stats", "arguments": {}}),
            self.request(5, "tools/call", {"name": "shader_search", "arguments": {"query": "gear", "limit": True}}),
        ])
        self.assertEqual(len(responses), 5)
        by_id = {response["id"]: response for response in responses}
        self.assertEqual(by_id[1]["result"]["protocolVersion"], "2025-11-25")
        self.assertEqual(by_id[2]["error"]["code"], -32600)
        self.assertEqual({tool["name"] for tool in by_id[3]["result"]["tools"]}, TOOL_NAMES)
        self.assertEqual(tool_content(by_id[4]["result"])["total"], 1000)
        self.assertTrue(by_id[5]["result"]["isError"])

    def test_31_legacy_march_batch_calls_and_notifications(self):
        responses = self.protocol([
            self.initialize("2025-03-26"),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            [self.request(2, "tools/call", {"name": "shader_stats", "arguments": {}}),
             {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 999}},
             self.request(3, "tools/call", {"name": "shader_search", "arguments": {"query": "gear", "limit": True}}),
             self.request(4, "ping")],
        ])
        self.assertEqual(len(responses), 2)
        self.assertEqual(responses[0]["result"]["protocolVersion"], "2025-03-26")
        by_id = {response["id"]: response for response in responses[1]}
        self.assertEqual(set(by_id), {2, 3, 4})
        self.assertEqual(tool_content(by_id[2]["result"])["total"], 1000)
        self.assertEqual(by_id[3]["error"]["code"], -32602)
        self.assertEqual(by_id[4]["result"], {})

    def test_32_notification_cannot_trigger_export_side_effect(self):
        notification = self.request("unused", "tools/call", {"name": "shader_export", "arguments": {
            "shader_id": GEAR, "output_dir": "must-not-be-created"}}, modern=True)
        notification.pop("id")
        responses = self.protocol([notification, self.request("stats", "tools/call", {
            "name": "shader_stats", "arguments": {}}, modern=True)])
        self.assertEqual(len(responses), 1)
        self.assertEqual(responses[0]["id"], "stats")
        self.assertFalse((self.workspace / "must-not-be-created").exists())

    def test_33_project_read_identifies_current_bytes_and_unverified_state(self):
        output = self.workspace / "readable"
        self.library.export(GEAR, output)
        original = (output / "main.frag").read_bytes()
        result = self.library.project_read(output)
        self.assertEqual(result["status"], "read")
        self.assertEqual(result["fragment_source"].encode("utf-8"), original)
        self.assertEqual(result["source_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(result["current_fragment_sha256"], result["source_sha256"])
        self.assertEqual(result["metadata"], json.loads((output / "project.json").read_text()))
        self.assertEqual(result["metadata"]["source_commit"], PIN)
        self.assertEqual(result["revision"], 0)
        self.assertFalse(result["modified_from_upstream"])
        self.assertTrue(result["html_stale"])
        self.assertTrue(result["build_needed"])
        for key in ("shader_compile", "browser_render", "visual_review"):
            self.assertEqual(result["validation"][key], "not_run")

    def test_34_project_update_snapshots_previous_bytes_and_preserves_credit(self):
        output = self.workspace / "editable-project"
        self.library.export(HOSTED, output)
        before = self.library.project_read(output)
        old_fragment = (output / "main.frag").read_bytes()
        old_metadata = (output / "project.json").read_bytes()
        attribution = {str(path.relative_to(output)): path.read_bytes()
                       for path in (output / "upstream").iterdir() if path.is_file()}
        library_bytes = (output / "library.glsl").read_bytes()
        adapted = before["fragment_source"] + "\n// Local project adaptation — source snapshot stays fixed.\n"
        updated = self.library.project_update(output, before["source_sha256"], fragment_source=adapted)
        self.assertEqual(updated["status"], "updated")
        self.assertEqual(updated["previous_sha256"], before["source_sha256"])
        self.assertEqual(updated["source_sha256"], hashlib.sha256(adapted.encode()).hexdigest())
        self.assertEqual(updated["revision"], before["revision"] + 1)
        snapshot = Path(updated["snapshot_dir"])
        self.assertTrue(snapshot.is_relative_to(output))
        self.assertEqual((snapshot / "main.frag").read_bytes(), old_fragment)
        self.assertEqual((snapshot / "project.json").read_bytes(), old_metadata)
        self.assertEqual((output / "main.frag").read_text(), adapted)
        self.assertEqual((output / "library.glsl").read_bytes(), library_bytes)
        for relative, content in attribution.items():
            self.assertEqual((output / relative).read_bytes(), content)
        metadata = json.loads((output / "project.json").read_text())
        self.assertEqual(metadata["source_commit"], PIN)
        for key in ("id", "source_commit", "upstream_blob_sha", "source_url", "backup_repository",
                    "render_policy", "dependencies", "library_kind"):
            self.assertEqual(metadata[key], before["metadata"][key])
        self.assertTrue(updated["modified_from_upstream"])
        self.assertTrue(updated["html_stale"])
        self.assertTrue(updated["build_needed"])
        for key in ("shader_compile", "browser_render", "visual_review"):
            self.assertEqual(updated["validation"][key], "not_run")
        self.assertEqual((SOURCE_ROOT / self.entries[HOSTED]["source_path"]).read_bytes(), old_fragment)

    def test_35_stale_source_hash_cannot_overwrite_new_work_or_add_a_snapshot(self):
        output = self.workspace / "conflict"
        self.library.export(GEAR, output)
        first = self.library.project_read(output)
        self.library.project_update(output, first["source_sha256"],
                                    fragment_source=first["fragment_source"] + "\n// Newer local edit.\n")
        before = {str(path.relative_to(output)): path.read_bytes()
                  for path in output.rglob("*") if path.is_file()}
        self.assert_shader_error("stale_project_hash", self.library.project_update,
                                 output, first["source_sha256"], fragment_source=first["fragment_source"])
        self.assertEqual({str(path.relative_to(output)): path.read_bytes()
                          for path in output.rglob("*") if path.is_file()}, before)

    def test_36_project_settings_survive_build_and_support_explicit_patch_semantics(self):
        output = self.workspace / "persistent-settings"
        self.library.export(GEAR, output)
        first = self.library.project_read(output)
        settings = {"width": 80, "height": 45, "time": 4.0,
                    "uniforms": {"uLocalGain": 0.72, "uLocalColor": [0.3, 0.5, 0.8], "uLocalFlag": True}}
        updated = self.library.project_update(output, first["source_sha256"], settings=settings)
        self.assertEqual(updated["source_sha256"], first["source_sha256"])
        self.assertFalse(updated["modified_from_upstream"])
        self.assertEqual(updated["settings"], settings)
        self.library.build(output)
        html = (output / "index.html").read_text(encoding="utf-8")
        embedded = re.search(r'<script[^>]*id="shader-payload"[^>]*>(.*?)</script>', html, re.S)
        self.assertIsNotNone(embedded, "Viewer must carry the exact project payload")
        payload = json.loads(embedded.group(1))
        self.assertEqual(payload["settings"], settings)
        self.assertEqual(payload["source_sha256"], first["source_sha256"])
        self.assertEqual(payload["fragment"], first["fragment_source"])
        built = self.library.project_read(output)
        self.assertFalse(built["html_stale"])
        self.assertFalse(built["build_needed"])
        self.assertEqual(built["settings"], settings)
        patched = self.library.project_update(output, first["source_sha256"], settings={"time": 1.5, "uniforms": {}})
        self.assertEqual(patched["settings"], {"width": 80, "height": 45, "time": 1.5, "uniforms": {}})
        self.assertTrue(patched["build_needed"])
        self.assertEqual((output / "main.frag").read_bytes(), first["fragment_source"].encode())

    def test_37_invalid_settings_and_runtime_uniform_overrides_leave_project_unchanged(self):
        output = self.workspace / "reject-settings"
        self.library.export(GEAR, output)
        first = self.library.project_read(output)
        before = {str(path.relative_to(output)): path.read_bytes()
                  for path in output.rglob("*") if path.is_file()}
        invalid = [
            {"width": 64}, {"width": True, "height": 64}, {"width": 64, "height": 4097},
            {"time": float("inf")}, {"time": float("nan")}, {"time": True}, {"time": -0.1},
            {"unknown": 1}, {"uniforms": {"invalid-name": 0.5}},
            {"uniforms": {"uLocal": [True, False]}}, {"uniforms": {"uLocal": [float("nan")]}},
            {"uniforms": {"uLocal": list(range(17))}},
            {"uniforms": {"uLocal": {"value": 1}}},
        ]
        for settings in invalid:
            with self.subTest(settings=settings):
                self.assert_shader_error("invalid_settings", self.library.project_update,
                                         output, first["source_sha256"], settings=settings)
        for name in ("uResolution", "iTime", "iFrame", "iChannel0", "uHasReceiver", "uReceiver"):
            with self.subTest(reserved_uniform=name):
                self.assert_shader_error("reserved_uniform", self.library.project_update,
                                         output, first["source_sha256"], settings={"uniforms": {name: 1}})
        self.assertEqual({str(path.relative_to(output)): path.read_bytes()
                          for path in output.rglob("*") if path.is_file()}, before)

    def test_38_project_edit_boundaries_reject_symlinks_without_touching_targets(self):
        for item in ("main.frag", "project.json", "root", "parent", "history"):
            with self.subTest(item=item):
                output = self.workspace / ("boundary-" + item.replace(".", "-"))
                self.library.export(GEAR, output)
                read = self.library.project_read(output)
                outside = self.root / ("outside-" + item.replace(".", "-"))
                project_argument = output
                if item in {"main.frag", "project.json"}:
                    local = output / item
                    outside.write_bytes(local.read_bytes())
                    expected = outside.read_bytes()
                    local.unlink()
                    local.symlink_to(outside)
                elif item == "root":
                    project_argument = self.workspace / "project-link"
                    project_argument.symlink_to(output, target_is_directory=True)
                    outside.mkdir()
                    expected = None
                elif item == "parent":
                    link = self.root / "workspace-link"
                    link.symlink_to(self.workspace, target_is_directory=True)
                    project_argument = link / output.name
                    outside.mkdir()
                    expected = None
                else:
                    outside.mkdir()
                    (output / ".koryao-history").symlink_to(outside, target_is_directory=True)
                    expected = None
                with self.assertRaises(core.ShaderError) as captured:
                    self.library.project_update(project_argument, read["source_sha256"],
                                                fragment_source=read["fragment_source"] + "\n// Attempted edit.\n")
                self.assertIn(captured.exception.code, {"invalid_project", "invalid_fragment", "project_symlink", "unsafe_history"})
                if item in {"main.frag", "project.json", "root", "parent"}:
                    with self.assertRaises(core.ShaderError):
                        self.library.project_read(project_argument)
                if expected is not None:
                    self.assertEqual(outside.read_bytes(), expected)
                else:
                    self.assertEqual(list(outside.iterdir()), [])

    def test_39_version_one_projects_remain_readable_editable_and_buildable(self):
        output = self.workspace / "legacy-project"
        self.library.export(GEAR, output)
        metadata = json.loads((output / "project.json").read_text())
        metadata["generator"] = "koryao-shader-studio/1.0.0"
        for key in ("revision", "settings", "html_stale", "build_needed", "built_fragment_sha256", "built_revision"):
            metadata.pop(key, None)
        (output / "project.json").write_text(json.dumps(metadata), encoding="utf-8")
        old = self.library.project_read(output)
        self.assertEqual(old["revision"], 0)
        self.assertEqual(old["source_sha256"], hashlib.sha256((output / "main.frag").read_bytes()).hexdigest())
        updated = self.library.project_update(output, old["source_sha256"], settings={"width": 64, "height": 48})
        self.assertEqual(updated["revision"], 1)
        built = self.library.build(output)
        self.assertTrue(Path(built["html"]).is_file())
        self.assertEqual(self.library.project_read(output)["effective_settings"]["width"], 64)

    def test_40_function_only_host_can_read_edit_and_build_without_a_file_tool(self):
        response, _ = self.bridge("shader_export", {"shader_id": GEAR, "output_dir": "function-edit"})
        self.assertFalse(response["isError"])
        response, old = self.bridge("shader_project_read", {"project_dir": "function-edit"})
        self.assertFalse(response["isError"])
        adapted = old["fragment_source"] + "\n// Edit made through function tools only.\n"
        response, updated = self.bridge("shader_project_update", {
            "project_dir": "function-edit", "expected_sha256": old["source_sha256"],
            "fragment_source": adapted, "settings": {"width": 64, "height": 48, "time": 1.2}})
        self.assertFalse(response["isError"], updated)
        self.assertEqual(updated["source_sha256"], hashlib.sha256(adapted.encode()).hexdigest())
        response, new = self.bridge("shader_project_read", {"project_dir": "function-edit"})
        self.assertFalse(response["isError"])
        self.assertEqual(new["fragment_source"], adapted)
        response, built = self.bridge("shader_build", {"project_dir": "function-edit"})
        self.assertFalse(response["isError"])
        self.assertTrue(Path(built["html"]).is_file())
        response, stale = self.bridge("shader_project_update", {
            "project_dir": "function-edit", "expected_sha256": old["source_sha256"],
            "fragment_source": old["fragment_source"]})
        self.assertTrue(response["isError"])
        self.assertEqual(stale["error"]["code"], "stale_project_hash")

    def test_41_modern_mcp_project_tools_operate_through_the_same_checked_core(self):
        output = self.workspace / "mcp-edit"
        self.library.export(GEAR, output)
        original = (output / "main.frag").read_bytes()
        changed = original.decode() + "\n// MCP edit.\n"
        responses = self.protocol([
            self.request("read", "tools/call", {"name": "shader_project_read", "arguments": {
                "project_dir": "mcp-edit"}}, modern=True),
            self.request("update", "tools/call", {"name": "shader_project_update", "arguments": {
                "project_dir": "mcp-edit", "expected_sha256": hashlib.sha256(original).hexdigest(),
                "fragment_source": changed, "settings": {"width": 64, "height": 48}}}, modern=True),
            self.request("build", "tools/call", {"name": "shader_build", "arguments": {
                "project_dir": "mcp-edit"}}, modern=True),
        ])
        by_id = {response["id"]: response["result"] for response in responses}
        self.assertEqual(set(by_id), {"read", "update", "build"})
        for result in by_id.values():
            self.assertFalse(result["isError"])
            self.assertEqual(result["resultType"], "complete")
        self.assertEqual(tool_content(by_id["read"])["fragment_source"].encode(), original)
        self.assertEqual(tool_content(by_id["update"])["source_sha256"], hashlib.sha256(changed.encode()).hexdigest())
        self.assertTrue(Path(tool_content(by_id["build"])["html"]).is_file())

    def test_42_new_function_schemas_reject_nested_bad_types_and_unknown_properties(self):
        cases = [
            ("shader_project_update", {"project_dir": "unused", "expected_sha256": "0" * 64,
                                       "settings": {"width": True, "height": 64}}),
            ("shader_project_update", {"project_dir": "unused", "expected_sha256": "0" * 64,
                                       "settings": {"time": True}}),
            ("shader_project_update", {"project_dir": "unused", "expected_sha256": "0" * 64,
                                       "settings": {"external_input_url": "https://invalid.example"}}),
            ("shader_project_update", {"project_dir": "unused", "expected_sha256": "0" * 64,
                                       "settings": {"uniforms": {"uLocal": [True, False]}}}),
            ("shader_project_update", {"project_dir": "unused", "expected_sha256": "not-a-sha256",
                                       "fragment_source": "void main(){}"}),
            ("shader_project_read", {"project_dir": "unused", "source_root": str(self.root)}),
            ("shader_render", {"project_dir": "unused", "output_dir": "unused-out", "time": True}),
            ("shader_render", {"project_dir": "unused", "output_dir": "unused-out", "timeout": 301}),
        ]
        for name, arguments in cases:
            with self.subTest(tool=name, arguments=arguments):
                response, result = self.bridge(name, arguments)
                self.assertTrue(response["isError"])
                self.assertEqual(result["error"]["code"], "INVALID_ARGUMENTS")
        self.assertFalse((self.workspace / "unused").exists())
        self.assertFalse((self.workspace / "unused-out").exists())

    def test_43_new_project_and_render_tools_enforce_workspace_paths_before_execution(self):
        outside = self.root / "outside-new-tools"
        outside.mkdir()
        (self.workspace / "external-link").symlink_to(outside, target_is_directory=True)
        for outside_path in (str(outside / "absolute"), "../outside-new-tools/relative", "external-link/indirect"):
            for name, arguments in (
                ("shader_project_read", {"project_dir": outside_path}),
                ("shader_project_update", {"project_dir": outside_path, "expected_sha256": "0" * 64,
                                           "fragment_source": "void main(){}"}),
                ("shader_render", {"project_dir": "unused-project", "output_dir": outside_path}),
            ):
                with self.subTest(tool=name, path=outside_path):
                    response, result = self.bridge(name, arguments)
                    self.assertTrue(response["isError"])
                    self.assertEqual(result["error"]["code"], "PATH_OUTSIDE_WORKSPACE")
        self.assertEqual(list(outside.iterdir()), [])

    def test_44_cli_reads_then_updates_from_files_and_builds_the_result(self):
        output = self.workspace / "cli-edit"
        self.library.export(GEAR, output)
        completed = self.cli("project-read", str(output))
        self.assertEqual(completed.returncode, 0, completed.stderr)
        old = json.loads(completed.stdout)
        source_file = self.workspace / "edited.frag"
        source_file.write_text(old["fragment_source"] + "\n// Source supplied through CLI file argument.\n", encoding="utf-8")
        settings_file = self.workspace / "settings.json"
        settings_file.write_text(json.dumps({"width": 64, "height": 48, "time": 1.2}), encoding="utf-8")
        completed = self.cli("project-update", str(output), "--expected-sha256", old["source_sha256"],
                             "--source-file", str(source_file), "--settings-file", str(settings_file))
        self.assertEqual(completed.returncode, 0, completed.stdout.decode())
        updated = json.loads(completed.stdout)
        self.assertEqual(updated["source_sha256"], hashlib.sha256(source_file.read_bytes()).hexdigest())
        self.assertEqual((output / "main.frag").read_bytes(), source_file.read_bytes())
        completed = self.cli("build", str(output))
        self.assertEqual(completed.returncode, 0, completed.stdout.decode())
        self.assertTrue(Path(json.loads(completed.stdout)["html"]).is_file())

    def test_45_metadata_write_failure_restores_previous_source_and_keeps_snapshot(self):
        output = self.workspace / "recoverable-edit"
        self.library.export(GEAR, output)
        original = self.library.project_read(output)
        previous_fragment = (output / "main.frag").read_bytes()
        previous_metadata = (output / "project.json").read_bytes()
        atomic_write = core._write_atomic
        fault = {"raised": False}

        def fail_metadata_once(path, data):
            if Path(path) == output / "project.json" and not fault["raised"]:
                fault["raised"] = True
                raise OSError("Simulated one-shot metadata storage failure")
            return atomic_write(path, data)

        with mock.patch.object(core, "_write_atomic", side_effect=fail_metadata_once):
            self.assert_shader_error("project_update_failed", self.library.project_update,
                                     output, original["source_sha256"],
                                     fragment_source=original["fragment_source"] + "\n// Must roll back with failed metadata.\n")
        self.assertTrue(fault["raised"], "The storage fault was not exercised")
        self.assertEqual((output / "main.frag").read_bytes(), previous_fragment)
        self.assertEqual((output / "project.json").read_bytes(), previous_metadata)
        snapshots = list((output / ".koryao-history").iterdir())
        self.assertEqual(len(snapshots), 1)
        self.assertEqual((snapshots[0] / "main.frag").read_bytes(), previous_fragment)
        self.assertEqual((snapshots[0] / "project.json").read_bytes(), previous_metadata)
        self.assertFalse((output / ".koryao-project.lock").exists())


def main():
    global SKILL_ROOT, SOURCE_ROOT, REQUIRE_COMPILER, core, upstream
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skill-root", default=os.environ.get("KORYAO_SKILL_ROOT"))
    parser.add_argument("--source-root", default=os.environ.get("KORYAO_GLSL_SOURCE"))
    parser.add_argument("--require-compiler", action="store_true")
    arguments, unittest_arguments = parser.parse_known_args()
    if not arguments.skill_root or not arguments.source_root:
        parser.error("--skill-root and --source-root (or corresponding KORYAO environment variables) are required")
    SKILL_ROOT = Path(arguments.skill_root).expanduser().resolve(strict=True)
    SOURCE_ROOT = Path(arguments.source_root).expanduser().resolve(strict=True)
    REQUIRE_COMPILER = arguments.require_compiler
    sys.dont_write_bytecode = True
    core = load_module("shader_core_integration", SKILL_ROOT / "scripts/shader_core.py")
    upstream = load_module("upstream_studies_integration", SOURCE_ROOT / "tools/studies.py")
    unittest.main(argv=[sys.argv[0], *unittest_arguments])


if __name__ == "__main__":
    main()
