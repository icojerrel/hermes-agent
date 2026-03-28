# CLAUDE.md — Hermes Agent Codebase Guide

AI assistant reference for the `hermes-agent` repository. For more detail on any topic, see `AGENTS.md` (AI-focused dev guide) and `CONTRIBUTING.md` (full contributor guide).

---

## What Is This Project?

**Hermes Agent** (by Nous Research) is a self-improving AI agent with:
- A full terminal TUI (prompt_toolkit + Rich)
- A messaging gateway (Telegram, Discord, Slack, WhatsApp, Signal, Email, Matrix)
- A self-improving skills system (procedural memory, hub install, agent-created)
- 40+ tools (terminal, file, web, browser, vision, code execution, delegation, MCP)
- Six terminal backends: local, Docker, SSH, Modal, Daytona, Singularity
- Built-in cron scheduler, RL training environments, and batch trajectory generation

**Language:** Python 3.11+
**Package manager:** `uv`
**Entry point:** `hermes_cli/main.py` → `hermes` CLI command
**Version:** `0.4.0` (see `pyproject.toml`)

---

## Development Environment

```bash
# Always activate venv before running anything
source venv/bin/activate

# Install (all extras + dev deps)
uv venv venv --python 3.11
uv pip install -e ".[all,dev]"

# Run tests
python -m pytest tests/ -q              # Full suite (~3000 tests, ~3 min)
python -m pytest tests/ -q -x          # Stop on first failure
python -m pytest tests/tools/ -q       # Specific subdirectory
```

Tests run with `-n auto` (parallel via pytest-xdist) and skip `integration` markers by default (those require live API keys).

**User config lives at `~/.hermes/`** — never hardcode these paths in code or tests (see `tests/conftest.py` `_isolate_hermes_home` autouse fixture which redirects `HERMES_HOME` to a temp dir).

---

## Repository Structure

```
hermes-agent/
├── run_agent.py          # AIAgent class — core conversation loop
├── model_tools.py        # Tool orchestration, _discover_tools()
├── toolsets.py           # Toolset definitions, _HERMES_CORE_TOOLS
├── cli.py                # HermesCLI class — interactive CLI (prompt_toolkit)
├── hermes_state.py       # SessionDB — SQLite with FTS5 session search
├── hermes_constants.py   # Shared constants
├── hermes_time.py        # Time utilities
├── utils.py              # Misc shared utilities
│
├── agent/                # Agent internals
│   ├── prompt_builder.py     # System prompt assembly
│   ├── context_compressor.py # Auto context compression (summarization)
│   ├── prompt_caching.py     # Anthropic prompt caching
│   ├── auxiliary_client.py   # Aux LLM client (vision, summarization)
│   ├── model_metadata.py     # Context lengths, token estimation
│   ├── models_dev.py         # models.dev registry integration
│   ├── display.py            # KawaiiSpinner, tool output formatting
│   ├── skill_commands.py     # Skill slash commands (CLI + gateway shared)
│   └── trajectory.py         # Trajectory saving helpers
│
├── hermes_cli/           # CLI subcommands and setup
│   ├── main.py           # Entry point — all `hermes` subcommands
│   ├── config.py         # DEFAULT_CONFIG, OPTIONAL_ENV_VARS, migration
│   ├── commands.py       # Central slash command registry (CommandDef)
│   ├── callbacks.py      # Terminal callbacks (clarify, sudo, approval)
│   ├── setup.py          # Interactive setup wizard
│   ├── skin_engine.py    # Data-driven CLI theming
│   ├── skills_config.py  # `hermes skills` — enable/disable skills
│   ├── tools_config.py   # `hermes tools` — enable/disable tools
│   ├── skills_hub.py     # `/skills` slash command (search, browse, install)
│   ├── models.py         # Model catalog, provider model lists
│   ├── model_switch.py   # /model switch pipeline (CLI + gateway)
│   └── auth.py           # Provider credential resolution
│
├── tools/                # Tool implementations (self-registering)
│   ├── registry.py           # Central tool registry
│   ├── approval.py           # Dangerous command detection
│   ├── terminal_tool.py      # Terminal orchestration + backends
│   ├── file_operations.py    # File read/write/search/patch
│   ├── web_tools.py          # Web search/extract
│   ├── browser_tool.py       # Browserbase automation
│   ├── code_execution_tool.py# Sandboxed Python execution
│   ├── delegate_tool.py      # Subagent spawning
│   ├── mcp_tool.py           # MCP client
│   ├── vision_tools.py       # Image analysis
│   ├── memory_tool.py        # Persistent memory
│   ├── todo_tool.py          # Agent-level todo (intercepted before registry)
│   ├── session_search_tool.py# FTS5 session search
│   ├── cronjob_tools.py      # Cron scheduling
│   └── environments/         # Terminal backends (local, docker, ssh, modal, daytona, singularity)
│
├── gateway/              # Messaging gateway
│   ├── run.py            # GatewayRunner — platform lifecycle, message routing
│   ├── session.py        # Session store + conversation persistence
│   ├── config.py         # Platform config resolution
│   └── platforms/        # telegram, discord, slack, whatsapp, signal, email, matrix, etc.
│
├── skills/               # Bundled skills (shipped to ~/.hermes/skills/)
├── optional-skills/      # Official but not auto-activated skills
├── cron/                 # Cron scheduler (jobs.py, scheduler.py)
├── acp_adapter/          # ACP server (VS Code / Zed / JetBrains)
├── environments/         # RL training environments (Atropos)
├── tests/                # pytest suite (~3000 tests)
├── scripts/              # install.sh, install.ps1, whatsapp-bridge/
├── website/              # Docs site source
├── AGENTS.md             # Detailed AI dev guide (read this too)
├── CONTRIBUTING.md       # Full contributor guide
└── pyproject.toml        # Project metadata, deps, test config
```

---

## Core Architecture

### File Dependency Chain

```
tools/registry.py  (no deps — imported by all tool files)
       ↑
tools/*.py  (each calls registry.register() at import time)
       ↑
model_tools.py  (imports tools/registry + triggers _discover_tools())
       ↑
run_agent.py, cli.py, batch_runner.py, environments/
```

### Agent Loop (`run_agent.py` → `AIAgent.run_conversation()`)

Entirely synchronous:
```
User message
  → Build system prompt (prompt_builder.py)
  → Call LLM (OpenAI-compatible API via openai SDK)
  → If tool_calls: execute via registry.dispatch(), append results, loop
  → If text response: persist session to DB, return final_response
  → Context compression if approaching token limit (context_compressor.py)
```

Messages follow OpenAI format: `{"role": "system|user|assistant|tool", ...}`. Reasoning content stored in `assistant_msg["reasoning"]`.

### Key Design Patterns

- **Self-registering tools**: Each `tools/*.py` calls `registry.register()` at import time. `model_tools._discover_tools()` triggers this by importing all tool modules.
- **Toolset grouping**: Tools grouped into named toolsets (`web`, `terminal`, `file`, `browser`, etc.) enabled/disabled per platform.
- **Session persistence**: SQLite via `hermes_state.py` with FTS5 full-text search + JSON logs in `~/.hermes/sessions/`.
- **Ephemeral injection**: System prompts and prefill messages are injected at API call time — never persisted to DB or logs.
- **Provider abstraction**: Works with any OpenAI-compatible API; provider resolved at init (Nous Portal OAuth, OpenRouter, custom endpoint).

---

## How to Add Things

### Adding a Tool

Requires changes in **3 files**:

**1. `tools/your_tool.py`:**
```python
import json
from tools.registry import registry

def your_tool(param: str, task_id: str = None) -> str:
    return json.dumps({"result": "..."})

registry.register(
    name="your_tool",
    toolset="your_toolset",
    schema={"type": "function", "function": {"name": "your_tool", "description": "...", "parameters": {...}}},
    handler=lambda args, **kw: your_tool(**args, task_id=kw.get("task_id")),
    check_fn=lambda: True,   # return False if deps unavailable
)
```

**2. `model_tools.py`** — add `"tools.your_tool"` to the `_modules` list in `_discover_tools()`.

**3. `toolsets.py`** — add to `_HERMES_CORE_TOOLS` (all platforms) or a new toolset definition.

All handlers **must return a JSON string**. Agent-level tools (todo, memory) are intercepted by `run_agent.py` before `handle_function_call()` — see `todo_tool.py`.

### Adding a Slash Command

**1. `hermes_cli/commands.py`** — add a `CommandDef` to `COMMAND_REGISTRY`:
```python
CommandDef("mycommand", "Description", "Session", aliases=("mc",), args_hint="[arg]")
```

**2. `cli.py` `HermesCLI.process_command()`** — add handler:
```python
elif canonical == "mycommand":
    self._handle_mycommand(cmd_original)
```

**3. `gateway/run.py`** — add handler if available in messaging platforms.

Adding an alias only requires updating the `aliases` tuple on the `CommandDef` — dispatch, help, Telegram menu, Slack, and autocomplete all update automatically.

### Adding a Skill

Skills live in `skills/<category>/<name>/` with a `SKILL.md` file. Frontmatter example:
```yaml
---
name: my-skill
description: Brief description
version: 1.0.0
author: Name
platforms: [linux, macos]    # omit for all platforms
metadata:
  hermes:
    tags: [Category, Keywords]
    requires_toolsets: [terminal]       # only show when terminal available
    fallback_for_toolsets: [web]        # only show when web toolset unavailable
---
```

Optional: `scripts/` subdirectory for helper scripts. Test with:
```bash
hermes --toolsets skills -q "Use the X skill to do Y"
```

### Adding Configuration

**config.yaml option:**
1. Add to `DEFAULT_CONFIG` in `hermes_cli/config.py`
2. Bump `_config_version` (currently `5`) to trigger migration for existing users

**`.env` variable:**
1. Add to `OPTIONAL_ENV_VARS` in `hermes_cli/config.py`:
```python
"NEW_API_KEY": {"description": "...", "prompt": "Display name", "url": "https://...", "password": True, "category": "tool"}
```

---

## Important Policies

### Prompt Caching Must Not Break
**Do NOT** alter past context mid-conversation, change toolsets mid-conversation, or reload memories/rebuild system prompts mid-conversation. Cache-breaking forces dramatically higher costs. The ONLY legitimate context alteration is during context compression.

### Working Directory
- **CLI**: `os.getcwd()` (current directory at launch)
- **Messaging gateway**: `MESSAGING_CWD` env var (default: home directory)

### Cross-Platform Compatibility
- `termios`/`fcntl` are Unix-only — always catch `ImportError` and `NotImplementedError`
- Use `pathlib.Path` for all file paths (never string concatenation with `/`)
- `os.setsid()`, `os.killpg()` differ on Windows — use `platform.system()` checks
- Handle Windows `.env` encoding: catch `UnicodeDecodeError`, retry with `encoding="latin-1"`

### Security
- Always use `shlex.quote()` when interpolating user input into shell commands
- Resolve symlinks with `os.path.realpath()` before path-based access control checks
- Never log secrets (API keys, tokens, passwords)
- Catch broad exceptions around tool execution — a single tool failure must not crash the agent loop
- `execute_code` sandbox strips API keys from the child process environment

---

## Known Pitfalls

| Problem | Rule |
|---------|------|
| Interactive menus | **Never use `simple_term_menu`** — rendering bugs in tmux/iTerm2. Use `curses` (stdlib). See `hermes_cli/tools_config.py` |
| Spinner/display ANSI | **Never use `\033[K`** (erase-to-EOL) — leaks as `?[K` under prompt_toolkit. Use space-padding: `f"\r{line}{' ' * pad}"` |
| `_last_resolved_tool_names` global | Process-global in `model_tools.py`. `delegate_tool._run_single_child()` saves/restores it around subagent execution. New readers must account for this |
| Cross-tool schema references | **Never hardcode tool names from other toolsets in schema descriptions** — those tools may be unavailable. Use dynamic post-processing in `model_tools.get_tool_definitions()` instead |
| Tests writing to `~/.hermes/` | **Never hardcode `~/.hermes/` in tests** — `_isolate_hermes_home` autouse fixture in `tests/conftest.py` redirects `HERMES_HOME` to a temp dir |
| `DO NOT use \033[K` | See spinner/display ANSI row above |

---

## Commit Conventions

We use [Conventional Commits](https://www.conventionalcommits.org/):

```
<type>(<scope>): <description>
```

Types: `fix`, `feat`, `docs`, `test`, `refactor`, `chore`
Scopes: `cli`, `gateway`, `tools`, `skills`, `agent`, `install`, `security`, `whatsapp`, etc.

Examples:
```
fix(cli): prevent crash in save_config_value when model is a string
feat(gateway): add WhatsApp multi-user session isolation
fix(security): prevent shell injection in sudo password piping
test(tools): add unit tests for file_operations
```

---

## Testing

```bash
source venv/bin/activate
python -m pytest tests/ -q                          # Full suite
python -m pytest tests/test_model_tools.py -q       # Toolset resolution
python -m pytest tests/test_cli_init.py -q          # CLI config loading
python -m pytest tests/gateway/ -q                  # Gateway tests
python -m pytest tests/tools/ -q                    # Tool-level tests
python -m pytest tests/ -q -m integration           # Integration tests (needs API keys)
```

Always run the full suite before pushing changes. CI runs via `.github/workflows/tests.yml`.

---

## Skill vs. Tool Decision Guide

> **Almost always: make it a skill.**

| Make it a **Skill** | Make it a **Tool** |
|---------------------|--------------------|
| Can be expressed as instructions + shell/web calls | Needs Python integration, auth flows, or multi-component harness management |
| Wraps a CLI or public API | Needs to handle binary data, streaming, or real-time events |
| Best-effort LLM interpretation is acceptable | Must execute precisely every time |
| Examples: git workflows, Docker management, arXiv search | Examples: browser automation (Browserbase sessions), TTS (audio encoding), vision (base64 images) |

Bundled skills (`skills/`) ship with every install — must be broadly useful. Official but optional skills go in `optional-skills/`. Niche/community skills belong in the Skills Hub.

---

## Skin/Theme System

Skins are **pure data** — no code changes needed for new skins. `hermes_cli/skin_engine.py` provides:
- `init_skin_from_config()` — called at CLI startup
- `get_active_skin()` / `set_active_skin(name)` — cached lookup / runtime switch
- `load_skin(name)` — user skins first (`~/.hermes/skins/*.yaml`), then built-ins, then `default`

Built-in skins: `default` (Hermes gold/kawaii), `ares` (crimson/bronze), `mono` (grayscale), `slate` (cool blue).

To add a built-in skin: add entry to `_BUILTIN_SKINS` dict in `skin_engine.py`.
To use a custom skin: create `~/.hermes/skins/<name>.yaml`, activate with `/skin <name>`.

---

## CI / Workflows

| File | Purpose |
|------|---------|
| `.github/workflows/tests.yml` | Main test suite |
| `.github/workflows/supply-chain-audit.yml` | Dependency security audit |
| `.github/workflows/docs-site-checks.yml` | Documentation site checks |
| `.github/workflows/deploy-site.yml` | Deploy docs site |
| `.github/workflows/nix.yml` | Nix build check |

Integration tests (`-m integration`) are excluded from CI by default — they require live API keys.
