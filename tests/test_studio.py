"""Behavior tests for templates, publication safety and honest delivery status.

The fake backend writes invented fixtures only. Real pinned-source and browser
checks are separate from these deterministic, offline tests.
"""
import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tools import studio


class FakeLibrary:
    fragment = b"#version 300 es\nprecision highp float;\nout vec4 color;\nvoid main(){color=vec4(0.25,0.5,0.75,1.0);}\n"

    def __init__(self, policy="single_pass", failure=None, on_build=None):
        self.policy = policy
        self.failure = failure
        self.on_build = on_build
        self.exports = 0

    def _output_path(self, value):
        return Path(value).resolve()

    def inspect(self, identifier):
        return {"id": identifier, "render_policy": self.policy}

    def export(self, identifier, destination):
        self.exports += 1
        target = Path(destination)
        target.mkdir(parents=True, exist_ok=True)
        (target / "main.frag").write_bytes(self.fragment)
        if self.failure == "export":
            raise studio.StudioError("fixture_export_failure", "Synthetic export failed")
        (target / "upstream").mkdir()
        for name in ("LICENSE.txt", "THIRD_PARTY_NOTICES.md", "credit.md"):
            (target / "upstream" / name).write_text("Invented test attribution\n", encoding="utf-8")
        project = {
            "id": identifier, "source_commit": "a" * 40,
            "source_url": "https://example.invalid/synthetic-source",
            "render_policy": self.policy,
            "validation": {"source_hash_verified": True, "shader_compile": "not_run", "browser_render": "not_run", "visual_review": "not_run"},
        }
        (target / "project.json").write_text(json.dumps(project), encoding="utf-8")
        return {"status": "exported"}

    def build(self, destination):
        target = Path(destination)
        if self.failure == "build":
            raise studio.StudioError("fixture_build_failure", "Synthetic build failed")
        if self.on_build:
            self.on_build()
        (target / "index.html").write_text("<!doctype html><title>Synthetic preview</title>", encoding="utf-8")
        project = json.loads((target / "project.json").read_text(encoding="utf-8"))
        project["validation"] = {
            "source_hash_verified": (target / "main.frag").read_bytes() == self.fragment,
            "shader_compile": "not_run", "browser_render": "not_run", "visual_review": "not_run",
        }
        (target / "project.json").write_text(json.dumps(project), encoding="utf-8")
        return {"status": "built", "validation": project["validation"]}

    def validate(self, path):
        return {"status": "not_run", "compiler": "glslangValidator_missing", "visual_review": "not_run"}


class StudioTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.parent = Path(directory.name)
        self.output = self.parent / "project"

    def run_cli(self, arguments, backend=None):
        stream = io.StringIO()
        with mock.patch.object(studio, "make_library", return_value=backend or FakeLibrary()), contextlib.redirect_stdout(stream):
            code = studio.main(arguments)
        return code, json.loads(stream.getvalue())

    def test_discovery_and_planning_do_not_load_or_install_tools(self):
        with mock.patch.object(studio, "make_library", side_effect=AssertionError("backend used")), mock.patch.object(studio, "install_toolchain", side_effect=AssertionError("setup used")):
            for arguments in (["--offline", "templates"], ["--offline", "plan", "--template", "motion-study", "--name", "动态研究 01"]):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    self.assertEqual(studio.main(arguments), 0)
                data = json.loads(output.getvalue())
                if "template" in data:
                    self.assertFalse(data["files_written"])
                    self.assertFalse(data["shader_inspected"])
                    self.assertFalse(data["design_intent_applied"])
                    self.assertEqual(data["name"], "动态研究 01")
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_template_schema_rejects_duplicate_ids_and_malformed_fields(self):
        templates = studio.load_templates()
        variants = []
        duplicate = copy.deepcopy(templates)
        duplicate.append(copy.deepcopy(templates[0]))
        variants.append({"schema_version": 1, "templates": duplicate})
        malformed = copy.deepcopy(templates)
        malformed[0]["design_intent"] = "not an object"
        variants.append({"schema_version": 1, "templates": malformed})
        variants.append({"schema_version": True, "templates": templates})
        variants.append({"schema_version": 1, "templates": []})
        file = self.parent / "invalid.json"
        for variant in variants:
            with self.subTest(variant=variant):
                file.write_text(json.dumps(variant), encoding="utf-8")
                with self.assertRaises(studio.StudioError) as caught:
                    studio.load_templates(file)
                self.assertEqual(caught.exception.code, "invalid_template_manifest")

    def test_unknown_template_and_invalid_names_fail_with_structured_errors(self):
        code, result = self.run_cli(["plan", "--template", "missing"])
        self.assertEqual((code, result["error"]["code"]), (1, "unknown_template"))
        for name in ("", "../escape", "a/b", "a\\b", "bad\nname", "bad\x00name", ".", "name ", "x" * 81):
            with self.subTest(name=name):
                code, result = self.run_cli(["plan", "--template", "shader-study", "--name", name])
                self.assertEqual((code, result["error"]["code"]), (1, "invalid_project_name"))

    def test_plan_accepts_exact_shader_override_but_does_not_claim_verification(self):
        result = studio.project_plan("shader-study", "showcases/noise/fn-001-example", "My study")
        self.assertEqual(result["shader_id"], "showcases/noise/fn-001-example")
        self.assertFalse(result["shader_inspected"])
        for shader in ("../outside", "/mechanical/02", "mechanical\\02", "mechanical/../../file", ""):
            with self.subTest(shader=shader), self.assertRaises(studio.StudioError):
                studio.project_plan("shader-study", shader)

    def test_init_preserves_source_credits_and_records_unrun_validation(self):
        code, result = self.run_cli(["init", "--template", "motion-study", "--name", "Template smoke", "--out", str(self.output)])
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "created")
        self.assertEqual((self.output / "main.frag").read_bytes(), FakeLibrary.fragment)
        self.assertEqual(set(result["files"]), set(studio.BASE_FILES))
        delivery = json.loads((self.output / "delivery.json").read_text(encoding="utf-8"))
        self.assertTrue(delivery["validation"]["source_hash_verified"])
        self.assertEqual(delivery["validation"]["shader_compile"], "not_run")
        self.assertEqual(delivery["validation"]["browser_render"], "not_run")
        self.assertEqual(delivery["validation"]["visual_review"], "not_run")
        self.assertEqual(delivery["video_encoding"], "not_run")
        self.assertFalse(delivery["design_intent_applied"])
        self.assertNotIn(".koryao-project-", (self.output / "README.md").read_text(encoding="utf-8"))
        self.assertIn("初始化保留原始 Shader", (self.output / "brief.md").read_text(encoding="utf-8"))

    def test_init_can_publish_into_an_existing_empty_directory(self):
        self.output.mkdir()
        result = studio.init_project(FakeLibrary(), "shader-study", self.output)
        self.assertEqual(result["status"], "created")
        self.assertTrue((self.output / "main.frag").is_file())

    def test_existing_work_is_never_replaced(self):
        self.output.mkdir()
        marker = self.output / "keep.txt"
        marker.write_bytes(b"user work")
        backend = FakeLibrary()
        with self.assertRaises(studio.StudioError) as caught:
            studio.init_project(backend, "shader-study", self.output)
        self.assertEqual(caught.exception.code, "output_not_empty")
        self.assertEqual(marker.read_bytes(), b"user work")
        self.assertEqual(backend.exports, 0)

    def test_repository_paths_and_symlinks_are_refused(self):
        with self.assertRaises(studio.StudioError) as caught:
            studio.init_project(FakeLibrary(), "shader-study", studio.ROOT / "generated-study")
        self.assertEqual(caught.exception.code, "output_in_repository")
        real = self.parent / "real"
        real.mkdir()
        alias = self.parent / "alias"
        try:
            alias.symlink_to(real, target_is_directory=True)
        except (NotImplementedError, OSError):
            self.skipTest("directory symlinks unavailable")
        for destination in (alias, alias / "new-project"):
            with self.subTest(destination=destination), self.assertRaises(studio.StudioError) as caught:
                studio.init_project(FakeLibrary(), "shader-study", destination)
            self.assertEqual(caught.exception.code, "output_symlink")
        self.assertEqual(list(real.iterdir()), [])

    def test_failed_export_or_build_rolls_back_staging_and_keeps_empty_target(self):
        for failure in ("export", "build"):
            for existing in (False, True):
                with self.subTest(failure=failure, existing=existing):
                    target = self.parent / (failure + str(existing))
                    if existing:
                        target.mkdir()
                    with self.assertRaises(studio.StudioError):
                        studio.init_project(FakeLibrary(failure=failure), "shader-study", target)
                    self.assertEqual(target.exists(), existing)
                    if existing:
                        self.assertEqual(list(target.iterdir()), [])
                    self.assertEqual(list(self.parent.glob(".koryao-project-*")), [])

    def test_concurrent_destination_creation_is_not_overwritten(self):
        def create_user_work():
            self.output.mkdir()
            (self.output / "user.txt").write_text("arrived during build", encoding="utf-8")

        with self.assertRaises(studio.StudioError):
            studio.init_project(FakeLibrary(on_build=create_user_work), "shader-study", self.output)
        self.assertEqual((self.output / "user.txt").read_text(encoding="utf-8"), "arrived during build")
        self.assertEqual(list(self.parent.glob(".koryao-project-*")), [])

    def test_incomplete_runtime_is_refused_before_export(self):
        for policy in ("requires_multipass", "known_input_issue", "unrecognized_policy"):
            backend = FakeLibrary(policy=policy)
            with self.subTest(policy=policy), self.assertRaises(studio.StudioError) as caught:
                studio.init_project(backend, "shader-study", self.output)
            self.assertEqual(caught.exception.code, "unsupported_template_preview")
            self.assertEqual(backend.exports, 0)
            self.assertFalse(self.output.exists())

    def test_rebuild_refreshes_delivery_without_claiming_render_or_video(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        (self.output / "main.frag").write_bytes(FakeLibrary.fragment + b"// edited locally\n")
        result = studio.build_project(backend, self.output)
        self.assertTrue(result["delivery_updated"])
        delivery = json.loads((self.output / "delivery.json").read_text(encoding="utf-8"))
        self.assertFalse(delivery["validation"]["source_hash_verified"])
        self.assertEqual(delivery["validation"]["browser_render"], "not_run")
        self.assertEqual(delivery["video_encoding"], "not_run")
        self.assertEqual(list(self.output.glob(".delivery-*")), [])

    def test_rebuild_leaves_unrelated_delivery_file_unchanged(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        data = b'{"application":"unrelated","note":"keep me"}\n'
        (self.output / "delivery.json").write_bytes(data)
        result = studio.build_project(backend, self.output)
        self.assertFalse(result["delivery_updated"])
        self.assertEqual((self.output / "delivery.json").read_bytes(), data)

    def test_missing_compiler_is_not_reported_as_passed(self):
        code, result = self.run_cli(["validate", "synthetic.frag"])
        self.assertEqual(code, 2)
        self.assertEqual(result["status"], "not_run")

    def test_backend_error_is_structured_and_keeps_original_code(self):
        output = io.StringIO()
        with mock.patch.object(studio, "make_library", side_effect=studio.ToolchainError("toolchain_missing", "Run setup first")), contextlib.redirect_stdout(output):
            code = studio.main(["doctor"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue())["error"]["code"], "toolchain_missing")


if __name__ == "__main__":
    unittest.main()
