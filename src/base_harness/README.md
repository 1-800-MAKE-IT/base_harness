# The library, package by package

Imports go downwards only: a package may import from lower layers, never from its own or a
higher one (the two exceptions are `types` -> `errors` and `tool_library` -> `tools`).

| Layer | Package | What it owns |
|---|---|---|
| 6 | `composition` | `open_harness`: turns settings into opened collaborators and closes them |
| 5 | [`agents`](agents/README.md) | The agent classes, their shared loop, the gate, delegation |
| 4 | [`skills`](skills/README.md) | `SKILL.md` files and the `load_skill` tool |
| 3 | `models` | `ClaudeModelClient`: the one place a model is called |
| 3 | [`prompts`](prompts/README.md) | Jinja templates and prompt versioning |
| 3 | [`tools`](tools/README.md) | Defining, registering, binding and running tools |
| 3 | `tool_library` | The tools the library ships (`sqlite_query`) |
| 2 | [`providers`](providers/README.md) | The Anthropic API and Bedrock clients, prices |
| 2 | [`observability`](observability/README.md) | Events, the trace, metrics, JSONL, logging |
| 2 | `runtime` | The run context, overrides and budget carried in `RunnableConfig` |
| 2 | `checkpointing` | Opens the LangGraph saver: none, memory or SQLite |
| 1 | `config` | The base settings models and the only YAML loader |
| 0 | `types`, `errors` | Custom types; the error catalogue |
| - | `prompt_templates` | The library's own templates (data) |
| - | `testing` | The fake Claude server; never imported by the library |

Each package's `__init__.py` docstring lists what it exports. `docs/contracts/` has the exact
API, and changes in the same commit as the code.
