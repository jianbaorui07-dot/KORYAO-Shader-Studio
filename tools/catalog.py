"""Offline visual reference catalog; Python 3.10+, no dependencies."""
import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
COLLECTIONS = ("open-doodles", "open-peeps", "cleveland")
ILLUSTRATION_FIELDS = {"source", "asset_url", "source_url", "license_url", "license_reported"}
MUSEUM_FIELDS = {"id", "accession_number", "title", "type", "creation_date", "work_url", "image_url", "license_url", "license_reported"}


def read_rows(root, name, errors=None):
    with (root / "catalog" / (name + ".jsonl")).open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("expected JSON object")
            except ValueError as exc:
                message = f"{name}:{number}: {exc}"
                if errors is None:
                    raise ValueError(message) from exc
                errors.append(message)
                continue
            yield row


def https_url(value):
    if not isinstance(value, str) or any(c.isspace() for c in value):
        return False
    try:
        parts = urlsplit(value)
        return parts.scheme == "https" and bool(parts.hostname) and parts.username is None and parts.password is None and parts.port != 0
    except ValueError:
        return False


def validate(root):
    errors = []
    expected_previews = set()
    try:
        sources = json.loads((root / "catalog/sources.json").read_text(encoding="utf-8"))
        if not isinstance(sources, list) or any(not isinstance(s, dict) for s in sources):
            raise ValueError("expected a list of source objects")
        ids = [s.get("id") for s in sources]
        if len(ids) != len(COLLECTIONS) or any(not isinstance(i, str) for i in ids) or set(ids) != set(COLLECTIONS):
            errors.append("sources: expected exactly the three supported source IDs")
        for source in sources:
            if not all(https_url(source.get(k)) for k in ("homepage", "license_reference")):
                errors.append("sources: invalid publisher or license URL")
    except (OSError, ValueError) as exc:
        errors.append(f"sources: {exc}")
    for name in COLLECTIONS:
        seen = set()
        try:
            for row in read_rows(root, name, errors):
                museum = name == "cleveland"
                key = row.get("id" if museum else "asset_url")
                prefix = f"{name}:{key!r}"
                fields = MUSEUM_FIELDS if museum else ILLUSTRATION_FIELDS
                allowed = fields | ({"preview"} if museum else set())
                if fields - row.keys() or row.keys() - allowed:
                    errors.append(prefix + ": unexpected or missing fields")
                if not isinstance(key, str) or not key or key in seen:
                    errors.append(prefix + ": missing or duplicate identifier")
                else:
                    seen.add(key)
                if museum and (not isinstance(key, str) or not key.isascii() or not key.isdigit()):
                    errors.append(prefix + ": invalid museum ID")
                if not museum and row.get("source") != name:
                    errors.append(prefix + ": wrong source")
                if row.get("license_reported") != "CC0-1.0":
                    errors.append(prefix + ": unexpected license label")
                for field in fields & {"work_url", "image_url", "asset_url", "source_url", "license_url"}:
                    if not https_url(row.get(field)):
                        errors.append(prefix + ": invalid " + field)
                if "preview" in row:
                    value = row["preview"]
                    expected = f"previews/cleveland/{key}.jpg"
                    if not museum or not isinstance(key, str) or not key.isascii() or not key.isdigit() or value != expected:
                        errors.append(prefix + ": invalid preview reference")
                    else:
                        expected_previews.add(expected)
                        path = root / expected
                        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
                            errors.append(prefix + ": missing or unsafe preview file")
        except (OSError, ValueError) as exc:
            errors.append(f"{name}: {exc}")
    previews = root / "previews"
    if previews.exists():
        for path in previews.rglob("*"):
            if path.is_symlink() or (path.is_file() and path.relative_to(root).as_posix() not in expected_previews):
                errors.append(f"unlisted preview: {path.relative_to(root)}")
    return errors


def search_rows(root, query, names=COLLECTIONS, limit=None):
    terms = query.casefold().split()
    emitted = 0
    for name in names:
        for row in read_rows(root, name):
            searchable = json.dumps(row, ensure_ascii=False).casefold()
            if all(term in searchable for term in terms):
                if limit is not None and emitted >= limit:
                    return
                yield {"collection": name, "record": row}
                emitted += 1


def positive_int(value):
    result = int(value)
    if result <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stats")
    commands.add_parser("check")
    search = commands.add_parser("search")
    search.add_argument("query")
    search.add_argument("--collection", choices=COLLECTIONS)
    search.add_argument("--limit", type=positive_int)
    search.add_argument("--format", choices=("jsonl", "json"), default="jsonl")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            errors = validate(args.root)
            print(json.dumps({"ok": not errors, "errors": errors}, ensure_ascii=False, indent=2))
            return int(bool(errors))
        if args.command == "stats":
            counts = {name: sum(1 for _ in read_rows(args.root, name)) for name in COLLECTIONS}
            print(json.dumps({"collections": counts, "total": sum(counts.values())}, indent=2))
        else:
            if not args.query.strip():
                parser.error("search query must not be empty")
            names = (args.collection,) if args.collection else COLLECTIONS
            rows = search_rows(args.root, args.query, names, args.limit)
            if args.format == "json":
                print(json.dumps(list(rows), ensure_ascii=False, indent=2))
            else:
                for row in rows:
                    print(json.dumps(row, ensure_ascii=False))
    except (OSError, ValueError) as exc:
        print(f"catalog: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
