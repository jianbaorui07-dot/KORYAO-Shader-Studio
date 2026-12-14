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
import shutil
import subprocess
import sys
import tempfile
import unittest


PIN = "fbd8580b87b6b29578f3a4a0f9249128a7de64c9"
TREE = "c5659d514e4fe6a58d08ec1116bc4d35821884b5"
GEAR = "mechanical/02"
HOSTED = "sculpt/21"
JFA = "showcases/sdf2d/fn-121-jfaStep2D"
CONTACT_FIELD = "showcases/foliage/fn-226-foliageSampleContact"
TOOL_NAMES = {
    "shader_stats", "shader_search", "shader_inspect", "shader_export",
    "shader_build", "shader_validate", "shader_doctor",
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
        self.assertEqual(len(functions), 7)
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
