# Architecture

This document describes how `base-harness` fits together: layers, import rules, runtime
flows, cross-cutting concerns and coding rules. The exact per-module contracts are in
`docs/contracts/<package>.md`.

---

## 1. Layers and import rules

The library (`src/base_harness/`) has a flat set of subpackages. Each one is a folder of
small single-purpose files. A package may import only from packages in lower layers.

```
layer 0  errors   types
layer 1  config
layer 2  observability   runtime   checkpointing
layer 3  models   prompts   tools   tool_library
layer 4  skills   structured_output
layer 5  agents
layer 6  composition                     (the library's reusable composition root)
------------------------------------------------------------------------------------
side     testing   (fake Bedrock server; imports errors/types only; never imported by
                    any other library package)
outside  graphs/ (harness_graphs)  -> may import base_harness (incl. testing in tests)
         evals/  (harness_evals)   -> may import base_harness; NOTHING imports it
```

Rules, enforced by `tests/architecture/test_import_boundaries.py`:
- No module imports from a higher layer. Same-layer imports are allowed only where the
  contract says so: `skills` → `tools` and `structured_output` → `tools`/`models` are
  layer 4 → layer 3, so they are legal.
- `base_harness` never imports `harness_graphs`, `harness_evals` or `base_harness.testing`.
- `harness_graphs` never imports `harness_evals`.
- The library depends only on `anthropic`, `langgraph`, `langgraph-checkpoint-sqlite`,
  `pydantic`, `jinja2` and `pyyaml`.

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
├── .githooks/                        pre-commit + prepare-commit-msg (prompt versioning)
├── src/base_harness/
│   ├── errors/                       central error catalogue
│   ├── types/                        NewType ids, token usage, message helpers, results
│   ├── config/                       YAML loading, env interpolation, frozen settings base
│   ├── observability/                events, LangChain-style trace sink, metrics, JSONL, logging
│   ├── runtime/                      RunSettings, RunContext, RunnableConfig derivation
│   ├── checkpointing/                checkpointer settings + async factory
│   ├── models/                       Bedrock model client, request building, caching, usage
│   ├── prompts/                      Jinja prompt library, fingerprints, version manifest, git hooks
│   ├── prompt_templates/             the library's default Jinja templates (+ prompt_versions.json)
│   ├── tools/                        tool specs, registry, binding (config injection), execution
│   ├── tool_library/                 built-in pure tools (calculator, sqlite, files, time)
│   ├── skills/                       SKILL.md catalogue, skills index, load_skill tool
│   ├── structured_output/            emit_output tool, validation feedback, structured completion
│   ├── agents/                       ReactAgent, GatedReactAgent, SupervisorAgent + graph nodes
│   ├── composition/                  HarnessSettings + HarnessRuntime (reusable wiring)
│   └── testing/                      fake Bedrock server, simulated model policies, journal
├── tests/                            library tests: unit/, integration/, architecture/
├── graphs/                           workspace member: example workflow + Click CLI
│   ├── src/harness_graphs/           workflow code, configs/, prompts/, skills/, data/
│   └── tests/
└── evals/                            workspace member: AI-as-a-judge eval CLI
    ├── src/harness_evals/            runner, judges, checks, datasets, suites/, prompts/
    └── tests/
```

## 3. The agent loop (ReactAgent and GatedReactAgent)

One graph builder (`agents/react_graph_builder.py`) produces both variants. The gated
variant adds `gate` and its routes.

```
START → prepare_turn → call_model ─┬─(tool calls)──────────→ execute_tools ─┐
             ▲                     └─(no tool calls)─→ remind_to_emit ──┐    │
             │                                                          │    │
             └──────────────────────── call_model ◄─────────────────────┘    │
                                                                             ▼
        route_after_tools: no valid candidate output ──────────────────→ call_model
                           candidate output + gate enabled + gate not yet run → gate
                           candidate output otherwise ─────────────────→ finalize → END
        gate: approved → finalize → END ; rejected → call_model (feedback appended)
```

- **prepare_turn** appends the new task as a user message and resets the per-turn
  counters. The conversation history persists across turns when a checkpointer is set.
- **call_model** builds a `ModelRequest` from three parts:
  - the frozen system prompt (the rendered Jinja template plus the skills index);
  - the full message history;
  - the bound tool definitions, sorted by name, with `emit_output` last.

  It calls `ModelClient.complete`, then appends the assistant message unchanged,
  thinking blocks included. It raises `AgentIterationLimitError` past `max_model_calls`.
- **execute_tools** handles every `tool_use` block of the last assistant message.
  - It returns **one** user message holding all the `tool_result` blocks, in call order.
  - Invalid arguments, unknown tools and tool exceptions become `is_error` results with
    readable feedback (self-healing). Too many consecutive failures raise
    `ToolFailureLimitExceededError`.
  - The `emit_output` call is validated against the output Pydantic model.
    - Valid: the output becomes the turn's *candidate output*. Its `tool_result` is
      deferred to `gate` or `finalize`, so the history stays valid.
    - Invalid: the `tool_result` carries the validation feedback. Too many invalid
      attempts raise `StructuredOutputAttemptsExhaustedError`.
- **remind_to_emit** runs when the model ends its turn without calling any tool. It
  appends a user reminder to call `emit_output`. Repeated misses count as structured
  output failures.
- **gate** (gated variant only) runs once per turn and never again in that turn.
  - It renders the transcript and the candidate output into the verifier prompt.
  - It calls `StructuredCompletion` (a separate model call with its own settings) to get a
    `GateVerdict{approved, feedback}`.
  - Rejected: it appends the deferred `emit_output` `tool_result` carrying the feedback,
    clears the candidate, and routes back to `call_model`.
  - Approved: it routes to `finalize`.
  - Because `gate_run_count` is then 1, the next valid candidate goes straight to
    `finalize`.
- **finalize** appends the deferred `emit_output` `tool_result` ("output accepted"), so
  the stored history is always a valid conversation for the next turn. It also stores
  the validated output as a JSON dict.

`AgentResult[OutputModel]` is returned. It holds:
- the validated Pydantic output;
- the thread id;
- token usage;
- the model and tool call counts;
- the gate verdict;
- the prompt version labels.

## 4. Supervisor and subagents

A `SupervisorAgent` is the same ReAct loop. Its toolset contains one **delegation tool**
per injected subagent, for example `delegate_to_fact_checker(task, context)`.

- A delegation tool calls `subagent.run(task, runnable_config=child_config)`. The child
  config comes from `runtime.derive_child_runnable_config`, with the same `thread_id`
  and the agent path extended by the subagent's name.
- The subagent runs its own compiled graph with **its own state schema and its own
  message list**. The supervisor's messages never enter the subagent's state, and the
  reverse is also true. Only the task text goes in, and only the validated output JSON
  comes back as the tool result.
- Subagent failures that are `HarnessError`s become error tool results, so the
  supervisor can recover. Configuration errors propagate.
- Delegation calls made in the same assistant message run sequentially (decision D3a in
  `contracts/agents.md`). Ordinary tools run concurrently.

## 5. Configuration and the RunnableConfig cascade

**Every config is validated by a Pydantic model and loaded through the shared loader
functions in `base_harness.config`.**
- These are `load_settings`, `load_packaged_settings`, `parse_settings_text` and
  `validate_settings_sequence`.
- This covers deployment YAML, packaged YAML, prompt and skill frontmatter, eval suites
  and eval datasets.
- Only `config/yaml_loading.py` imports `yaml`, and an architecture test enforces it.

Configuration comes from three layers. A higher layer overrides a lower one, and the
result is a new frozen object each time:

1. **Packaged defaults.** Pydantic field defaults, plus YAML that ships with a package
   (for example `harness_graphs/configs/*.yaml`).
2. **Deployment YAML**, loaded with `config.load_settings(path, SettingsType, overrides)`.
   It supports `${env:NAME}` and `${env:NAME:-default}` interpolation and deep-merges
   override mappings.
3. **Run-scoped overrides**, set in a `RunSettings` built by the caller (for example
   from CLI flags). `runtime.build_root_runnable_config` places it in
   `config["configurable"]["base_harness_run_settings"]`.
   - Each agent reads the `RunContext` from its `RunnableConfig` on every model call. It
     applies `RunSettings.agent_overrides[agent_name]` with
     `runtime.apply_agent_overrides(settings, overrides)`.
   - Because subagents receive derived child configs, the overrides cascade to any depth.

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
    exactly.
- **Versioning.**
  - Each prompts directory has a `prompt_versions.json` manifest mapping
    `name → {version, fingerprint}`. The fingerprint is the sha256 of the template plus
    everything it includes, transitively, with line endings normalised.
  - `.githooks/pre-commit` runs `base-harness-prompts pre-commit`. It recomputes the
    fingerprints from the **git index**, bumps the versions that changed, and stages the
    manifests.
  - `.githooks/prepare-commit-msg` adds a `Prompt-Version: <name> v<N> (<fingerprint12>)`
    trailer for each version changed in the commit, so `git log` shows which prompt
    versions each commit introduced.
  - At runtime `RenderedPrompt.version_label` is `name@v3#abcdef123456`, with a `+dirty`
    suffix if the file differs from the manifest. Every model-call event, the trace log
    and `AgentResult.prompt_versions` carry these labels.
- **Skills.**
  - A skill is `<skills_dir>/<skill-name>/SKILL.md`: YAML frontmatter (`name`,
    `description`) plus a Markdown body.
  - An agent's `SkillSettings` selects skills. The system prompt then lists each skill's
    name and description (the frozen skills index), and the agent gets a bound
    `load_skill(skill_name)` tool that returns the body. This is progressive disclosure,
    as in Claude Code.

## 7. Cross-cutting concerns

**Errors.**
- Every error raised by the library is a `HarnessError` with an `error_code` (a
  `StrEnum`), a `message`, an optional `hint` and `details`.
- `HarnessError.render()` gives a readable multi-line message for terminals.
- `errors/error_catalogue.py` maps every code to its class. A test checks that the
  catalogue is complete.
- SDK and LangGraph exceptions are translated at the boundary (`models/error_translation.py`,
  `agents/` for `GraphRecursionError`).

**Observability.**
- Nodes and tools emit typed, frozen events (`observability/events.py`) to an injected
  `EventDispatcher`. The dispatcher fans each event out to sinks, and a failing sink is
  logged, never raised.
- Sinks:
  - `TraceLoggingSink`: LangChain-style readable lines on the `base_harness.trace`
    logger, indented by agent depth.
  - `MetricsSink`: feeds a thread-safe `MetricsRegistry` that counts tokens (input,
    output, cache write, cache read) per model and agent, tool successes and failures,
    latency, structured output retries and gate verdicts.
  - `JsonlEventSink`: exports events for production analysis.

**Prompt caching** (decision D6). `models/cache_breakpoints.py` adds cache markers to the
outgoing request parameters only; the stored history is never touched.
- One explicit `cache_control` goes on the last system block.
- Top-level automatic `cache_control` covers the conversation tail.
- Settings: `enabled` (default true), `time_to_live` (`5m` or `1h`), `cache_system_prompt`
  and `automatic_conversation_caching`.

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

**Fake Bedrock.**
- `base_harness.testing.FakeBedrockServer` is a real HTTP server on `127.0.0.1` that
  speaks the Bedrock Mantle Messages API, as JSON or as SSE streams.
- It is driven by a `SimulatedModelPolicy`: scripted, rule-based, or routed by system
  prompt.
- It records every request in a `RequestJournal`, so tests can assert on what crossed the
  wire: cache markers, thinking blocks returned unchanged, tool results grouped in one
  message, and model id and effort.
- The real SDK client signs requests with dummy AWS credentials and points at it through
  `base_url`.

**Test levels.**
- **Unit tests** cover each module, including failing-input tests for every validator.
- **Integration tests** run real graphs against the fake server with real tools, real
  SQLite checkpointers, real prompt and skill files, and a real event pipeline.
- **End-to-end tests** run the `harness-graphs` and `harness-evals` CLIs in-process with
  `CliRunner` and as real subprocesses.
- **Architecture tests** cover:
  - import boundaries;
  - every module having a module docstring of at least 8 lines;
  - no source file over 200 lines;
  - error catalogue completeness;
  - the library importing without the workspace members.
- **Live tests** (`@pytest.mark.live`) are skipped unless `BASE_HARNESS_LIVE_TESTS=1`
  is set and AWS credentials exist. They never run without the user's approval.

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
     tool configs and outputs;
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
10. Type-check with `mypy --strict`, and lint with ruff (`pyproject.toml`). Keep
    `# type: ignore` rare, with a code and a reason.
11. Tests: unit tests for every public function, including at least one failing-input
    test per validator. Integration tests use `base_harness.testing`, not mocks. Never
    call real Bedrock.
12. Every config (YAML files, frontmatter, eval suites and datasets) is a Pydantic model
    loaded through the shared `base_harness.config` loaders. Never call `yaml.*` or
    `Model.model_validate(raw_yaml)` anywhere else.
13. Never read, print or commit secrets. Credentials come from the environment or the
    AWS profile chain only.
