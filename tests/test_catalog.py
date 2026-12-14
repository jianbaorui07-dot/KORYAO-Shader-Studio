import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from tools.catalog import COLLECTIONS, https_url, main, search_rows, validate


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / "catalog").mkdir()
        for name in COLLECTIONS:
            (self.root / "catalog" / (name + ".jsonl")).write_text("", encoding="utf-8")
        sources = [{"id": name, "homepage": "https://example.org", "license_reference": "https://example.org/license"} for name in COLLECTIONS]
        (self.root / "catalog/sources.json").write_text(json.dumps(sources), encoding="utf-8")
        self.row = {"source": "open-doodles", "asset_url": "https://example.org/blue-dog.svg", "source_url": "https://example.org", "license_url": "https://example.org/license", "license_reported": "CC0-1.0"}
        self.path = self.root / "catalog/open-doodles.jsonl"

    def write_rows(self, *rows):
        self.path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def test_urls(self):
        self.assertTrue(https_url("https://example.org/item"))
        for value in (None, "http://example.org", "https://user@example.org", "https://[", "https://example.org:bad", "https://example.org/a b"):
            self.assertFalse(https_url(value))

    def test_valid_and_duplicate(self):
        self.write_rows(self.row)
        self.assertEqual(validate(self.root), [])
        self.write_rows(self.row, self.row)
        self.assertTrue(any("duplicate" in error for error in validate(self.root)))

    def test_malformed_line_does_not_stop_validation(self):
        self.path.write_text("{\n" + json.dumps(dict(self.row, license_reported="unknown")) + "\n", encoding="utf-8")
        errors = validate(self.root)
        self.assertTrue(any("open-doodles:1" in e for e in errors))
        self.assertTrue(any("license label" in e for e in errors))

    def test_unknown_field(self):
        self.write_rows(dict(self.row, extra="unexpected"))
        self.assertTrue(any("fields" in e for e in validate(self.root)))

    def test_sources(self):
        (self.root / "catalog/sources.json").write_text("[]", encoding="utf-8")
        self.assertTrue(any("source IDs" in e for e in validate(self.root)))

    def test_unlisted_preview(self):
        (self.root / "previews").mkdir()
        (self.root / "previews/extra.jpg").touch()
        self.assertTrue(any("unlisted preview" in e for e in validate(self.root)))

    def test_search_and_limit(self):
        self.write_rows(self.row, dict(self.row, asset_url="https://example.org/blue-cat.svg"))
        self.assertEqual(len(list(search_rows(self.root, "BLUE", limit=1))), 1)
        self.assertEqual(len(list(search_rows(self.root, "blue dog"))), 1)
        self.assertEqual(list(search_rows(self.root, "blue", ("cleveland",))), [])

    def test_cli_json_output(self):
        self.write_rows(self.row)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = main(["--root", str(self.root), "search", "dog", "--format", "json"])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(output.getvalue())[0]["record"], self.row)


if __name__ == "__main__":
    unittest.main()
