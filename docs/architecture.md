# Architecture

This document describes how `base-harness` fits together: layers, import rules, runtime
flows, cross-cutting concerns and coding rules. The library runs Claude through the
**Anthropic API or Amazon Bedrock**, chosen by the injected `ModelProvider`; never
OpenAI. The exact per-module contracts are in
`docs/contracts/<package>.md`.

---

## 1. Layers and import rules

The library (`src/base_harness/`) has a flat set of subpackages. Each one is a folder of
small single-purpose files.

```
layer 0  errors   types
layer 1  config
layer 2  providers   observability   runtime   checkpointing
layer 3  models   prompts   tools   tool_library
layer 4  skills   structured_output
layer 5  agents
layer 6  composition                     (the library's reusable composition root)
------------------------------------------------------------------------------------
side     testing   (fake Claude server; standard library only; never imported by any
                    other library package)
outside  graphs/ (harness_graphs)  -> may import base_harness (testing only in
                                      simulation.py and tests)
         evals/  (harness_evals)   -> may import base_harness; NOTHING imports it
```

Rules, enforced by `tests/architecture/test_import_boundaries.py`:
- A package may import any package in a **lower** layer (for example `skills` → `tools`,
  `structured_output` → `models`, `models` → `providers`, `models` → `runtime`).
- Same-layer imports are allowed only for these three:
  - `types` → `errors` (layer 0);
  - `runtime` → `observability` (layer 2, `EventScope` only);
  - `tool_library` → `tools` (layer 3).
- `providers` imports only `errors`, `types` and `config` from the library (no
  same-layer import). It is the only package that constructs SDK clients or imports
  `boto3`/`botocore`. Inside the library, only `models` and `composition` import
  `providers`. The composition roots, CLIs and eval targets of the workspace members
  (`harness_graphs`, `harness_evals`) may import it.
- `base_harness` never imports `harness_graphs`, `harness_evals` or `base_harness.testing`.
- `harness_graphs` never imports `harness_evals`.
- The library depends only on `anthropic[bedrock]` (`<3`), `langgraph` (`<2`),
  `langchain-core` (`<2`, for the `RunnableConfig` type), `langgraph-checkpoint-sqlite`
  (`<4`), `pydantic` (`<3`), `jinja2` and `pyyaml`. The upper bounds exist because the
  design relies on verified internals (subgraph namespaces and resume behaviour).
- `anthropic[bedrock]` (with `boto3`/`botocore`) is **mandatory**, also for users of the
  Anthropic API only: one install path, and no lazy-import branch that would fail with
  a raw, untranslated `ModuleNotFoundError` when a Bedrock provider is chosen.

## 2. Repository layout

```
base_harness/                         repo root = uv workspace root = the library project
├── pyproject.toml                    library + workspace + ruff/mypy/pytest config
├── README.md                         project summary, file map, design patterns (start here)
├── CLAUDE.md                         rules for coding agents working in this repo
├── docs/
│   ├── plan.md                       work packages, gates, runbook, tracker, decision log
│   ├── architecture.md               this file
│   └── contracts/<package>.md        per-module contracts (the source of truth for APIs)
├── .githooks/                        pre-commit (read-only prompt version check)
├── src/base_harness/
│   ├── errors/                       central error catalogue (codes, recoverable_by_model)
│   ├── types/                        NewType ids, enumerations, token usage, message helpers
│   ├── config/                       strict settings pipeline, FrozenMapping, updated_settings, settings base
│   ├── observability/                event scope, events, trace sink, per-run metrics, JSONL, logging
│   ├── runtime/                      RunSettings, run budget settings, RunContext, RunnableConfig derivation
│   ├── checkpointing/                checkpointer settings + async factory
│   ├── providers/                    ModelProvider seam: Anthropic API and Bedrock providers, prices, presets
│   ├── models/                       provider-neutral Claude model client, caching, retries, run budget ledger
│   ├── prompts/                      Jinja prompt library, fingerprints, version manifest, git hooks
│   ├── prompt_templates/             the library's default Jinja templates (+ prompt_versions.json)
│   ├── tools/                        tool specs, registry, binding (config injection), execution
│   ├── tool_library/                 built-in pure tools (calculator, sqlite, files, time)
│   ├── skills/                       SKILL.md catalogue, skills index, load_skill tool
│   ├── structured_output/            emit_output tool, validation feedback, structured completion
│   ├── agents/                       settings, ReactAgent, GatedReactAgent, SupervisorAgent + graph nodes
│   ├── composition/                  HarnessRuntimeSettings, HarnessRuntime, validate_agent_tree
│   └── testing/                      fake Claude server (3 surfaces), protocol validation, policies, journal
├── conftest.py                       test safety net: fake credentials for every session (all test trees)
├── tests/                            library tests: unit/, integration/, architecture/
├── graphs/                           workspace member: example workflow, simulation + Click CLI
│   ├── src/harness_graphs/           workflow code, simulation.py, configs/, prompts/, skills/, data/
│   └── tests/
└── evals/                            workspace member: AI-as-a-judge eval CLI
    ├── src/harness_evals/            runner, judges, checks, datasets, suites/, prompts/
    └── tests/
```

## 3. The agent loop (ReactAgent and GatedReactAgent)

One graph builder (`agents/react_graph_builder.py`) produces both variants. The gated
variant adds `gate` and its routes.

```
START         → prepare_turn → call_model
call_model    → execute_tools  when the response had tool calls
              → remind         otherwise (no tool call, or an empty response)
remind        → call_model
execute_tools → call_model     no candidate output
              → gate           candidate, gate enabled, gate not yet run this turn
              → finalize       candidate otherwise
gate          → finalize       approved
              → call_model     rejected (feedback appended)
finalize      → END
```

- **prepare_turn** first closes any open tail. A turn that raised can leave the stored
  history ending in an assistant `tool_use` with no result (LangGraph discards a failing
  node's writes). In that case it appends **one** user message holding an `is_error`
  `tool_result` for each unanswered id, followed by the new task text. Otherwise it
  appends the task as a plain user message. It then resets the per-turn state. The
  history persists across turns when a checkpointer is set, and always stays a valid
  conversation.
- **call_model** builds a `ModelRequest` from the frozen system prompt (the rendered
  Jinja template plus the skills index), the full message history, and the bound tool
  definitions sorted by name with `emit_output` last. The request carries the run's
  `EventScope`, by which the model client's ledger enforces the run budget. It appends the assistant message unchanged (thinking blocks
  included), **except an empty one**, which is never appended. It raises
  `AgentIterationLimitError` past `max_model_calls`. When a refusal fallback served the
  response, the fallback model is pinned for the rest of the turn.
- **execute_tools** handles the `tool_use` blocks of the last assistant message.
  - It appends **one** user message holding all the `tool_result` blocks, in call order.
  - Invalid arguments, unknown tools and recoverable tool errors become `is_error`
    results with readable feedback (self-healing). Too many consecutive failures raise
    `ToolFailureLimitExceededError`.
  - `emit_output` is accepted **only when it is the sole `tool_use`** in the message, so
    the model has always read every tool result before it answers.
    - Valid: the output becomes the turn's *candidate output* and nothing is appended;
      `gate` or `finalize` answers that one `tool_use`.
    - Invalid: an error `tool_result` carries the validation feedback. Too many invalid
      attempts raise `StructuredOutputAttemptsExhaustedError`.
    - Alongside other calls: the other calls run, and the emit gets an error result
      asking to call it alone after reading the results (not an invalid attempt).
- **remind** runs when the model ends its turn without calling any tool (or returned
  nothing). It appends a user reminder to call `emit_output`. Repeated misses raise
  `StructuredOutputAttemptsExhaustedError`.
- **gate** (gated variant only) runs once per turn and never again in that turn.
  - It renders the transcript and the candidate output into the verifier prompt.
  - It calls `StructuredCompletion` (a separate model loop with its own settings and the
    `"<agent>.gate"` override target) to get a `GateVerdict{approved, feedback}`.
  - Rejected: it appends the emit's `tool_result` carrying the feedback, clears the
    candidate, and routes back to `call_model`.
  - Approved: it routes to `finalize`.
  - Because `gate_run_count` is then 1, the next valid candidate goes straight to
    `finalize`.
- **finalize** appends the emit's `tool_result` ("Output accepted."), so the stored
  history ends validly, and stores the validated output as a JSON dict.

`AgentResult[BaseModel]` is returned. It holds the validated Pydantic output (read with
`output_as`), the thread, run and invocation ids, the token usage of this invocation (own loop,
gate and every subagent invocation beneath it) and the own usage, the model and tool call counts, the gate verdict, and the
prompt version labels.

## 4. Supervisor and subagents

A `SupervisorAgent` is the same ReAct loop. Its toolset contains one **delegation tool**
per injected subagent, for example `delegate_to_fact_checker(task, context)`.

- A delegation tool calls `subagent.run(task, runnable_config=context.runnable_config)`.
  The subagent's `AgentRunner` derives the child config with
  `runtime.derive_child_runnable_config`: the same `thread_id`, the agent path extended
  by the subagent's name.
- The subagent runs its own compiled graph with **its own state schema and its own
  message list**. The supervisor's messages never enter the subagent's state, and the
  reverse is also true. Only the task goes in, and only the validated output JSON comes
  back as the tool result.
- Delegation tools have no timeout and no output truncation (their own caps and the run
  budget bound them, and their JSON must arrive whole).
- A subagent failure becomes an error tool result only when its `HarnessError` has
  `recoverable_by_model` (for example its iteration limit or a refusal), so the
  supervisor can retry or re-plan. Every other error propagates: a non-recoverable
  `HarnessError` (authentication, budget, configuration) unchanged, and any other
  exception, a bug, as a `DelegationError` naming the subagent, with the cause chained.
- Delegation calls made in the same assistant message run sequentially, after the
  ordinary tools, which run concurrently (`contracts/tools.md`, `ToolExecutor.execute`).
- Subagents are compiled with `checkpointer=None` and inherit the parent's saver. They
  start fresh on each new delegation. On a parent resume, an interrupted child resumes
  its pending checkpoint and a completed child returns its cached result without
  re-running.

## 5. Configuration and the RunnableConfig cascade

**One rigid pipeline.** Every config is a strict, frozen Pydantic model loaded through
`base_harness.config` (core.md).
- `load_settings(path, SettingsType)` reads the file as UTF-8, parses it with the strict
  YAML loader (which rejects duplicate keys, anchors, aliases, the merge key and
  non-standard tags, and never converts), requires a mapping root and JSON-compatible
  data, validates in strict JSON mode, and returns the frozen model.
- `validate_settings(data, SettingsType, source_description=...)` applies the same rule
  to data that is already parsed: packaged documents, prompt and skill frontmatter, tool
  configurations and structured task inputs.
- There is nothing else: no environment interpolation, no override files or layered
  loading, no deep merge and no type conversion. One file is one model.
- A missing file, section or key, an unknown key or a wrongly typed value fails at once,
  with the field path and a hint.
- A default is defined once, on its settings-model field (`Field(default=...)`). A field
  with no universally correct value is required. A `None` default has one documented
  meaning.
- Only `config/yaml_loading.py` imports `yaml`, and an architecture test enforces it.
- A changed copy of a settings object comes only from `config.updated_settings(model,
  changes)`, which replaces top-level fields and re-validates strictly.

**Selecting a config.** Every CLI command names its configuration explicitly: a file
(`--config PATH`, `--provider-config PATH`, `--suite PATH`) or a packaged config by name
(`--packaged-config NAME`, `--provider NAME`). An `export-config` command writes a
packaged config to a file for editing. Packaged configs write only the required keys and
the values that deliberately differ from the model defaults. Values that exist only at
run time are passed by the composition root as typed values, never through the config
files: for example, the graphs CLI builds the sqlite tools' typed configuration from a
required `--database PATH` and hands it over as a provided tool configuration
(tools.md).

**The provider is not part of these settings.** A provider is configured by its own
document (`ProviderSettingsDocument`: a packaged preset chosen with `--provider`, or a
file passed with `--provider-config`), built with `providers.build_model_provider`,
opened by the caller and injected into `HarnessRuntime.open`. There is no default
provider, and every model setting names a neutral model id, so one agent YAML runs on
either provider unchanged.

**Run-scoped overrides** live in a frozen `RunSettings` built by the caller (for example
from CLI flags), with the run's optional label and tags (shown on the root agent's trace
line and in the JSONL run-start records). `runtime.build_root_runnable_config` places it
in `config["configurable"]["base_harness_run_settings"]`.
- The keys of `RunSettings.agent_overrides` are **override targets**: an agent name, or
  `"<agent name>.gate"` for that agent's gate verifier, which takes the model and effort
  overrides only (the gate has no model-call cap of its own).
- Each agent reads the `RunContext` from its `RunnableConfig` on every model call and
  applies `run_settings.overrides_for(target)` with `runtime.apply_agent_overrides`.
- Because subagents receive derived child configs, the overrides cascade to any depth.

**The run budget** is runtime configuration: `HarnessRuntimeSettings.run_budget`, a
`RunBudgetSettings{max_model_calls, max_input_tokens, max_output_tokens,
max_estimated_cost}`. The runtime's `RunBudgetLedger` holds it and enforces it per run
identifier on every model call of the run; the cost is estimated with the injected
provider's price table. Every model call belongs to a run: a call without a run
identifier fails fast, and work outside any agent (the eval judges) runs under a run
identifier of its own.

Invariants, enforced by tests:
- `thread_id` is identical for every agent in a run, at any depth.
  `derive_child_runnable_config` raises `ThreadIdMutationError` if a caller tries to
  change it.
- No code mutates a `RunnableConfig`. Children get fresh dicts.
- `RunSettings` and `RunContext` are frozen.

## 6. Prompts, versioning and skills

- **Templates.**
  - Templates are `<name>.md.j2` files with YAML frontmatter (`name`, `description`,
    `inputs`) and a Jinja body. Fragments live in `fragments/` and are pulled in with
    `{% include %}`.
  - `PromptLibrary` searches a list of directories in order: the application's prompts
    first, then the library defaults in `base_harness/prompt_templates/`.
  - Rendering uses `StrictUndefined`, and the variables must match the declared `inputs`
    exactly (plus explicitly optional variables).
- **Versioning.**
  - Each prompts directory has a `prompt_versions.json` manifest mapping
    `name → {version, fingerprint}`. The fingerprint is the sha256 of the template plus
    everything it includes, transitively, with line endings normalised.
  - `base-harness-prompts record <prompts_directory>` is an explicit developer command.
    It plans versions only against the manifest committed at `HEAD` (an unchanged
    fingerprint keeps its version, a changed one gets `HEAD`'s version + 1, a new prompt
    v1) and writes the manifest in the working tree, never the index, so it is
    idempotent until a commit. Entries are never removed, so versions never repeat.
  - `.githooks/pre-commit` runs `base-harness-prompts check --staged`: read-only, it
    rejects a commit whose staged manifest is stale against the staged templates. No
    hook edits files, the index or the message; the committed manifest ties each version
    to its commit.
  - Merges, rebases, cherry-picks and reverts skip hooks, so a repository test checks
    every prompts directory against `HEAD` in CI.
  - At runtime `RenderedPrompt.version_label` is `name@v3#abcdef123456`, with a `+dirty`
    suffix exactly when the rendered template's fingerprint differs from the manifest
    entry (text and fingerprint come from one snapshot of the files). The labels reach the logs through
    `AgentRunStarted` (shown in the trace at summary verbosity), `ModelCallStarted` and
    `ModelCallCompleted`, and are returned in `AgentResult.prompt_version_labels` and in
    eval reports.
- **Skills.**
  - A skill is `<skills_dir>/<skill-name>/SKILL.md`: YAML frontmatter (`name`,
    `description`) plus a Markdown body.
  - An agent's `skills` setting selects skills. The system prompt then lists each
    skill's name and description (the frozen skills index), and the agent gets a bound
    `load_skill(skill_name)` tool that returns the body. This is progressive disclosure,
    as in Claude Code.

## 7. Cross-cutting concerns

**Errors.**
- Every error raised by the library is a `HarnessError` with an `error_code` (a
  `StrEnum`, values like `model.rate_limited`), a `message`, an optional `hint` and
  `details`.
- `recoverable_by_model` (a class attribute) says whether the model can work around the
  error. The tool executor and delegations read it to decide between an `is_error` tool
  result and propagation. Nothing classifies errors by code prefix.
- `HarnessError.render()` gives a readable multi-line message for terminals.
- `errors/error_catalogue.py` maps every code to its class. A test checks that the
  catalogue is complete and pins the recoverable set.
- SDK and LangGraph exceptions are translated at the boundary (`models/error_translation.py`,
  which first asks the provider about its own exceptions; `agents/` for
  `GraphRecursionError`).

**Model providers.** A `ModelProvider` (`providers/`) says where Claude is served, how to
reach it and what it costs there: `AnthropicProvider` (`AsyncAnthropic`) or
`BedrockProvider` (`AsyncAnthropicBedrockMantle` or `AsyncAnthropicBedrock`). The three
SDK clients expose the same `messages` resource, so providers differ only in client
construction and credentials, the wire model id, provider-specific exceptions and prices.
- The composition flow is: the CLI (or application) resolves `ProviderSettings`, opens
  `async with build_model_provider(settings) as provider`, and passes the provider to
  `HarnessRuntime.open(settings, provider=provider, ...)`, which builds the
  `ClaudeModelClient` and the run budget ledger from it. The provider's lifetime is that
  `async with` scope, bound to one event loop; the runtime never opens or closes it.
- Each provider checks its credentials when it opens and raises
  `ModelAuthenticationError` with a provider-specific hint. Credentials come only from
  the SDK and AWS credential chains; no settings model has a credential field.
- Model identifiers are **neutral** (`claude-opus-5-5`) everywhere outside `providers/`.
  The provider maps them to wire ids only when a request is built, and responses carry
  the neutral id that was requested.

**Model calls.** `ClaudeModelClient` is the single wrapper around the SDK, on every
provider.
- The provider builds its SDK client with `max_retries=0`. The wrapper retries rate
  limits, overloads and connection errors itself (exponential backoff with jitter,
  honouring `retry-after`), and emits `ModelCallRetried`, so retries are visible in
  traces and metrics.
- Before every attempt (retries and refusal fallbacks included) it reserves the call
  against the runtime's run budget in a `RunBudgetLedger` keyed by run identifier (check
  and reservation are one atomic step), and raises `ModelBudgetExceededError` (not
  recoverable) once a cap would be exceeded. Every answered call's usage, a refused
  call's included, reaches the ledger and the metrics before any fallback or error.
- A refusal can be retried once on a fallback model, client-side on every provider; the
  agent then pins the fallback (its neutral id) for the rest of the turn.

**Observability.**
- Nodes, tools and the model client emit typed, frozen events (`observability/events.py`)
  to an injected `EventDispatcher`. **Every event carries an `EventScope{thread_id,
  run_identifier, agent_path, invocation_path}`**, built from the `RunContext`, so
  concurrent runs and repeated invocations of one agent stay separable. Every run of an
  agent gets a fresh invocation identifier; its gate runs inside that invocation.
  Every model-call event also names the `provider_name` that served it. The dispatcher
  fans each event out to sinks; a failing sink is logged, never raised. It also owns the
  preview limit: emitters make every `*_preview` field with `EventDispatcher.preview`.
- Sinks:
  - `TraceLoggingSink`: LangChain-style readable lines on the `base_harness.trace`
    logger, indented by agent depth.
  - `MetricsSink`: feeds a thread-safe `MetricsRegistry`, always on, that aggregates per
    run, per model, per agent path and per invocation path (plus a global total):
    tokens (input, output, 5-minute and 1-hour cache writes, cache reads), calls, failures, retries, latency, tool successes and
    failures, structured output retries and gate verdicts. `AgentResult.usage` (exact
    per invocation) and the CLIs read it. Metrics are in-process: after a resume, usage
    covers only the calls made since. Observability never knows prices: a caller
    prices `MetricsSnapshot.usage_by_model()` with its provider's `PriceTable`.
  - `JsonlEventSink`: exports events for production analysis.

**Prompt caching** (decision D6). `models/cache_breakpoints.py` adds cache markers to the
outgoing request parameters only; the stored history is never touched.
- One explicit `cache_control` goes on the last system block.
- Top-level automatic `cache_control` covers the conversation tail.
- Settings (`PromptCachingSettings`, models.md, which defines their defaults): `enabled`,
  `time_to_live` (`5m` or `1h`), `cache_system_prompt` and
  `automatic_conversation_caching`.

**Checkpointing.**
- `CheckpointerSettings{kind: none | memory | sqlite, sqlite_path}`.
- `checkpointing.open_checkpointer(settings)` is an async context manager.
- Agents nested inside a workflow or a supervisor inherit the parent's checkpointer
  through LangGraph's subgraph mechanism.

**Async.**
- Every node and model call is async.
- Synchronous tool functions run in `asyncio.to_thread`. Async tool functions are
  awaited.
- The CLIs use `asyncio.run`.

## 8. Testing strategy

**Fake Claude server.**
- `base_harness.testing.FakeClaudeServer` is a real HTTP server on `127.0.0.1` that
  speaks the three surfaces the providers use, told apart by path: the Anthropic API
  (`/v1/messages`), Bedrock Mantle (`/anthropic/v1/messages`) and bedrock-runtime
  (`/model/{id}/invoke` and `invoke-with-response-stream`). It answers as JSON, chunked
  SSE, or AWS eventstream on bedrock-runtime.
- By default it **validates the Messages protocol** (`validate_protocol=True`) and
  answers 400 as the real API would: unanswered `tool_use`s, misplaced or duplicate
  `tool_result`s, undeclared tools, empty messages or text, a trailing assistant
  message (prefill), misplaced `system` messages, edited thinking blocks, duplicate
  ids, too many or misordered cache markers, forced tool choice, non-adaptive thinking,
  sampling parameters and bad tool names (full list: `contracts/testing.md`).
  Consecutive same-role messages are merged first, as the API does. So history bugs
  fail tests instead of passing silently.
- It is driven by a `SimulatedModelPolicy`: scripted, rule-based, or routed by system
  prompt marker.
- It records every request and every server-side failure in a `RequestJournal`, so tests
  can assert on what crossed the wire (cache markers, thinking blocks returned
  unchanged, tool results grouped in one message, model id and effort) and call
  `assert_no_failures()`.
- It is **feature-complete**: three surfaces, protocol validation and AWS eventstream.
  No further protocol rules or features are added unless a later work package cannot be
  tested without them.
- The real SDK clients authenticate with dummy credentials (an API key, or SigV4 with
  dummy AWS keys) and point at it through `base_url=server.base_url_for(surface)`.

**Test safety net.** A repo-root `conftest.py` (covering `tests/`, `graphs/tests` and
`evals/tests`) applies `applied_fake_credentials()` to every normal test session with an
empty Anthropic config directory: dummy keys, tripwire base URLs on a closed local port,
every other credential-chain variable of botocore and the SDK removed or pointed at
nonexistent files (tokens, profiles, federation, web identity, container credentials,
`BOTO_CONFIG`). Subprocess tests inherit it. No normal test can reach a real host or use
a real credential.

**Provider granularity.** Model-client and provider integration tests run on all three
surfaces. The layers above `models` are provider-blind, so they run on the `anthropic`
surface, plus one smoke test per runtime or CLI on `bedrock_mantle` and one on
`bedrock_runtime`.

**Lean tests; validation stays paramount.** Tests are few and sharp: one test per
behaviour or contract clause, parametrised only where the input genuinely varies, with
no duplicate coverage across unit and integration tests. Every work package still has an
end-to-end integration test against `FakeClaudeServer` with the real SDK, because the
system must work the first time it runs.

**Test levels.**
- **Unit tests** cover each module's contract clauses, including one failing-input test
  per validator rule.
- **Integration tests** run real graphs against the fake server with real tools, real
  SQLite checkpointers, real prompt and skill files, and a real event pipeline.
- **End-to-end tests** run the `harness-graphs` and `harness-evals` CLIs in-process with
  `CliRunner` and as real subprocesses.
- **Architecture tests** cover:
  - import boundaries (§1);
  - every module having a module docstring of at least 8 lines;
  - no source file over 200 lines;
  - error catalogue completeness and the recoverable set;
  - no `model_copy(update=` anywhere;
  - only `providers/` importing `boto3`/`botocore` or constructing SDK clients;
  - the library importing without the workspace members.
- **Live tests** (`@pytest.mark.live`) run only in their own pytest process,
  `BASE_HARNESS_LIVE_TESTS=1 uv run python -m pytest -m live`, and only with the user's
  approval. The root `conftest.py` decides the mode in `pytest_configure`: normally it
  skips every live test and applies the safety net; in live mode it deselects every
  other test and does not apply the net. A live test loads its real provider settings
  (Anthropic API or Bedrock) from an explicit provider config file, skips on
  `ModelAuthenticationError` at open, and always runs under a run budget with a call
  cap and a cost cap.

## 9. Coding rules (give these to every subagent)

1. Every `.py` file starts with a long module docstring stating the contract of
   everything it defines: purpose, public names, inputs and outputs, errors raised,
   invariants, and what the file does **not** do.
2. Keep files to 200 lines or fewer, ideally under 150. Split by responsibility, not by
   size alone.
3. Use verbose, explicit names. Acronyms are banned, so write `identifier` not `id` in
   our own names, `configuration` or `settings` not `cfg`, and `message` not `msg`. You
   must keep `thread_id` and external API field names exactly as the external API spells
   them. Short loop variables are fine only in trivial comprehensions.
4. Use explicit, spread-out code: early returns, blank lines between steps, and banner
   comments (`# ---- Section ----`) between logical sections. No dense one-liners.
5. Use custom types liberally:
   - `NewType` ids;
   - frozen `@dataclass(frozen=True, slots=True)` for internal values;
   - frozen Pydantic models (`extra="forbid"`) at every boundary: YAML, tool arguments,
     tool configs and outputs; settings and boundary data use the strict bases
     `HarnessSettings` and `HarnessDataModel` (rule 14); every model-facing input (tool
     arguments, emitted and final outputs) is validated in strict JSON mode by
     `tools.validate_model_input`, the same rule as the config pipeline;
   - `TypedDict` for LangGraph state;
   - `Protocol` for injected collaborators.
6. Composition over inheritance. No class hierarchies beyond the errors, Pydantic models
   and Protocols. Dependencies arrive through constructors or function parameters, never
   through module globals or singletons.
7. Raise only errors from `base_harness.errors` (or a member package's own subclasses of
   `HarnessError`), with an actionable `hint`. Never swallow exceptions silently.
8. No `print` in the library. Use `logging.getLogger(__name__)`; trace output goes through
   the trace sink.
9. Deterministic serialisation (`sort_keys=True`) for anything that reaches a prompt
   prefix.
10. Type-check with `uv run python -m mypy` (strict) and lint with `uv run ruff check`
    (both configured in `pyproject.toml`). Keep
    `# type: ignore` rare, with a code and a reason. Generic functions use PEP 695 type
    parameters.
11. Tests are lean and sharp: one test per behaviour or contract clause (including one
    failing-input test per validator rule), parametrised only where the input genuinely
    varies, with no duplicate coverage across unit and integration tests. Every work
    package has an end-to-end integration test against `base_harness.testing` with the
    real SDK, not mocks. Do not add fake-server features or protocol rules unless a
    package cannot be tested without them. Never call a real provider (the Anthropic API
    or Bedrock), and never weaken the root `conftest.py` safety net.
12. Every config (YAML files, frontmatter, eval suites and datasets, tool
    configurations) is a strict Pydantic model loaded through the one
    `base_harness.config` pipeline: `load_settings` for a file, `validate_settings` for
    parsed data. Never call `yaml.*` or `Model.model_validate(raw_yaml)` anywhere else.
    No environment interpolation, no override files or layered loading, no deep merge,
    no type conversion: one file is one model.
13. Never read, print or commit secrets. Credentials come only from the SDK credential
    chains (Anthropic: environment, profile or federation; AWS: the credential chain or
    a profile); no settings model has a credential field.
14. Pydantic models:
    - settings models subclass `HarnessSettings` and boundary data `HarnessDataModel`,
      both `ConfigDict(strict=True, frozen=True, extra="forbid")`; these are the only
      settings bases, so settings that share fields nest a shared model (composition)
      instead of subclassing one; code that builds settings in Python passes exact types
      (enum members, tuples, `Path`s, model instances, dicts for mappings);
    - defaults are not re-validated per input (`validate_default` stays off): each
      default is checked once, when its class is built, and must be the exact value the
      field stores (`EffortLevel.LOW`, not `"low"`; `()`, not `[]`; core.md);
    - a default is defined **once**, on its settings-model field, as
      `Field(default=..., description=...)` with its meaning stated; nothing restates or
      overrides it (no CLI option default mirroring it, no `value or fallback` in code,
      no second constant, no packaged YAML repeating it);
    - a field with no universally correct value is required: provider `kind`, model ids,
      Bedrock `aws_region`, prompt template names, output models, tool names and file
      paths;
    - an optional feature may default to `None`, with one documented meaning of `None`;
    - internal frozen dataclasses that are not configuration (requests, responses,
      events, policies) may keep code-level defaults that are part of a function's API;
    - validators raise `ValueError` (or `PydanticCustomError`) only, never a
      `HarnessError`; the pipeline turns failures into `ConfigurationValidationError`;
    - every `Mapping` field is a `config.FrozenMapping`; never a raw `dict` or
      `MappingProxyType`; an empty default is `Field(default=ImmutableMapping())`, other
      mutable defaults use `Field(default_factory=...)`;
    - never `model_copy(update=...)` on settings: use `config.updated_settings`, which
      replaces **top-level fields only** and re-validates strictly (build a nested model
      with its own `updated_settings` call, then pass it whole);
    - validator messages state the rule, never the value.
15. Providers: only `providers/` constructs SDK clients or imports `boto3`/`botocore`;
    every SDK client is built with `max_retries=0`. Outside `providers/`, model ids are
    neutral (`ModelIdentifierField`) and nothing reads `message.model`.
16. Fail fast. Missing inputs, unknown keys, wrong types, missing files, missing prices
    under a cost cap, and unknown agent or tool names raise immediately, with the field
    path and an actionable hint. Nothing is guessed, coerced, silently defaulted or
    skipped, and no error echoes a secret value.
17. Flexibility lives in the architecture, never in lenient inputs: dependency
    injection, protocols, composition and small modules with rigid contracts make
    providers, model clients, tools, prompts and agents swappable.

## 10. Known limits (v1)

- **No automatic context management.** Conversation threads are append-only and grow
  without bound. A request that no longer fits the model's context window is rejected
  with a 400 and fails with `ModelRequestInvalidError` (the API gives no stable signal
  for this cause, so the error carries the API message and a hint naming an over-long
  conversation among the causes). A generation that fills the window stops with
  `model_context_window_exceeded` and fails with `ModelContextWindowExceededError`.
  Either way the remedy is a new thread or shorter inputs. Compaction is deferred (G0,
  F21).
- **Request ids on Bedrock.** `request_identifier` (events and error details) is read
  from the `request-id` header. Whether real Bedrock sends it is checked at gate G6; if
  it does not, the provider will name the header to read.
- **Usage after a resume.** Metrics are in-process and a resume is a new run, so after a
  crash and resume (notably in a new process) `AgentResult.usage` covers only the calls
  made since the resume, and the run budget starts afresh. `own_usage` comes from
  checkpointed state and is unaffected.
