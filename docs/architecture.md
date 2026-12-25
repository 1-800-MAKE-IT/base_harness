# Architecture

`base-harness` is a small set of reusable agent building blocks in vanilla LangGraph. It
runs Claude through the **Anthropic API or Amazon Bedrock**, chosen by the injected
`ModelProvider`, and never OpenAI.

Documents:
- `docs/blueprint.md`: the decisions (§1), the file map and layers (§2), one run end to
  end (§3) and the build order (§4).
- `docs/contracts/<package>.md`: the exact per-file specification.

This file explains the mechanisms and the coding rules.

## 1. Principles
- **Lean and deliberate** (plan.md principle 0). Every part traces to the brief and
  passes the big 3: is it worth its lines, does it fit with one clear owner, and is it
  the most elegant, reusable, simple and readable way.
- **Out-of-the-box first.** Use stdlib, Jinja, LangGraph, langchain_core and the SDK
  where they are simpler. Build from scratch only where that buys extensibility: the
  error catalogue, the custom types, observability and prompt versioning.
- **Composition and dependency injection.** The composition root constructs every agent
  explicitly. Collaborators arrive through constructors. There are no factories, globals
  or singletons.
- **Fail fast, no fault tolerance.** A wrong config or a programming error crashes with
  the raw exception. Only errors the model can act on are turned into feedback.

## 2. The agent loop
One engine, `AgentLoop`, serves `ReactAgent`, `GatedReactAgent` and `SupervisorAgent`.
One invocation is one task, and it ends with one output validated by the agent's
Pydantic output model.

```
START → call_model → execute_tools ─┬─ output set ────────→ END
              ↑                     ├─ candidate set ─────→ gate ─┬─ approved → END
              └─────────────────────┴─ otherwise ─────────────────┴─ rejected → call_model
```

- **State.** `AgentState` has 6 fields: `messages` (append-only), `model_call_count`,
  `usage`, `candidate_output`, `gate_has_run` and `output`.
- **Self-healing.**
  - Invalid tool arguments, invalid `emit_output` arguments, unknown tools and
    recoverable tool errors become `is_error` tool results with readable feedback.
  - A reply without a tool call gets a reminder to call `emit_output`.
  - The one cap, `max_model_calls`, bounds every retry.
- **The gate** runs once per invocation. The verifier is **one single model call**: no
  tools, no loop. It gets the task, the transcript and the candidate, and answers with a
  `GateVerdict` through the API's structured outputs (`output_config.format`). A
  rejection is sent back as feedback, and the next valid emit ends the run.
- **Supervisors** get one `delegate_to_<name>` tool per subagent. A subagent is a
  separate compiled graph with its own state: only the task goes in, and only its output
  JSON comes back. A recoverable subagent error becomes an error tool result; anything
  else propagates.
- **Workflows** embed agents with `agent_workflow_node`. Nested agents compile with
  `checkpointer=None`, so they use the parent's saver.

## 3. Configuration and the RunnableConfig cascade
- **Config is load-and-crash** (L3): `yaml.safe_load`, then strict Pydantic JSON-mode
  validation of a frozen `HarnessSettings` model. Wrong input raises the raw
  `ValidationError`, `YAMLError` or `FileNotFoundError`. Only
  `config/settings_loading.py` imports `yaml`.
- **Defaults** are written once, on the settings field. Values with no universally
  correct choice are required: model ids, the Bedrock region, prompt names and the
  checkpointer kind.
- **Credentials** never appear in settings. They come from the SDK and AWS chains.
- **The cascade.** `build_root_runnable_config` puts `thread_id` and a frozen
  `RunContext` into `configurable`. The context holds the run id, the agent path, the
  `RunSettings` overrides and the run's `RunBudgetLedger`.
  - Every agent derives its child config with `child_runnable_config`, which uses
    `patch_config`: the same `thread_id`, the agent path plus its own name, and its own
    recursion limit.
  - Overrides and the budget therefore reach every agent and subagent at any depth.
  - No code mutates a config.

## 4. Model calls
`ClaudeModelClient.call` is the single wrapper. It:
1. reserves the call in the run budget;
2. emits events;
3. streams through the provider's SDK client (`messages.stream(...).get_final_message()`);
4. records usage and cost;
5. translates SDK exceptions into catalogue errors.

The SDK does the retries (`max_retries` in the provider settings). Prompt caching is on
by default:
- one breakpoint on the system prompt, covering the tools and the system prompt;
- one breakpoint on the last message, which moves with the conversation.
Model ids are neutral (`claude-opus-5-5`) everywhere outside `providers/`.

## 5. Observability
Emitters build frozen events, each carrying an `EventScope{thread_id, run_identifier,
agent_path}`, and pass them to one `EventDispatcher`. It fans each event out to:
- `TraceLoggingSink`: LangChain-style readable lines, indented by agent depth, at
  `silent`, `summary` or `full` verbosity;
- `MetricsSink` → `MetricsRegistry`: process-level totals, plus per-run aggregates that
  are removed with `finish_run`. It covers tokens, cost, calls, failures, latency, tool
  results, structured-output rejections and gate verdicts;
- `JsonlEventSink`: one JSON object per event, for production analysis.

A failing sink is logged and never raised. `AgentRunStarted` carries the version labels of
every prompt the agent uses (trace, JSONL, metrics) and the git commit (JSONL). Both are also on
each `AgentResult`.

## 6. Prompts, versioning and skills
- **Templates** are `<name>.md.j2` files, with fragments in `fragments/`. They are
  rendered by Jinja with `StrictUndefined`. The application's directories are searched
  first, then the library defaults.
- **Versioning.** Each directory has `prompt_versions.json`, mapping `name → {version,
  fingerprint}`. The fingerprint covers the template and its includes.
  - `base-harness-prompts record DIR` plans against `HEAD`'s committed manifest.
  - `check DIR` is read-only and runs in the pre-commit hook.
  - The committed manifest ties each version to its commit.
  - At run time each label is `name@v3#<fingerprint>`, plus `+dirty` on a mismatch.
- **Skills** are `<dir>/<name>/SKILL.md` files (frontmatter plus body). Selected skills
  are listed in the system prompt, and the bound `load_skill` tool returns a skill's
  body (progressive disclosure).

## 7. Errors
Every library error is a `HarnessError` with a stable `error_code` from `ErrorCode`, a
message, a hint and details. `ERROR_CATALOGUE` maps every code to its class (26 codes).
`recoverable_by_model` decides between an error tool result and propagation.
`render()` gives the terminal message the CLIs print.

## 8. Testing
- **Fake Claude server.** `base_harness.testing.FakeClaudeServer` is a stdlib HTTP
  server.
  - It speaks the three wire surfaces: the Anthropic API, Bedrock Mantle and
    bedrock-runtime with AWS eventstream.
  - The real SDK runs against it, driven by scripted, rule-based or routed policies.
  - It records a journal and rejects the protocol mistakes our loop could make (roles,
    tool pairing, cache markers, forced tool choice, sampling parameters).
- **Safety net.** The root `conftest.py` applies `applied_fake_credentials()`. No normal
  test can reach a real host.
- **Levels.**
  - Unit tests check each contract clause.
  - Integration tests run real graphs, tools, prompts and SQLite against the fake server.
  - CLI tests use `CliRunner`.
  - Architecture tests check the import layers, the docstrings, the 200-line limit and
    the catalogue's completeness.
- **Lean.** One sharp test per behaviour, and no duplicate coverage.
- **Live tests** run only with the user's approval and a run budget.

## 9. Coding rules (give these to every subagent)
1. Implement the contract **exactly**. No extra modules, names, settings, events,
   errors, checks, helpers or tests. If something is missing or unclear, stop and report.
2. Every `.py` file starts with a long contract docstring: purpose, public names, inputs
   and outputs, errors, invariants, and what the file does not do.
3. Files have at most 200 lines; the contract's target is the goal.
4. Use verbose names, no acronyms. External names keep their spelling (`thread_id`,
   API fields).
5. Write explicit, spread-out code: early returns, blank lines, and banner comments
   between sections.
6. Custom types: `NewType` ids, frozen dataclasses for internal values,
   `HarnessSettings`/`HarnessDataModel` at boundaries, `TypedDict` for LangGraph state
   and `Protocol` for injected collaborators.
7. Composition over inheritance. The only hierarchies are errors, Pydantic models and
   Protocols.
8. Raise only catalogue errors, with an actionable hint, for conditions the library
   detects. Let config and programming errors raise raw. Never swallow an exception.
9. No `print` in the library; use `logging`. Trace output goes through the trace sink.
10. Run `uv run python -m mypy` (strict) and `uv run ruff check`. Use
    `uv run python -m pytest`.
11. Never call a real provider. Never weaken the safety net. Never read, print or commit
    secrets.
