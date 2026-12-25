# CLAUDE.md (base-harness)

Read before changing anything:
1. `.scratch/STATE.md` (local, git-ignored) if it exists: the current position and next actions.
2. `docs/plan.md`: principles, requirements and how a change is checked.
3. `docs/architecture.md`: how it works, and the coding rules (§9). The packages and their
   layers are in `src/base_harness/README.md`, the design decisions in `docs/blueprint.md`.
4. `docs/contracts/<package>.md`: the exact API of the package you touch. The contracts are
   the source of truth; update them in the same commit as any API change.

## Hard rules
- **Lean and deliberate (plan.md principle 0).** Every line of code has a cost. Each
  module, class, function, setting, event and test must trace to the brief, and must pass
  the big 3 questions:
  1. Worth its lines, or fluff nobody asked for?
  2. Does it fit with the other parts, with one clear owner?
  3. Is it the most elegant, reusable, simple and readable way?
  No "good idea fairy": nothing gets added because it might be useful. Don't overcorrect
  either: the custom observability, the custom types, and prompt templating and
  versioning stay, each at its leanest.
- Claude through the Anthropic API or Amazon Bedrock, chosen by the injected `ModelProvider`
  (official `anthropic` SDK clients, built only in `providers/`). Never OpenAI.
- **No live calls to either provider** without explicit user approval and cost limits. Tests use
  `base_harness.testing.FakeClaudeServer` (the real SDK against a local wire-compatible server)
  inside the root `conftest.py` safety net (`applied_fake_credentials()`); never weaken it.
  Keep tests lean: one sharp test per behaviour, no duplicate coverage; the fake server is
  feature-complete (no new protocol rules or features unless a package cannot be tested
  without them); every work package keeps an end-to-end test against the fake server.
- Model ids are neutral (`claude-opus-5-5`) everywhere outside `providers/`.
- **The plan is rigid.** `docs/blueprint.md` and `docs/contracts/` specify every file,
  name, behaviour and test. Implement exactly that. Anything missing or unclear: stop and
  ask, never improvise. Each subagent brief names its committed contract file as the whole
  specification.
- Out-of-the-box first (stdlib, Jinja, LangGraph, langchain_core, SDK retries). Build from
  scratch only where it buys extensibility: the error catalogue, custom types,
  observability and prompt versioning.
- Config is load-and-crash: `yaml.safe_load`, then strict, frozen Pydantic validation
  through `base_harness.config` (`load_settings`, `load_packaged_settings`,
  `validate_yaml_text`, `validate_settings`). A wrong config raises the raw error; there is
  no fault tolerance. Only `config/settings_loading.py` imports `yaml`. No environment
  interpolation, no type conversion, no override files: one named file is one model.
- A default is defined once, as `Field(default=...)` on its settings-model field, and
  nothing restates it (no CLI option defaults, no `value or fallback`, no packaged YAML
  repeating it). Fields with no universally correct value (model ids, Bedrock region,
  prompts, checkpointer kind, file paths) are required.
- CLIs name their config explicitly (a file or a packaged config by name); run-time values
  such as a database path are passed by the composition root as typed values.
- Flexibility lives in the architecture (dependency injection, protocols, composition),
  never in lenient inputs.
- Every agent (including supervisors) ends in Pydantic-validated output via `emit_output`.
- Respect the import layers (`src/base_harness/README.md`). The library never imports `harness_graphs`,
  `harness_evals` or `base_harness.testing`; nothing imports `harness_evals`.
- Every file starts with a long contract docstring; ≤200 lines; no acronyms in names.
- Message history is append-only; all `tool_result`s for one assistant message go in one user
  message; never force `tool_choice`.
- Never read, print or commit secrets (`.env`, API keys, AWS credentials).
- Verify unfamiliar `anthropic`/`langgraph` APIs against `.venv/Lib/site-packages` (versions are
  newer than model training data).

## Commands
```
uv sync --locked
uv run ruff format && uv run ruff check
uv run python -m mypy
uv run python -m pytest
git config core.hooksPath .githooks     # once per clone: prompt-version hooks
```
