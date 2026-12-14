#!/usr/bin/env python3
"""Local GLSL tools: stdio MCP, function schemas, and one-shot JSON calls.

Python 3.10+, standard-library core with optional Playwright for rendering. Supported MCP revisions:
2026-07-28 (per-request metadata), 2025-11-25 and 2025-03-26
(initialize handshake). Only synchronous tools are advertised.
"""

from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import json
import math
from pathlib import Path
import re
import sys
from typing import Any


MODERN_VERSION = "2026-07-28"
LEGACY_VERSIONS = ("2025-11-25", "2025-03-26")
SUPPORTED_VERSIONS = (MODERN_VERSION,) + LEGACY_VERSIONS
SERVER_INFO = {"name": "koryao-shader-studio", "version": "1.1.0"}
VERSION_KEY = "io.modelcontextprotocol/protocolVersion"
CAPABILITIES_KEY = "io.modelcontextprotocol/clientCapabilities"
CLIENT_INFO_KEY = "io.modelcontextprotocol/clientInfo"
SERVER_INFO_KEY = "io.modelcontextprotocol/serverInfo"
MODERN_KEYS = {VERSION_KEY, CAPABILITIES_KEY, CLIENT_INFO_KEY,
               "io.modelcontextprotocol/logLevel"}
MISSING = object()


def _schema(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"type": "object", "properties": properties,
            "required": list(required), "additionalProperties": False}


def _string(description: str) -> dict[str, Any]:
    return {"type": "string", "minLength": 1, "description": description}


SETTINGS_SCHEMA = _schema({
    "width": {"type": "integer", "minimum": 1, "maximum": 4096},
    "height": {"type": "integer", "minimum": 1, "maximum": 4096},
    "time": {"type": "number", "minimum": 0, "maximum": 86400},
    "uniforms": {
        "type": "object", "maxProperties": 64,
        "propertyNames": {"pattern": "^[A-Za-z_][A-Za-z0-9_]*$", "maxLength": 64},
        "additionalProperties": {"anyOf": [
            {"type": "number"}, {"type": "boolean"},
            {"type": "array", "items": {"type": "number"},
             "minItems": 1, "maxItems": 16}]},
        "description": "User uniform overrides. Replaces the previous override map. "
                       "Time, resolution, channels and receiver controls are runtime-owned."
    }
})
SETTINGS_SCHEMA["description"] = (
    "Persistent preview settings. Supplied top-level keys are merged; width and height "
    "must be supplied together. uniforms replaces the prior override map; {} clears it."
)


TOOLS = [
    {"name": "shader_stats",
     "description": "Summarize the pinned GLSL source library and its collections.",
     "inputSchema": _schema({})},
    {"name": "shader_search",
     "description": "Find GLSL shaders by visual subject, technique, title, or keywords.",
     "inputSchema": _schema({
         "query": _string("Search text, for example liquid metal or raymarching."),
         "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 8},
         "kind": _string("Optional library kind filter."),
         "collection": _string("Optional library collection filter.")}, ("query",))},
    {"name": "shader_inspect",
     "description": "Inspect a shader and optionally return its original source code.",
     "inputSchema": _schema({
         "shader_id": _string("Exact shader ID returned by shader_search."),
         "include_source": {"type": "boolean", "default": False}}, ("shader_id",))},
    {"name": "shader_export",
     "description": "Export a shader into a new project directory inside the configured workspace. "
                    "Existing destinations are not overwritten.",
     "inputSchema": _schema({
         "shader_id": _string("Exact shader ID returned by shader_search."),
         "output_dir": _string("Destination path, relative to the workspace or absolute inside it.")
     }, ("shader_id", "output_dir"))},
    {"name": "shader_project_read",
     "description": "Read an exported project's current GLSL, source SHA-256, revision, "
                    "settings and build state before editing it.",
     "inputSchema": _schema({
         "project_dir": _string("Existing exported project inside the workspace.")
     }, ("project_dir",))},
    {"name": "shader_project_update",
     "description": "Save edited GLSL or persistent settings in an exported project. "
                    "Requires the current source SHA-256, saves a previous-version snapshot, "
                    "and marks HTML/validation stale. It does not compile or render.",
     "inputSchema": _schema({
         "project_dir": _string("Existing exported project inside the workspace."),
         "expected_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$",
                             "description": "Current source_sha256 from shader_project_read."},
         "fragment_source": {"type": "string", "minLength": 1, "maxLength": 2097152,
                             "description": "Complete replacement main.frag text, at most 2 MiB UTF-8."},
         "settings": SETTINGS_SCHEMA
     }, ("project_dir", "expected_sha256"))},
    {"name": "shader_build",
     "description": "Build a local shader project inside the configured workspace.",
     "inputSchema": _schema({
         "project_dir": _string("Project directory inside the workspace.")
     }, ("project_dir",))},
    {"name": "shader_render",
     "description": "Render one fixed-time PNG from an exported project in real Chromium/WebGL2 "
                    "and save a source-bound JSON report. Requires installed Playwright/Chromium; "
                    "unavailable execution is not_run. Size/time overrides affect this capture only.",
     "inputSchema": _schema({
         "project_dir": _string("Existing exported project inside the workspace."),
         "output_dir": _string("New or empty evidence directory inside the workspace, outside the project."),
         "width": {"type": "integer", "minimum": 1, "maximum": 4096},
         "height": {"type": "integer", "minimum": 1, "maximum": 4096},
         "time": {"type": "number", "minimum": 0, "maximum": 86400},
         "timeout": {"type": "integer", "minimum": 1, "maximum": 300, "default": 90}
     }, ("project_dir", "output_dir"))},
    {"name": "shader_validate",
     "description": "Validate a fragment shader file inside the configured workspace.",
     "inputSchema": _schema({
         "fragment_path": _string("Fragment file path inside the workspace.")
     }, ("fragment_path",))},
    {"name": "shader_doctor",
     "description": "Check the local shader library and available validation tools.",
     "inputSchema": _schema({})},
]
TOOL_SCHEMAS = {tool["name"]: tool["inputSchema"] for tool in TOOLS}


class AdapterError(Exception):
    def __init__(self, code: str, message: str, details: Any = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details


class UnknownTool(AdapterError):
    pass


class ArgumentError(AdapterError):
    pass


class RPCError(Exception):
    def __init__(self, code: int, message: str, data: Any = None):
        super().__init__(message)
        self.code, self.message, self.data = code, message, data


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


def _load_json(text: str) -> Any:
    return json.loads(text, object_pairs_hook=_no_duplicates,
                      parse_constant=_reject_constant)


def _error_payload(exc: Exception) -> dict[str, Any]:
    # shader_core.ShaderError has the same three public fields as AdapterError.
    if isinstance(exc, AdapterError) or all(
            hasattr(exc, name) for name in ("code", "message", "details")):
        error = {"code": str(exc.code), "message": str(exc.message)}
        if exc.details is not None:
            error["details"] = exc.details
    else:
        error = {"code": "TOOL_EXECUTION_ERROR",
                 "message": "The local tool failed.",
                 "details": {"exception": type(exc).__name__, "reason": str(exc)}}
    return {"error": error}


def _tool_result(value: Any, is_error: bool = False) -> dict[str, Any]:
    try:
        text = _json(value)
    except (TypeError, ValueError):
        text = _json({"error": {"code": "INVALID_TOOL_OUTPUT",
                                "message": "The tool returned non-JSON data."}})
        is_error = True
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _validate_arguments(name: str, arguments: Any) -> None:
    if not isinstance(name, str) or name not in TOOL_SCHEMAS:
        raise UnknownTool("UNKNOWN_TOOL", "Unknown shader tool.", {"name": name})
    _validate_value(arguments, TOOL_SCHEMAS[name], "arguments")
    paired = arguments.get("settings", {}) if name == "shader_project_update" else arguments
    if ("width" in paired) != ("height" in paired):
        raise ArgumentError("INVALID_ARGUMENTS", "width and height must be supplied together.")
    if name == "shader_project_update" and not {"fragment_source", "settings"}.intersection(arguments):
        raise ArgumentError("INVALID_ARGUMENTS", "Supply fragment_source, settings, or both.")


def _validate_value(value: Any, rule: dict[str, Any], path: str) -> None:
    """Validate the JSON-schema subset used by these fixed local tool declarations."""
    def fail(message: str) -> None:
        raise ArgumentError("INVALID_ARGUMENTS", f"{path}: {message}", {"argument": path})

    if "anyOf" in rule:
        for candidate in rule["anyOf"]:
            try:
                _validate_value(value, candidate, path)
                return
            except ArgumentError:
                pass
        fail("must be a finite number, boolean, or numeric vector.")
    kind = rule.get("type")
    if kind == "object":
        if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
            fail("must be an object with string keys.")
        properties = rule.get("properties", {})
        missing = sorted(set(rule.get("required", [])) - set(value))
        unknown = sorted(set(value) - set(properties))
        additional = rule.get("additionalProperties", True)
        if missing or (unknown and additional is False):
            fail(f"unknown keys {unknown if additional is False else []}; missing keys {missing}.")
        if len(value) > rule.get("maxProperties", math.inf):
            fail("contains too many properties.")
        for key, item in value.items():
            name_rule = rule.get("propertyNames", {})
            pattern = name_rule.get("pattern")
            if len(key) > name_rule.get("maxLength", math.inf) or (pattern and re.fullmatch(pattern, key) is None):
                fail(f"invalid property name {key!r}.")
            subrule = properties.get(key, additional if isinstance(additional, dict) else None)
            if subrule is not None:
                _validate_value(item, subrule, f"{path}.{key}")
    elif kind == "array":
        if not isinstance(value, list) or not rule.get("minItems", 0) <= len(value) <= rule.get("maxItems", math.inf):
            fail("must be a numeric vector with a supported length.")
        for index, item in enumerate(value):
            _validate_value(item, rule["items"], f"{path}[{index}]")
    elif kind == "string":
        if not isinstance(value, str) or not value.strip():
            fail("must be a nonempty string.")
        if not rule.get("minLength", 0) <= len(value) <= rule.get("maxLength", math.inf):
            fail("string length is outside the supported range.")
        if "pattern" in rule and re.fullmatch(rule["pattern"], value) is None:
            fail("string format does not match the schema.")
    elif kind in ("number", "integer"):
        try:
            finite = type(value) in (int, float) and math.isfinite(value)
        except OverflowError:
            finite = False
        if not finite or (kind == "integer" and type(value) is not int):
            fail(f"must be a finite {kind}.")
        if not rule.get("minimum", -math.inf) <= value <= rule.get("maximum", math.inf):
            fail("number is outside the supported range.")
    elif kind == "boolean":
        if type(value) is not bool:
            fail("must be a boolean.")
    else:
        raise RuntimeError(f"Unsupported internal schema type: {kind}")


class ToolRunner:
    """One constrained handler shared by MCP and function-call hosts."""

    def __init__(self, source_root: str | None = None, cache_dir: str | None = None,
                 offline: bool = False, workspace: str | Path = "."):
        self.workspace = Path(workspace).expanduser().resolve(strict=True)
        if not self.workspace.is_dir():
            raise ValueError("--workspace must name an existing directory.")
        self.config = {"source_root": source_root, "cache_dir": cache_dir,
                       "offline": offline}
        self._library = None

    def _local_path(self, value: str) -> str:
        try:
            path = Path(value).expanduser()
            path = path if path.is_absolute() else self.workspace / path
            resolved = path.resolve()
            resolved.relative_to(self.workspace)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ArgumentError(
                "PATH_OUTSIDE_WORKSPACE",
                "Project paths must resolve inside the configured workspace.",
                {"path": value, "workspace": str(self.workspace)}) from exc
        if any(part.is_symlink() for part in (path, *path.parents)):
            raise ArgumentError("PATH_SYMLINK", "Project paths must not traverse symbolic links.",
                                {"path": value})
        return str(path)

    def call(self, name: str, arguments: Any) -> Any:
        _validate_arguments(name, arguments)
        args = dict(arguments)
        for field in ("output_dir", "project_dir", "fragment_path"):
            if field in args:
                args[field] = self._local_path(args[field])
        # Source/cache configuration comes only from the host's startup flags.
        # Keep incidental Python output from the core off the protocol stream.
        with redirect_stdout(sys.stderr):
            if self._library is None:
                from shader_core import ShaderLibrary
                self._library = ShaderLibrary(**self.config)
            method = getattr(self._library, name.removeprefix("shader_"))
            return method(**args)


def invoke(runner: ToolRunner, name: Any, arguments: Any,
           rpc_version: str | None = None) -> dict[str, Any]:
    try:
        value = runner.call(name, arguments)
        return _tool_result(value, isinstance(value, dict) and value.get("status") in ("failed", "not_run"))
    except UnknownTool as exc:
        if rpc_version is not None:
            raise RPCError(-32602, exc.message, exc.details) from exc
        return _tool_result(_error_payload(exc), True)
    except ArgumentError as exc:
        if rpc_version == "2025-03-26":
            raise RPCError(-32602, exc.message, exc.details) from exc
        return _tool_result(_error_payload(exc), True)
    except Exception as exc:
        return _tool_result(_error_payload(exc), True)


def _allowed_params(params: dict[str, Any], allowed: set[str]) -> None:
    unknown = sorted(set(params) - allowed - {"_meta"})
    if unknown:
        raise RPCError(-32602, "Unknown method parameters.", {"unknown": unknown})


def _implementation(value: Any, field: str) -> None:
    if not isinstance(value, dict) or any(
            not isinstance(value.get(key), str) or not value[key]
            for key in ("name", "version")):
        raise RPCError(-32602, f"{field} requires string name and version.")


class MCPServer:
    def __init__(self, runner: ToolRunner):
        self.runner = runner
        self.legacy_version: str | None = None
        self.legacy_ready = False

    def error(self, exc: RPCError, request_id: Any = MISSING,
              modern: bool = False) -> dict[str, Any]:
        response: dict[str, Any] = {"jsonrpc": "2.0",
                                    "error": {"code": exc.code, "message": exc.message}}
        if request_id is not MISSING:
            response["id"] = request_id
        elif self.legacy_version is not None and not modern:
            response["id"] = None
        if exc.data is not None:
            response["error"]["data"] = exc.data
        return response

    def _modern_version(self, params: dict[str, Any]) -> str:
        meta = params.get("_meta")
        if not isinstance(meta, dict):
            raise RPCError(-32602, "Modern requests require params._meta.")
        if not isinstance(meta.get(VERSION_KEY), str) or not isinstance(
                meta.get(CAPABILITIES_KEY), dict):
            raise RPCError(-32602, "Every modern request requires protocolVersion "
                           "and clientCapabilities metadata.")
        if CLIENT_INFO_KEY in meta:
            _implementation(meta[CLIENT_INFO_KEY], CLIENT_INFO_KEY)
        version = meta[VERSION_KEY]
        if version in LEGACY_VERSIONS:
            raise RPCError(-32602, "This legacy revision requires initialize, "
                           "not per-request version metadata.")
        if version != MODERN_VERSION:
            raise RPCError(-32022, "Unsupported protocol version",
                           {"supported": list(SUPPORTED_VERSIONS), "requested": version})
        return version

    def _initialize(self, params: dict[str, Any]) -> dict[str, Any]:
        _allowed_params(params, {"protocolVersion", "capabilities", "clientInfo"})
        if self.legacy_version is not None:
            raise RPCError(-32600, "This legacy connection is already initialized.")
        requested = params.get("protocolVersion")
        if not isinstance(requested, str) or not requested:
            raise RPCError(-32602, "protocolVersion must be a nonempty string.")
        if not isinstance(params.get("capabilities"), dict):
            raise RPCError(-32602, "capabilities must be an object.")
        _implementation(params.get("clientInfo"), "clientInfo")
        self.legacy_version = requested if requested in LEGACY_VERSIONS else LEGACY_VERSIONS[0]
        return {"protocolVersion": self.legacy_version,
                "capabilities": {"tools": {}}, "serverInfo": dict(SERVER_INFO)}

    def _dispatch(self, method: str, params: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        meta = params.get("_meta", {})
        if "_meta" in params and not isinstance(meta, dict):
            raise RPCError(-32602, "_meta must be an object.")
        modern = isinstance(meta, dict) and bool(MODERN_KEYS.intersection(meta))
        if method == "initialize" and not modern:
            return self._initialize(params), False
        if method == "ping" and not modern:
            _allowed_params(params, set())
            return {}, False
        if modern:
            version = self._modern_version(params)
        elif self.legacy_version is not None and method != "server/discover":
            if not self.legacy_ready:
                raise RPCError(-32600, "Send notifications/initialized before tool requests.")
            version = self.legacy_version
        else:
            version = self._modern_version(params)
            modern = True
        if method == "server/discover" and modern:
            _allowed_params(params, set())
            result = {"supportedVersions": list(SUPPORTED_VERSIONS),
                      "capabilities": {"tools": {}}}
        elif method == "tools/list":
            _allowed_params(params, {"cursor"})
            if "cursor" in params:
                raise RPCError(-32602, "Invalid cursor: this fixed tool list is not paginated.")
            result = {"tools": TOOLS}
        elif method == "tools/call":
            _allowed_params(params, {"name", "arguments"})
            if not isinstance(params.get("name"), str) or not isinstance(
                    params.get("arguments", {}), dict):
                raise RPCError(-32602, "tools/call requires a string name and object arguments.")
            result = invoke(self.runner, params["name"], params.get("arguments", {}), version)
        else:
            raise RPCError(-32601, "Method not found.", {"method": method})
        return result, modern

    def _one(self, message: Any) -> dict[str, Any] | None:
        request_id = MISSING
        modern = False
        try:
            if not isinstance(message, dict):
                raise RPCError(-32600, "A JSON-RPC message must be an object.")
            supplied_params = message.get("params", {})
            if isinstance(supplied_params, dict):
                supplied_meta = supplied_params.get("_meta", {})
                modern = isinstance(supplied_meta, dict) and bool(
                    MODERN_KEYS.intersection(supplied_meta))
            if "id" in message and type(message["id"]) in (str, int):
                request_id = message["id"]
            if message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
                raise RPCError(-32600, "Invalid JSON-RPC request.")
            if "id" in message and request_id is MISSING:
                raise RPCError(-32600, "Request id must be a string or integer, never null.")
            if request_id is MISSING:
                # Notifications never execute tools and never receive responses.
                if (message["method"] == "notifications/initialized"
                        and self.legacy_version is not None
                        and not modern
                        and isinstance(message.get("params", {}), dict)):
                    self.legacy_ready = True
                return None
            params = message.get("params", {})
            if not isinstance(params, dict):
                raise RPCError(-32602, "params must be an object.")
            result, modern = self._dispatch(message["method"], params)
            if modern:
                result = dict(result, resultType="complete",
                              _meta={SERVER_INFO_KEY: dict(SERVER_INFO)})
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except RPCError as exc:
            return self.error(exc, request_id, modern)
        except Exception:
            return self.error(RPCError(-32603, "Internal protocol error."), request_id, modern)

    def handle(self, message: Any) -> Any:
        if not isinstance(message, list):
            return self._one(message)
        # Receiving batches is mandatory only for the March 2025 revision.
        if not message or self.legacy_version != "2025-03-26":
            return self.error(RPCError(-32600, "Batches require an initialized "
                                      "2025-03-26 connection."))
        responses = []
        for item in message:
            if isinstance(item, dict) and (
                    item.get("method") == "initialize"
                    or (isinstance(item.get("params"), dict)
                        and isinstance(item["params"].get("_meta"), dict)
                        and MODERN_KEYS.intersection(item["params"]["_meta"]))):
                request_id = item.get("id", MISSING)
                if type(request_id) not in (str, int):
                    request_id = MISSING
                response = self.error(RPCError(-32600, "initialize and modern requests "
                                               "cannot be batched."), request_id)
                if "id" not in item:
                    response = None
            else:
                response = self._one(item)
            if response is not None:
                responses.append(response)
        return responses or None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", help="Host-configured local GLSL source checkout.")
    parser.add_argument("--cache-dir", help="Host-configured source cache directory.")
    parser.add_argument("--offline", action="store_true", help="Disable source downloads.")
    parser.add_argument("--workspace", default=".", help="Project access boundary (default: cwd).")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--tools-json", action="store_true", help="Print function tool schemas.")
    modes.add_argument("--call-json", action="store_true",
                       help="Read one {name,arguments} object and print a tool result.")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.tools_json:
        print(_json([{"type": "function",
                      "function": {"name": tool["name"], "description": tool["description"],
                                   "parameters": tool["inputSchema"]}} for tool in TOOLS]))
        return 0
    try:
        runner = ToolRunner(args.source_root, args.cache_dir, args.offline, args.workspace)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Cannot start shader tools: {exc}", file=sys.stderr)
        return 2
    stream = getattr(sys.stdin, "buffer", sys.stdin)
    if args.call_json:
        try:
            raw = stream.read()
            call = _load_json(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
            if not isinstance(call, dict) or set(call) - {"name", "arguments"} or "name" not in call:
                raise ArgumentError("INVALID_ARGUMENTS",
                                    "Expected one object with name and optional arguments.")
            result = invoke(runner, call["name"], call.get("arguments", {}))
        except (UnicodeError, ValueError, RecursionError, ArgumentError) as exc:
            result = _tool_result(_error_payload(exc), True)
        print(_json(result))
        return 1 if result["isError"] else 0
    server = MCPServer(runner)
    for raw in stream:
        try:
            line = raw.decode("utf-8") if isinstance(raw, bytes) else raw
            if not line.strip():
                continue
            response = server.handle(_load_json(line))
        except (UnicodeError, ValueError, RecursionError):
            response = server.error(RPCError(-32700, "Parse error."))
        if response is not None:
            print(_json(response), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BrokenPipeError:
        raise SystemExit(0)
    except KeyboardInterrupt:
        raise SystemExit(130)
