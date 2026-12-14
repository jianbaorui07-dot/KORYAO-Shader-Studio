"""Offline search and validation for user-supplied visual reference records."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

REQUIRED = {"id", "title", "category", "tags"}
ALLOWED = REQUIRED | {"description"}


def validate_row(row):
    if not isinstance(row, dict):
        return ["expected a JSON object"]
    errors = []
    if not REQUIRED <= row.keys() or not row.keys() <= ALLOWED:
        errors.append("missing or unexpected fields")
    for key in ("id", "title", "category"):
        if not isinstance(row.get(key), str) or not row[key].strip():
            errors.append("invalid " + key)
    tags = row.get("tags")
    if not isinstance(tags, list) or any(not isinstance(t, str) or not t.strip() for t in tags):
        errors.append("tags must be a list of nonempty strings")
    if "description" in row and not isinstance(row["description"], str):
        errors.append("description must be a string")
    return errors


def load(path):
    rows, errors, seen = [], [], set()
    with Path(path).open(encoding="utf-8") as stream:
        for n, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError as exc:
                errors.append(f"line {n}: {exc}")
                continue
            problems = validate_row(row)
            if problems:
                errors.extend(f"line {n}: {problem}" for problem in problems)
                continue
            if row["id"] in seen:
                errors.append(f"line {n}: duplicate ID")
                continue
            seen.add(row["id"])
            rows.append(row)
    return rows, errors


def search(rows, query, category=None, limit=None):
    terms = query.casefold().split()
    matches = []
    for row in rows:
        if category is not None and row["category"].casefold() != category.casefold():
            continue
        fields = [row["title"], row["category"], *row["tags"], row.get("description", "")]
        text = " ".join(fields).casefold()
        if all(term in text for term in terms):
            matches.append(row)
            if limit is not None and len(matches) >= limit:
                break
    return matches


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("limit must be positive")
    return number


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("check", "stats", "search"):
        sub = commands.add_parser(command)
        sub.add_argument("input", type=Path, help="local JSONL file")
        if command == "search":
            sub.add_argument("query")
            sub.add_argument("--category")
            sub.add_argument("--limit", type=positive_int)
            sub.add_argument("--format", choices=("json", "jsonl"), default="json")
    args = parser.parse_args(argv)
    try:
        rows, errors = load(args.input)
    except (OSError, UnicodeError) as exc:
        print(f"hi: {exc}", file=sys.stderr)
        return 1
    if args.command == "check":
        print(json.dumps({"ok": not errors, "valid_records": len(rows), "errors": errors}, ensure_ascii=False, indent=2))
        return int(bool(errors))
    if errors:
        print("hi: input failed validation; run check for details", file=sys.stderr)
        return 1
    if args.command == "stats":
        categories = Counter(row["category"] for row in rows)
        print(json.dumps({"records": len(rows), "categories": dict(sorted(categories.items()))}, ensure_ascii=False, indent=2))
    else:
        if not args.query.strip():
            parser.error("search query must not be empty")
        matches = search(rows, args.query, args.category, args.limit)
        if args.format == "jsonl":
            for row in matches:
                print(json.dumps(row, ensure_ascii=False))
        else:
            print(json.dumps(matches, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
