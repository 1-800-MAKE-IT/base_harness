# CLAUDE.md (base-harness)

Read before changing anything:
1. `.scratch/STATE.md` (local, git-ignored) if it exists: the current position and next actions.
2. `docs/plan.md`: work packages, validation gates, runbook, decision log.
3. `docs/architecture.md`: layers, import rules, runtime flows, coding rules (§9).
4. `docs/contracts/<package>.md`: the exact API of the package you touch. The contracts are
   the source of truth; update them in the same commit as any API change.

## Hard rules
- Claude through the Anthropic API or Amazon Bedrock, chosen by the injected `ModelProvider`
  (official `anthropic` SDK clients, built only in `providers/`). Never OpenAI.
- **No live calls to either provider** without explicit user approval and cost limits. Tests use
  `base_harness.testing.FakeClaudeServer` (the real SDK against a local wire-compatible server)
  inside the root `conftest.py` safety net (`applied_fake_credentials()`); never weaken it.
- Model ids are neutral (`claude-opus-5-5`) everywhere outside `providers/`.
- Every config is a frozen Pydantic model loaded through `base_harness.config` loaders. Only
  `config/yaml_loading.py` imports `yaml`.
- Every agent (including supervisors) ends in Pydantic-validated output via `emit_output`.
- Respect the import layers (architecture §1). The library never imports `harness_graphs`,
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
