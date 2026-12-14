#!/usr/bin/env python3
"""Portable CLI for KORYAO Shader Studio. Source output is raw; other output is JSON."""
import argparse
import json
from pathlib import Path
import sys

from shader_core import ShaderError, ShaderLibrary


def read_input(path, maximum):
    with Path(path).expanduser().open("rb") as handle:
        data = handle.read(maximum + 1)
    if len(data) > maximum:
        raise ShaderError("input_too_large", "Input file exceeds the supported byte limit.")
    return data.decode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root")
    parser.add_argument("--cache-dir")
    parser.add_argument("--offline", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("stats")
    sub.add_parser("doctor")
    search = sub.add_parser("search")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=8)
    search.add_argument("--kind", choices=["numbered", "showcase", "standalone", "hosted"])
    search.add_argument("--collection")
    inspect = sub.add_parser("inspect")
    inspect.add_argument("id")
    inspect.add_argument("--include-source", action="store_true")
    source = sub.add_parser("source")
    source.add_argument("id")
    source.add_argument("--library", action="store_true")
    source.add_argument("--out")
    export = sub.add_parser("export")
    export.add_argument("id")
    export.add_argument("--out", required=True)
    project_read = sub.add_parser("project-read", help="Read current source, hash and persistent project settings.")
    project_read.add_argument("project_dir")
    project_update = sub.add_parser("project-update", help="Save source/settings with a source-hash guard and snapshot.")
    project_update.add_argument("project_dir")
    project_update.add_argument("--expected-sha256", required=True)
    project_update.add_argument("--source-file", help="UTF-8 file containing the complete new main.frag.")
    project_update.add_argument("--settings-file", help="JSON file containing width/height, time or uniforms overrides.")
    build = sub.add_parser("build")
    build.add_argument("project_dir")
    render = sub.add_parser("render", help="Capture a real PNG and JSON evidence with installed Playwright/Chromium.")
    render.add_argument("project_dir")
    render.add_argument("--out", required=True)
    render.add_argument("--width", type=int)
    render.add_argument("--height", type=int)
    render.add_argument("--time", type=float)
    render.add_argument("--timeout", type=int, default=90)
    validate = sub.add_parser("validate")
    validate.add_argument("fragment_path")
    args = parser.parse_args()
    try:
        library = ShaderLibrary(source_root=args.source_root, cache_dir=args.cache_dir, offline=args.offline)
        if args.command == "source":
            content = library.source(args.id, library=args.library)
            if args.out:
                out = library._output_path(args.out)
                if out.exists():
                    raise ShaderError("output_exists", "Choose a new output file; existing files will not be overwritten.")
                out.parent.mkdir(parents=True, exist_ok=True)
                with out.open("xb") as handle:
                    handle.write(content)
                result = {"status": "exported", "file": str(out), "library": args.library}
            else:
                sys.stdout.buffer.write(content)
                return 0
        elif args.command == "search":
            result = library.search(args.query, args.limit, args.kind, args.collection)
        elif args.command == "inspect":
            result = library.inspect(args.id, args.include_source)
        elif args.command == "export":
            result = library.export(args.id, args.out)
        elif args.command == "project-read":
            result = library.project_read(args.project_dir)
        elif args.command == "project-update":
            updates = {}
            if args.source_file is not None:
                updates["fragment_source"] = read_input(args.source_file, 2 * 1024 * 1024)
            if args.settings_file is not None:
                from mcp_server import _load_json
                updates["settings"] = _load_json(read_input(args.settings_file, 16 * 1024))
            result = library.project_update(args.project_dir, args.expected_sha256, **updates)
        elif args.command == "build":
            result = library.build(args.project_dir)
        elif args.command == "render":
            result = library.render(args.project_dir, args.out, width=args.width,
                                    height=args.height, time=args.time, timeout=args.timeout)
        elif args.command == "validate":
            result = library.validate(args.fragment_path)
        else:
            result = getattr(library, args.command)()
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 2 if result.get("status") == "not_run" else 1 if result.get("status") == "failed" else 0
    except ShaderError as error:
        print(json.dumps({"error": error.as_dict()}, ensure_ascii=False, indent=2))
        return 1
    except (OSError, ValueError) as error:
        print(json.dumps({"error": {"code": "local_io_error", "message": str(error)}}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
