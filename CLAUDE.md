# CLAUDE.md (base-harness)

Read before changing anything:
1. `.scratch/STATE.md` (local, git-ignored) if it exists: the current position and next actions.
2. `docs/plan.md`: work packages, validation gates, runbook, decision log.
3. `docs/architecture.md`: layers, import rules, runtime flows, coding rules (§9).
4. `docs/contracts/<package>.md`: the exact API of the package you touch. The contracts are
   the source of truth; update them in the same commit as any API change.

## Hard rules
- Claude on Amazon Bedrock only, via the official `anthropic` SDK Bedrock clients. Never OpenAI.
- **No live Bedrock calls** without explicit user approval and AWS cost limits. Tests use
  `base_harness.testing.FakeBedrockServer` (the real SDK against a local wire-compatible server).
- Every config is a frozen Pydantic model loaded through `base_harness.config` loaders. Only
  `config/yaml_loading.py` imports `yaml`.
- Every agent (including supervisors) ends in Pydantic-validated output via `emit_output`.
- Respect the import layers (architecture §1). The library never imports `harness_graphs`,
  `harness_evals` or `base_harness.testing`; nothing imports `harness_evals`.
- Every file starts with a long contract docstring; ≤200 lines; no acronyms in names.
- Message history is append-only; all `tool_result`s for one assistant message go in one user
  message; never force `tool_choice`.
- Never read, print or commit secrets (`.env`, AWS credentials).
- Verify unfamiliar `anthropic`/`langgraph` APIs against `.venv/Lib/site-packages` (versions are
  newer than model training data).

## Commands
```
uv sync --locked
uv run ruff format && uv run ruff check
uv run mypy
uv run pytest
git config core.hooksPath .githooks     # once per clone: prompt-version hooks
```
