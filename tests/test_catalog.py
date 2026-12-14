import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from tools.catalog import load, main, search, validate_row


class CatalogTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "input.jsonl"
        self.row = {"id": "a", "title": "Blue grid", "category": "layout", "tags": ["blue", "合成"]}
        self.other = {"id": "b", "title": "Blue circle", "category": "shape", "tags": []}

    def write(self, *rows):
        self.path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    def test_valid_record(self):
        self.assertEqual(validate_row(self.row), [])

    def test_invalid_fields(self):
        self.assertTrue(validate_row(dict(self.row, private_field="x")))
        self.assertTrue(validate_row(dict(self.row, tags="not a list")))
        self.assertTrue(validate_row(dict(self.row, title=" ")))
        self.assertTrue(validate_row(None))

    def test_duplicate_ids(self):
        self.write(self.row, self.row)
        rows, errors = load(self.path)
        self.assertEqual(len(rows), 1)
        self.assertTrue(any("duplicate" in e for e in errors))

    def test_malformed_row_does_not_stop_check(self):
        self.path.write_text("{\n" + json.dumps(self.row) + "\n", encoding="utf-8")
        rows, errors = load(self.path)
        self.assertEqual(rows, [self.row])
        self.assertTrue(errors[0].startswith("line 1:"))

    def test_search_unicode_filter_limit(self):
        self.write(self.row, self.other)
        rows, errors = load(self.path)
        self.assertEqual(errors, [])
        self.assertEqual(search(rows, "BLUE", "layout"), [self.row])
        self.assertEqual(search(rows, "blue 合成"), [self.row])
        self.assertEqual(search(rows, "blue", limit=1), [self.row])
        self.assertEqual(search(rows, "absent"), [])

    def test_cli_stats(self):
        self.write(self.row, self.other)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = main(["stats", str(self.path)])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(output.getvalue()), {"records": 2, "categories": {"layout": 1, "shape": 1}})

    def test_cli_jsonl(self):
        self.write(self.row, self.other)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = main(["search", str(self.path), "blue", "--limit", "1", "--format", "jsonl"])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(output.getvalue()), self.row)

    def test_cli_invalid_input_fails_closed(self):
        self.write(self.row, self.row)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["check", str(self.path)]), 1)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["search", str(self.path), "blue"]), 1)


if __name__ == "__main__":
    unittest.main()
