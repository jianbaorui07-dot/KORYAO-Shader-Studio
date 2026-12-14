import json
import tempfile
import unittest
from pathlib import Path
from tools.catalog import COLLECTIONS, https_url, validate


class CatalogTests(unittest.TestCase):
    def test_urls(self):
        self.assertTrue(https_url("https://example.org/item"))
        self.assertFalse(https_url("http://example.org/item"))
        self.assertFalse(https_url("https://user@example.org/item"))
        self.assertFalse(https_url(None))

    def test_valid_and_duplicate_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "catalog").mkdir()
            for name in COLLECTIONS:
                (root / "catalog" / (name + ".jsonl")).write_text("", encoding="utf-8")
            path = root / "catalog/open-doodles.jsonl"
            row = {"source": "open-doodles", "asset_url": "https://example.org/a.svg",
                   "source_url": "https://example.org", "license_url": "https://example.org/license",
                   "license_reported": "CC0-1.0"}
            line = json.dumps(row) + "\n"
            path.write_text(line, encoding="utf-8")
            self.assertEqual(validate(root), [])
            path.write_text(line + line, encoding="utf-8")
            self.assertTrue(any("duplicate" in error for error in validate(root)))

    def test_unapproved_license(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "catalog").mkdir()
            for name in COLLECTIONS:
                (root / "catalog" / (name + ".jsonl")).write_text("", encoding="utf-8")
            (root / "catalog/cleveland.jsonl").write_text(
                json.dumps({"id": "1", "license_reported": "unknown"}) + "\n", encoding="utf-8")
            self.assertTrue(any("license" in error for error in validate(root)))
