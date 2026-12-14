# Client integration

The same skill folder and Python core can be used by different model hosts. The host must supply filesystem/process access, stdio MCP, or a function-call execution loop. Version 1.1 includes project read/update and fixed-frame PNG tools, so a tool-only host can perform the full edit/render cycle. Automatic rendering additionally requires Playwright and its Chromium binary. The strings “Opus 5.5”, “Astra 6.3” and “DeepSeek 12.14” are user-selected model labels here; obtain the actual provider model ID from the chosen client. Do not invent an API identifier.

## Native Skills

Install the complete `koryao-shader-studio` folder. It includes `SKILL.md`, `scripts`, `assets`, `references` and `agents`.

For Claude Code, place the folder under `.claude/skills/` in a project or `~/.claude/skills/` for user-wide use. Invoke `/koryao-shader-studio` or ask for a matching shader task. Other Agent Skills hosts can load the same instructions and supporting files according to their installation mechanism.

For ChatGPT/Codex, use the installed personal skill when present. A separate Astra-based client still needs its own skill/tool integration; installation into ChatGPT does not configure an unrelated client.

Official references: [Agent Skills specification](https://agentskills.io/specification), [Claude Code skills](https://code.claude.com/docs/en/skills), [client implementation](https://agentskills.io/client-implementation/adding-skills-support).

## Local stdio MCP

Create the working directory first. Replace every example path with a real absolute path. On Windows, use the actual Python executable and escaped backslashes or forward slashes in JSON.

```json
{
  "mcpServers": {
    "koryao-shader-studio": {
      "command": "/absolute/path/to/python3",
      "args": [
        "/absolute/path/to/koryao-shader-studio/scripts/mcp_server.py",
        "--workspace", "/absolute/path/to/shader-projects",
        "--source-root", "/absolute/path/to/glsl-studies"
      ]
    }
  }
}
```

Omit `--source-root` to use the verified public source cache; add `--offline` when the checkout/cache is complete. Source and cache locations are server startup configuration. Models may select only project paths within `--workspace`, including relative paths. Keep the source checkout outside the project workspace where practical.

For Claude Code, the equivalent command is:

```bash
claude mcp add --transport stdio koryao-shader-studio -- /absolute/python3 /absolute/koryao-shader-studio/scripts/mcp_server.py --workspace /absolute/shader-projects --source-root /absolute/glsl-studies
```

The server uses newline-delimited UTF-8 JSON-RPC over stdio; stdout contains protocol messages only. Supported protocol versions:

| Version | Implemented lifecycle |
|---|---|
| `2026-07-28` | Per-request protocol metadata, `server/discover`, tool listing/calling and complete results. |
| `2025-11-25` | Initialize/initialized lifecycle, tool listing/calling and ping. |
| `2025-03-26` | Legacy lifecycle and its JSON-RPC batch handling. |

Capabilities are limited to ten tools. There is no HTTP listener, model sampling, prompts, resources or background task scheduler. If a client expects another version or transport, use the CLI/function bridge or add and test an explicit adapter.

| Task | Tool |
|---|---|
| Inspect inventory and local dependencies | `shader_stats`, `shader_doctor` |
| Find and inspect original works | `shader_search`, `shader_inspect` |
| Create an attributed project | `shader_export` |
| Read the current project and save a guarded edit | `shader_project_read`, `shader_project_update` |
| Generate HTML, capture a PNG, or run the compiler | `shader_build`, `shader_render`, `shader_validate` |

Read [project-editing.md](project-editing.md) for source hashes, snapshots, persistent settings and rendering dependencies. Project editing is scoped to an exported `main.frag` and supported settings; it does not provide unrestricted filesystem writes. All project/capture paths are checked against `--workspace`. Missing browser execution returns `not_run` with `isError: true` and no PNG; the report explains the missing dependency.

Official references: [Claude Code MCP](https://code.claude.com/docs/en/mcp), [MCP 2026 specification](https://modelcontextprotocol.io/specification/2026-07-28/basic/index), [MCP 2025 lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle).

## Function calling / DeepSeek-compatible hosts

Produce OpenAI-style function declarations:

```bash
python3 /absolute/koryao-shader-studio/scripts/mcp_server.py --tools-json
```

Pass the returned list as the API request's `tools` value. When the model returns a function call, the application—not the model—executes it. Send its function name and parsed arguments to the one-shot bridge:

```python
import json
import subprocess

request = {
    "name": "shader_search",
    "arguments": {"query": "齿轮", "limit": 3}
}
result = subprocess.run(
    [python_executable, server_script,
     "--workspace", workspace,
     "--source-root", source_checkout,
     "--call-json"],
    input=json.dumps(request, ensure_ascii=False),
    text=True, encoding="utf-8", capture_output=True,
    check=False,
)
tool_result = json.loads(result.stdout)
```

Return that JSON text as the tool message associated with the original `tool_call_id`, then ask the model for the next step. Preserve all tool calls and IDs if a response contains several. Use an argument list; never concatenate model arguments into a shell command. The bridge exits 0 for success and 1 for a tool error, with `content`/`isError` in its JSON result.

The API key and model selection stay in the host application. This package neither stores nor requests them. [DeepSeek's official Tool Calls guide](https://api-docs.deepseek.com/guides/tool_calls/) describes the surrounding execution loop.

## Acceptance in a new client

Ask the client to search for a gear, inspect one candidate, export a new project, read its source/hash, make a requested small edit, save it through `shader_project_update`, and render a fixed PNG. Confirm that it actually calls tools, uses the returned ID/hash, preserves attribution, saves a previous-version snapshot, and reports compiler/browser unavailability accurately. Inspect the real image and source-bound report. A protocol smoke test does not establish the quality of a particular model's design decisions or verify a named provider client.
