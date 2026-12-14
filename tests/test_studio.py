"""Behavior tests for templates, publication safety and honest delivery status.

The fake backend writes invented fixtures only. Real pinned-source and browser
checks are separate from these deterministic, offline tests.
"""
import contextlib
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tools import studio


class FakeLibrary:
    fragment = b"#version 300 es\nprecision highp float;\nout vec4 color;\nvoid main(){color=vec4(0.25,0.5,0.75,1.0);}\n"

    def __init__(self, policy="single_pass", failure=None, on_build=None, render_status="rendered"):
        self.policy = policy
        self.failure = failure
        self.on_build = on_build
        self.exports = 0
        self.render_status = render_status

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
            "revision": 0, "settings": {}, "html_stale": True,
            "current_fragment_sha256": hashlib.sha256(self.fragment).hexdigest(),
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
        project["current_fragment_sha256"] = hashlib.sha256((target / "main.frag").read_bytes()).hexdigest()
        project["html_stale"] = False
        (target / "project.json").write_text(json.dumps(project), encoding="utf-8")
        return {"status": "built", "validation": project["validation"]}

    def project_read(self, destination):
        target = Path(destination)
        project = json.loads((target / "project.json").read_text(encoding="utf-8"))
        source = (target / "main.frag").read_bytes()
        source_hash = hashlib.sha256(source).hexdigest()
        stale = project["html_stale"] or source_hash != project["current_fragment_sha256"]
        validation = project["validation"] if not stale else {
            "source_hash_verified": source == self.fragment,
            "shader_compile": "not_run", "browser_render": "not_run", "visual_review": "not_run",
        }
        return {
            "status": "read", "project_dir": str(target), "id": project["id"], "metadata": project,
            "fragment_source": source.decode("utf-8"), "source_sha256": source_hash,
            "current_fragment_sha256": source_hash, "revision": project["revision"],
            "settings": project["settings"], "effective_settings": {
                "width": 320, "height": 240, "time": 1.2, "uniforms": {}, **project["settings"],
            },
            "modified_from_upstream": source != self.fragment, "validation": validation,
            "html_stale": stale, "build_needed": stale,
        }

    def project_update(self, destination, expected_sha256, fragment_source=None, settings=None):
        # This fixture records a completed backend update. Hash/settings policy
        # is exercised by the real Skill smoke; wrapper tests check delegation.
        target = Path(destination)
        project = json.loads((target / "project.json").read_text(encoding="utf-8"))
        snapshot = target / ".koryao-history" / "synthetic-snapshot"
        snapshot.mkdir(parents=True)
        for name in ("main.frag", "project.json"):
            (snapshot / name).write_bytes((target / name).read_bytes())
        if fragment_source is not None:
            (target / "main.frag").write_text(fragment_source, encoding="utf-8")
        project["revision"] += 1
        project["settings"].update(settings or {})
        project["html_stale"] = True
        (target / "project.json").write_text(json.dumps(project), encoding="utf-8")
        state = self.project_read(destination)
        project["validation"] = state["validation"]
        (target / "project.json").write_text(json.dumps(project), encoding="utf-8")
        return {**state, "status": "updated", "snapshot_dir": str(snapshot)}

    def render(self, destination, output_dir, width=None, height=None, time=None, timeout=90):
        self.build(destination)
        if self.failure == "render":
            raise studio.StudioError("fixture_render_failure", "Synthetic report publication failed after build")
        target = Path(destination)
        output = Path(output_dir)
        output.mkdir(parents=True)
        state = self.project_read(destination)
        passed = self.render_status == "rendered"
        validation = {**state["validation"], "shader_compile": "passed" if passed else self.render_status,
                      "browser_render": "passed" if passed else self.render_status}
        project = state["metadata"]
        project["validation"] = validation
        (target / "project.json").write_text(json.dumps(project), encoding="utf-8")
        result = {
            "status": self.render_status, "source_sha256": state["source_sha256"], "revision": state["revision"],
            "width": width or state["effective_settings"]["width"],
            "height": height or state["effective_settings"]["height"],
            "time": state["effective_settings"]["time"] if time is None else time,
            "report_file": str(output / "render-report.json"),
            "visual_review": "not_run", "project_recording": {"recorded": True, "validation": validation},
        }
        if passed:
            png = output / "preview.png"
            png.write_bytes(b"Invented PNG placeholder for wrapper tests; not a browser image.\n")
            result["png_file"] = str(png)
        else:
            result["reason"] = "synthetic_" + self.render_status
        (output / "render-report.json").write_text(json.dumps(result), encoding="utf-8")
        return result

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

    def project_files(self):
        return {file.relative_to(self.output).as_posix(): file.read_bytes()
                for file in self.output.rglob("*") if file.is_file()}

    def mark_previous_render_passed(self):
        for filename in ("project.json", "delivery.json"):
            file = self.output / filename
            data = json.loads(file.read_text(encoding="utf-8"))
            data["validation"].update(shader_compile="passed", browser_render="passed")
            data["last_render"] = {"status": "rendered", "png_file": "previous-frame.png"}
            data["custom_notes"] = {"reviewer": "Synthetic reviewer", "preserve": True}
            file.write_text(json.dumps(data), encoding="utf-8")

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

    def test_project_read_cli_returns_current_source_without_writing(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        (self.output / "brief.md").write_text("User's original design brief\n", encoding="utf-8")
        before = self.project_files()
        with mock.patch.object(backend, "project_read", wraps=backend.project_read) as operation:
            code, result = self.run_cli(["project-read", str(self.output)], backend)
        operation.assert_called_once_with(str(self.output))
        self.assertEqual((code, result["status"]), (0, "read"))
        self.assertEqual(result["fragment_source"].encode("utf-8"), FakeLibrary.fragment)
        self.assertEqual(result["source_sha256"], hashlib.sha256(FakeLibrary.fragment).hexdigest())
        self.assertEqual(before, self.project_files())

    def test_update_cli_delegates_complete_inputs_and_refreshes_delivery(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        self.mark_previous_render_passed()
        (self.output / "brief.md").write_text("User's edited brief\n", encoding="utf-8")
        (self.output / "README.md").write_text("User's project instructions\n", encoding="utf-8")
        (self.output / "notes.txt").write_text("Preserve user work\n", encoding="utf-8")
        before = self.project_files()
        source = self.parent / "new.frag"
        source.write_bytes(FakeLibrary.fragment + b"// full edited source\n")
        settings = self.parent / "settings.json"
        overrides = {"width": 640, "height": 360, "time": 2.5, "uniforms": {"uSynthetic": [0.2, 0.3]}}
        settings.write_text(json.dumps(overrides), encoding="utf-8")
        expected = hashlib.sha256(FakeLibrary.fragment).hexdigest()
        with mock.patch.object(backend, "project_update", wraps=backend.project_update) as operation:
            code, result = self.run_cli([
                "project-update", str(self.output), "--expected-sha256", expected,
                "--source-file", str(source), "--settings-file", str(settings),
            ], backend)
        operation.assert_called_once_with(str(self.output), expected,
                                          fragment_source=source.read_text(encoding="utf-8"), settings=overrides)
        self.assertEqual((code, result["status"], result["delivery_updated"]), (0, "updated", True))
        delivery = json.loads((self.output / "delivery.json").read_text(encoding="utf-8"))
        self.assertEqual(delivery["source_sha256"], hashlib.sha256(source.read_bytes()).hexdigest())
        self.assertEqual(delivery["settings"], overrides)
        self.assertEqual(delivery["revision"], 1)
        self.assertTrue(delivery["html_stale"])
        self.assertTrue(delivery["build_needed"])
        self.assertEqual(delivery["validation"]["browser_render"], "not_run")
        self.assertEqual(delivery["video_encoding"], "not_run")
        self.assertNotIn("last_render", delivery)
        self.assertEqual(delivery["custom_notes"]["reviewer"], "Synthetic reviewer")
        self.assertIn(".koryao-history/synthetic-snapshot/main.frag", delivery["files"])
        self.assertIn("notes.txt", delivery["files"])
        for name in ("brief.md", "README.md", "notes.txt", "index.html", "upstream/credit.md"):
            self.assertEqual((self.output / name).read_bytes(), before[name])

    def test_update_settings_only_does_not_supply_replacement_source(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        settings = self.parent / "settings.json"
        settings.write_text('{"time": 0}', encoding="utf-8")
        expected = hashlib.sha256(FakeLibrary.fragment).hexdigest()
        with mock.patch.object(backend, "project_update", wraps=backend.project_update) as operation:
            code, _ = self.run_cli(["project-update", str(self.output), "--expected-sha256", expected,
                                    "--settings-file", str(settings)], backend)
        operation.assert_called_once_with(str(self.output), expected, settings={"time": 0})
        self.assertEqual(code, 0)
        self.assertEqual((self.output / "main.frag").read_bytes(), FakeLibrary.fragment)

    def test_backend_update_rejections_keep_original_error_and_project_files(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        before = self.project_files()
        settings = self.parent / "settings.json"
        settings.write_text('{"width": true}', encoding="utf-8")
        for error_code in ("stale_project_hash", "invalid_settings", "no_update"):
            with self.subTest(error=error_code), mock.patch.object(
                backend, "project_update", side_effect=studio.StudioError(error_code, "Synthetic core rejection")
            ) as operation:
                arguments = ["project-update", str(self.output), "--expected-sha256", "0" * 64]
                if error_code == "invalid_settings":
                    arguments.extend(["--settings-file", str(settings)])
                code, result = self.run_cli(arguments, backend)
                self.assertEqual((code, result["error"]["code"]), (1, error_code))
                operation.assert_called_once()
                if error_code == "invalid_settings":
                    self.assertEqual(operation.call_args.kwargs, {"settings": {"width": True}})
                self.assertEqual(self.project_files(), before)

    def test_update_input_files_are_bounded_regular_utf8_and_strict_json(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        before = self.project_files()
        cases = [
            ("--source-file", b"x" * (studio.MAX_FRAGMENT_BYTES + 1), "input_too_large"),
            ("--settings-file", b" " * (studio.MAX_SETTINGS_BYTES + 1), "input_too_large"),
            ("--source-file", b"\xff", "local_io_error"),
            ("--settings-file", b'{"uniforms":{"uValue":1,"uValue":2}}', "local_io_error"),
            ("--settings-file", b'{"time":NaN}', "local_io_error"),
            ("--source-file", None, "invalid_input"),
        ]
        with mock.patch.object(backend, "project_update") as operation:
            for number, (flag, data, error_code) in enumerate(cases):
                path = self.parent / ("input-" + str(number))
                if data is None:
                    path.mkdir()
                else:
                    path.write_bytes(data)
                with self.subTest(flag=flag, error=error_code):
                    code, result = self.run_cli(["project-update", str(self.output), "--expected-sha256", "0" * 64,
                                                flag, str(path)], backend)
                    self.assertEqual((code, result["error"]["code"]), (1, error_code))
            operation.assert_not_called()
        self.assertEqual(before, self.project_files())

    def test_update_refuses_symlink_and_fifo_inputs_before_reading(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        source = self.parent / "source.frag"
        source.write_bytes(FakeLibrary.fragment)
        alias = self.parent / "alias.frag"
        try:
            alias.symlink_to(source)
        except (NotImplementedError, OSError):
            self.skipTest("symlinks unavailable")
        cases = [(alias, "input_symlink")]
        if hasattr(os, "mkfifo"):
            fifo = self.parent / "input-fifo"
            os.mkfifo(fifo)
            cases.append((fifo, "invalid_input"))
        with mock.patch.object(backend, "project_update") as operation:
            for path, error_code in cases:
                code, result = self.run_cli(["project-update", str(self.output), "--expected-sha256", "0" * 64,
                                            "--source-file", str(path)], backend)
                self.assertEqual((code, result["error"]["code"]), (1, error_code))
            operation.assert_not_called()

    def test_render_cli_forwards_overrides_and_records_evidence_separately(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        self.mark_previous_render_passed()
        before = self.project_files()
        rendered = self.parent / "render"
        with mock.patch.object(backend, "render", wraps=backend.render) as operation:
            code, result = self.run_cli(["render", str(self.output), "--out", str(rendered),
                                        "--width", "96", "--height", "64", "--time", "0", "--timeout", "20"], backend)
        operation.assert_called_once_with(str(self.output), str(rendered), width=96, height=64, time=0.0, timeout=20)
        self.assertEqual((code, result["status"], result["delivery_updated"]), (0, "rendered", True))
        delivery = json.loads((self.output / "delivery.json").read_text(encoding="utf-8"))
        self.assertEqual(delivery["validation"]["browser_render"], "passed")
        self.assertEqual(delivery["validation"]["visual_review"], "not_run")
        self.assertEqual(delivery["video_encoding"], "not_run")
        self.assertEqual(delivery["settings"], {})
        self.assertEqual(delivery["last_render"]["png_file"], str(rendered / "preview.png"))
        self.assertEqual(delivery["last_render"]["report_file"], str(rendered / "render-report.json"))
        self.assertEqual(delivery["last_render"]["time"], 0.0)
        self.assertTrue(delivery["last_render"]["project_recording"]["recorded"])
        self.assertTrue(delivery["custom_notes"]["preserve"])
        for name in ("main.frag", "brief.md", "README.md", "upstream/credit.md"):
            self.assertEqual((self.output / name).read_bytes(), before[name])
        self.assertNotIn("preview.png", delivery["files"])

    def test_failed_and_unrun_renders_replace_previous_success_in_delivery(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        for status, expected_code in (("failed", 1), ("not_run", 2)):
            with self.subTest(status=status):
                self.mark_previous_render_passed()
                backend.render_status = status
                code, result = self.run_cli(["render", str(self.output), "--out", str(self.parent / status)], backend)
                self.assertEqual((code, result["status"]), (expected_code, status))
                delivery = json.loads((self.output / "delivery.json").read_text(encoding="utf-8"))
                self.assertEqual(delivery["validation"]["browser_render"], status)
                self.assertEqual(delivery["last_render"]["status"], status)
                self.assertNotIn("png_file", delivery["last_render"])
                self.assertEqual(delivery["validation"]["visual_review"], "not_run")

    def test_render_delivery_uses_current_project_state_after_concurrent_edit(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        actual_render = backend.render

        def render_then_edit(*args, **kwargs):
            result = actual_render(*args, **kwargs)
            (self.output / "main.frag").write_bytes(FakeLibrary.fragment + b"// arrived during render\n")
            result["project_recording"] = {"recorded": False, "reason": "project_changed"}
            return result

        with mock.patch.object(backend, "render", side_effect=render_then_edit):
            code, result = self.run_cli(["render", str(self.output), "--out", str(self.parent / "render")], backend)
        self.assertEqual((code, result["status"]), (0, "rendered"))
        delivery = json.loads((self.output / "delivery.json").read_text(encoding="utf-8"))
        self.assertEqual(delivery["validation"]["browser_render"], "not_run")
        self.assertTrue(delivery["html_stale"])
        self.assertNotEqual(delivery["source_sha256"], result["source_sha256"])
        self.assertFalse(delivery["last_render"]["project_recording"]["recorded"])

    def test_render_exception_after_build_invalidates_old_delivery_success(self):
        backend = FakeLibrary(failure="render")
        studio.init_project(backend, "shader-study", self.output)
        self.mark_previous_render_passed()
        code, result = self.run_cli(["render", str(self.output), "--out", str(self.parent / "render")], backend)
        self.assertEqual((code, result["error"]["code"]), (1, "fixture_render_failure"))
        delivery = json.loads((self.output / "delivery.json").read_text(encoding="utf-8"))
        self.assertEqual(delivery["validation"]["browser_render"], "not_run")
        self.assertNotIn("last_render", delivery)
        self.assertTrue(delivery["custom_notes"]["preserve"])

    def test_all_mutating_wrappers_reject_invalid_delivery_before_backend_work(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        delivery = self.output / "delivery.json"
        variants = [("malformed", b"{", "invalid_delivery"),
                    ("oversized", b"x" * (studio.MAX_DELIVERY_BYTES + 1), "invalid_delivery"),
                    ("directory", None, "invalid_delivery"), ("symlink", None, "delivery_symlink")]
        for kind, data, error_code in variants:
            if delivery.is_dir() and not delivery.is_symlink():
                delivery.rmdir()
            else:
                delivery.unlink()
            if kind == "directory":
                delivery.mkdir()
            elif kind == "symlink":
                delivery.symlink_to(self.output / "project.json")
            else:
                delivery.write_bytes(data)
            operations = [
                ("build", ["build", str(self.output)]),
                ("project_update", ["project-update", str(self.output), "--expected-sha256", "0" * 64]),
                ("render", ["render", str(self.output), "--out", str(self.parent / "render")]),
            ]
            for method, arguments in operations:
                with self.subTest(kind=kind, method=method), mock.patch.object(backend, method) as operation:
                    code, result = self.run_cli(arguments, backend)
                    self.assertEqual((code, result["error"]["code"]), (1, error_code))
                    operation.assert_not_called()

    def test_delivery_atomic_failure_and_concurrent_edits_preserve_user_metadata(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        delivery = self.output / "delivery.json"
        original = delivery.read_bytes()
        with mock.patch.object(studio.os, "replace", side_effect=OSError("Synthetic atomic replace failure")):
            code, result = self.run_cli(["build", str(self.output)], backend)
        self.assertEqual((code, result["error"]["code"]), (1, "local_io_error"))
        self.assertEqual(delivery.read_bytes(), original)
        self.assertEqual(list(self.output.glob(".delivery-*")), [])
        edited = json.loads(original)
        edited["user_comment"] = "Written during the build; preserve this."
        changed = json.dumps(edited).encode("utf-8")
        backend.on_build = lambda: delivery.write_bytes(changed)
        code, result = self.run_cli(["build", str(self.output)], backend)
        self.assertEqual((code, result["error"]["code"]), (1, "delivery_changed"))
        self.assertEqual(delivery.read_bytes(), changed)
        self.assertEqual(list(self.output.glob(".delivery-*")), [])

    def test_update_and_render_leave_unrelated_or_missing_delivery_untouched(self):
        backend = FakeLibrary()
        studio.init_project(backend, "shader-study", self.output)
        delivery = self.output / "delivery.json"
        data = b'{"application":"another-tool","note":"keep bytes exactly"}\n'
        delivery.write_bytes(data)
        source = self.parent / "new.frag"
        source.write_bytes(FakeLibrary.fragment)
        result = studio.update_project(backend, self.output, "0" * 64, source_file=source)
        self.assertFalse(result["delivery_updated"])
        self.assertEqual(delivery.read_bytes(), data)
        result = studio.render_project(backend, self.output, self.parent / "render")
        self.assertFalse(result["delivery_updated"])
        self.assertEqual(delivery.read_bytes(), data)
        delivery.unlink()
        result = studio.render_project(backend, self.output, self.parent / "second-render")
        self.assertFalse(result["delivery_updated"])
        self.assertFalse(delivery.exists())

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
