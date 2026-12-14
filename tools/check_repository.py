#!/usr/bin/env python3
"""Check the reviewed distribution list and toolchain metadata."""
import json
from pathlib import Path
import subprocess
import sys

from toolchain import read_lock


ROOT = Path(__file__).resolve().parent.parent


def main():
    lines = (ROOT / "repository-files.txt").read_text(encoding="utf-8").splitlines()
    expected = [line for line in lines if line and not line.startswith("#")]
    actual = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode("utf-8").split("\0")[:-1]
    if len(expected) != len(set(expected)) or set(expected) != set(actual):
        print(json.dumps({"status": "failed", "unlisted": sorted(set(actual) - set(expected)), "missing": sorted(set(expected) - set(actual)), "duplicate_entries": len(expected) != len(set(expected))}, indent=2))
        return 1
    lock = read_lock()
    # The lock names third-party inputs; their bytes stay outside main.
    forbidden = [path for path in actual if path.endswith((".glsl", ".frag", ".jpg", ".png", ".mp4")) or path.startswith(("previews/", "catalog/", "skills/"))]
    if forbidden:
        print(json.dumps({"status": "failed", "unexpected_source_or_media": forbidden}, indent=2))
        return 1
    print(json.dumps({"status": "passed", "tracked_files": len(actual), "toolchain_files": len(lock["files"]), "toolchain_commit": lock["commit"]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
