"""Local reference catalog utility; no third-party dependencies."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
COLLECTIONS = ("open-doodles", "open-peeps", "cleveland")


def read_rows(root, name):
    with (root / "catalog" / (name + ".jsonl")).open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def https_url(value):
    if not isinstance(value, str):
        return False
    parsed = urlsplit(value)
    return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username and not parsed.password


def validate(root):
    errors = []
    for name in COLLECTIONS:
        seen = set()
        try:
            for index, row in enumerate(read_rows(root, name), 1):
                prefix = f"{name}:{index}"
                if not isinstance(row, dict):
                    errors.append(prefix + ": expected object")
                    continue
                museum = name == "cleveland"
                key = row.get("id" if museum else "asset_url")
                if not isinstance(key, str) or not key or key in seen:
                    errors.append(prefix + ": missing or duplicate identifier")
                else:
                    seen.add(key)
                if not museum and row.get("source") != name:
                    errors.append(prefix + ": wrong source")
                if row.get("license_reported") != "CC0-1.0":
                    errors.append(prefix + ": unexpected license label")
                fields = ("work_url", "image_url", "license_url") if museum else ("asset_url", "source_url", "license_url")
                for field in fields:
                    try:
                        valid = https_url(row.get(field))
                    except ValueError:
                        valid = False
                    if not valid:
                        errors.append(prefix + ": invalid " + field)
                if row.get("preview"):
                    value = row["preview"]
                    expected = f"previews/cleveland/{key}.jpg"
                    if (not museum or value != expected or not isinstance(key, str)
                            or not key.isdigit() or not (root / expected).is_file()):
                        errors.append(prefix + ": invalid preview reference")
        except (OSError, ValueError) as exc:
            errors.append(f"{name}: {exc}")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stats")
    commands.add_parser("check")
    search = commands.add_parser("search")
    search.add_argument("query")
    search.add_argument("--collection", choices=COLLECTIONS)
    args = parser.parse_args()
    if args.command == "check":
        errors = validate(args.root)
        print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False, indent=2))
        return int(bool(errors))
    names = (args.collection,) if args.command == "search" and args.collection else COLLECTIONS
    if args.command == "stats":
        counts = {name: sum(1 for _ in read_rows(args.root, name)) for name in names}
        print(json.dumps({"collections": counts, "total": sum(counts.values())}, indent=2))
    else:
        query = args.query.casefold()
        for name in names:
            for row in read_rows(args.root, name):
                if query in json.dumps(row, ensure_ascii=False).casefold():
                    print(json.dumps({"collection": name, "record": row}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
