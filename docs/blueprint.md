# Blueprint: the rigid build plan (2026-12-21)

This blueprint and the per-package contracts in `docs/contracts/` are the **complete**
specification. They define every file, public name, field, behaviour, error and test.

**Rule for every author: implement exactly what is written.** Do not add any of:
- modules or public names;
- settings or events;
- error codes, checks, helpers or tests;
- defensive branches.

If something you need is missing, ambiguous or contradictory, **stop and report it**.
Never decide it yourself. Every file keeps the coding rules in `architecture.md` §9: a
contract docstring, at most 200 lines (the budgets below are targets), and verbose names.

---

## 1. Decisions (user steers of 2026-12-21; binding)

| # | Decision |
|---|---|
| L1 | **Keep the error catalogue**: the `ErrorCode` StrEnum, `ERROR_CATALOGUE` and `describe_error_catalogue`, trimmed to the 26 codes in `contracts/core.md`. |
| L2 | **Keep process-level metrics**: `MetricsRegistry` holds process totals plus per-run aggregates. Remove invocation paths, eviction, `usage_for` and `is_running`. A run's aggregate is removed explicitly with `finish_run`. |
| L3 | **Config is not fault tolerant**: `yaml.safe_load`, then strict Pydantic JSON-mode validation. A wrong config raises the raw exception (`FileNotFoundError`, `yaml.YAMLError`, `TypeError`, `pydantic.ValidationError`). No custom YAML rules, no error rewording, no default checker, no `updated_settings`. |
| L4 | **One simple state per agent**: `AgentState` has 6 fields. One invocation is one task and gives one validated output. No turns, no per-turn resets, no open-tail repair. A subagent is a separate compiled graph with its own state. |
| L5 | **One loop cap**: `max_model_calls` per invocation also bounds the self-healing retries. There are no separate invalid-output, missing-output or tool-failure counters. |
| L6 | No simulation mode. No refusal fallback. No retry loop of our own: the SDK retries (`max_retries` from the provider settings). |
| L7 | **Out-of-the-box where it is simpler**: stdlib `http.server` (fake server); Jinja `FileSystemLoader` and `meta.find_referenced_templates`; langchain_core `patch_config`; LangGraph `InMemorySaver` and `AsyncSqliteSaver`; Pydantic `model_json_schema` (tool schemas); the SDK's `messages.stream(...).get_final_message()`; `argparse` and `click`; `sqlite3`. |
| L8 | **From scratch, for extensibility**: the error catalogue; the custom types (identifiers, `TokenUsage`, `ToolCall`, `ImmutableMapping`, message helpers); the observability events, sinks and metrics; prompt versioning. |
| L9 | **Explicit composition, no factory**: the composition root constructs each agent in code and injects its subagents, output model and dependencies. Settings are flat: no discriminated agent unions, no import-string model references, no agent-tree validation. |
| L10 | **The gate verifier is one single model call** (user, 2026-12-21). It is not an agent: no tools, no loop, no retry. It uses the API's structured outputs (`output_config.format` with `GateVerdict`'s JSON schema), available on the Anthropic API and on Bedrock. An eval judge is a `ReactAgent[JudgeVerdict]`. There is no separate structured-completion loop. |
| L11 | Tool calls run sequentially, in call order. No tool timeouts. |
| L12 | The run budget is one `RunBudgetLedger` object per run, carried in `RunContext`. No ledger keyed by run id. |
| L13 | **Prompts**: no frontmatter. The version check reads the working tree only. Pre-commit runs `check` on explicit directories, with no git index reads. |
| L14 | The library ships one tool, `sqlite_query`, the brief's config-injection example; graphs reuses it. |
| L15 | **Providers**: the SDK client is built in the provider's constructor, and `__aexit__` closes it. No lifecycle states, no credential preflight. The provider YAMLs are repo examples in `graphs/configs/providers/`, not packaged presets. |
| L16 | **Process**: an author's brief quotes its contract verbatim. G2 is one review (the big 3 first, then conformance with this blueprint and correctness) plus one verification. Mutants are used only where a reviewer doubts a test. |

## 2. Final file map (library: `src/base_harness/`)

Marks:
- `=` keep unchanged;
- `~` change as the contract says;
- `+` new;
- `R` rewrite.

Files not listed are deleted.

```
errors/        __init__ ~, base_error =, error_codes ~, error_catalogue ~,
               configuration_errors ~, prompt_errors ~, skill_errors ~, tool_errors ~,
               model_errors ~ (refusal not recoverable), agent_errors ~                                  (core.md)
types/         __init__ =, identifiers ~ (L1), enumerations =, usage =, messages ~ (N4),
               tool_calls =, immutable_mapping =                               (core.md)
config/        __init__ ~, settings_base ~, frozen_mapping ~, settings_loading R (core.md)
runtime/       __init__ ~, run_settings ~, run_budget_settings ~, run_budget_ledger +,
               run_context R, runnable_config R                             (runtime.md)
checkpointing/ __init__ ~, checkpointer_settings ~, checkpointer_factory ~  (runtime.md)
observability/ __init__ ~, event_scope ~, events ~, agent_events ~, call_events ~, event_dispatcher ~,
               trace_wording +, trace_formatting R, trace_sink ~, metrics_accumulator ~,
               metrics_snapshot ~, metrics_registry ~, metrics_sink =, jsonl_event_sink =,
               logging_configuration ~, observability_settings ~      (observability.md)
providers/     __init__ ~, model_provider ~, provider_settings ~, model_pricing ~,
               anthropic_provider ~, bedrock_provider ~, bedrock_errors +,
               provider_factory ~                                         (providers.md)
prompts/       __init__ R, prompt_library R, rendered_prompt ~, fingerprinting R,
               version_manifest ~, versioning R, versioning_cli R            (prompts.md)
prompt_templates/  __init__ ~ (docstring: no frontmatter), react_agent_system.md.j2 +, gate_review.md.j2 +,
               gate_verifier_system.md.j2 +, prompt_versions.json +          (prompts.md)
testing/       __init__ R, fake_claude_server R, request_handler +, claude_surfaces ~,
               recorded_request ~, request_journal ~, simulated_policies ~,
               simulated_responses ~, simulated_errors ~, message_validation +,
               request_validation +, stream_encoding +, aws_event_stream =,
               environment =, testing_errors ~                               (testing.md)
models/        __init__ +, model_settings +, model_request +, request_parameters +,
               error_translation +, model_client +                            (models.md)
tools/         __init__ +, tool_definition +, tool_registry +, tool_binding +,
               agent_tool +, validation_feedback +, tool_executor +            (tools.md)
tool_library/  __init__ +, sqlite_query +                                      (tools.md)
skills/        __init__ +, skill_catalogue +, load_skill_tool +              (prompts.md)
agents/        __init__ +, agent_settings +, agent_state +, agent_protocol +,
               agent_result +, agent_dependencies +, emit_output +, gate +, transcript +,
               loop_parts +, model_node +, tools_node +, gate_node +, graph_builder +, agent_loop +,
               react_agent +, gated_react_agent +, supervisor_agent +, delegation_tool +,
               workflow_node +                                                (agents.md)
composition/   __init__ +, runtime_settings +, harness +                      (agents.md)
```

Layers (imports only go downward; same-layer imports are allowed only where listed):

```
0 errors, types (types -> errors)
1 config
2 runtime, checkpointing, observability, providers
3 models, prompts, tools (tool_library -> tools)
4 skills
5 agents
6 composition
side testing (stdlib only; imported by tests only)
outside graphs -> base_harness; evals -> base_harness, harness_graphs; nothing imports evals
```

Deleted packages and ideas, for the record:
- `structured_output/` (it becomes `agents/emit_output.py`);
- the planned factory, agent tree and `ModelReference`;
- retries and fallbacks;
- `StructuredCompletion`;
- frontmatter;
- presets;
- the dispatcher factory;
- checkpoint inspection;
- the simulation.

## 3. How the parts fit (one run of the example workflow)

1. The graphs CLI loads two configs:
   - `WorkflowSettings`, packaged, with `load_packaged_settings`;
   - `ProviderSettingsDocument`, from `--provider-config PATH`, with `load_settings`.
2. `async with open_harness(settings.runtime, provider_settings, tool_definitions=...,
   provided_tool_configurations=..., prompt_directories=..., skills_directory=...,
   git_commit=...) as harness` (composition) does these steps in order:
   1. configures logging;
   2. builds the provider (`build_model_provider`);
   3. builds the `MetricsRegistry` and the `EventDispatcher` with its sinks: trace,
      metrics, and JSONL when a path is set;
   4. builds the `ClaudeModelClient`, `PromptLibrary`, `ToolRegistry` and skill
      catalogue;
   5. opens the checkpointer.
   On exit it closes the checkpointer and the provider.
3. `graphs/composition.py` constructs the agents explicitly with
   `harness.agent_dependencies`, each with its output model:
   - the planner `ReactAgent`;
   - the analyst `SupervisorAgent`, with a `ReactAgent` subagent;
   - the reporter `GatedReactAgent`.
   It then compiles the workflow with `harness.checkpointer`.
4. `harness.root_config(thread_id=..., run_settings=...)` builds the root `RunnableConfig`:
   - `thread_id`;
   - a `RunContext` holding a fresh run id, an empty agent path, the `RunSettings` and a
     new `RunBudgetLedger`;
   - `recursion_limit`.
5. Each workflow node (`agent_workflow_node`) calls `agent.run(task, config)`. `AgentLoop`
   then:
   1. derives the child config (agent path + its name, its own recursion limit) with
      `patch_config`;
   2. emits `AgentRunStarted`;
   3. invokes its compiled graph with a fresh `AgentState`.
6. The agent graph runs: `call_model → execute_tools → (call_model | gate | END)`, and
   `gate → (call_model | END)`.
   - `call_model` asks `ClaudeModelClient.call`. The client reserves budget, emits events,
     streams through the provider's SDK client and records usage and cost.
   - `execute_tools` handles tools, delegations, `load_skill` and `emit_output`. A
     delegation is `subagent.run(task, config)`, so the cascade continues to any depth
     with the same `thread_id`.
   - `gate` makes one structured-output model call for the verdict, once per invocation.
7. The validated output is returned as an `AgentResult`. The workflow stores
   `output_json`. After the run, the CLI prints `harness.metrics.finish_run(run_id)`.

Errors:
- SDK exceptions are translated once, in `models/error_translation.py`.
- A `HarnessError` with `recoverable_by_model` becomes an `is_error` tool result: in a
  tool, a delegation or `load_skill`.
- Everything else propagates. The CLI prints `HarnessError.render()` and exits 1. Any
  other exception crashes with its traceback, config errors included (L3).

## 4. Work packages (order and parallelism)

Each work package (WP) is one author whose brief names its committed contract file(s) as
the whole specification, plus §1 of this file. Then a lean G2. Commits are small, pushed,
green and limited to the WP's paths.

| WP | Scope | Contract | Runs |
|---|---|---|---|
| L5 | testing (fake server rewrite), plus the testing-API calls in the provider round-trip test | testing.md | wave 1, in parallel with L3a |
| L3a | runtime, checkpointing | runtime.md | wave 1, in parallel with L5 |
| L3b | providers | providers.md | wave 2, in parallel with L4 (needs L5's testing API) |
| L4 | observability | observability.md | wave 2, in parallel with L3b (needs L3a: the old `run_context.py` builds `EventScope` with `invocation_path`) |
| L2 | prompts rewrite, the hook, prompt_templates | prompts.md (prompts part) | after wave 2, alone |
| L1 | errors and config cuts | core.md | after L2, alone |
| N1 | models | models.md | after L1 |
| N2 | tools, tool_library | tools.md | after L1, in parallel with N1 |
| N3 | skills | prompts.md (skills part) | after N2 |
| N4 | agents and the library templates | agents.md | after N1 and N3 |
| N5 | composition | agents.md (composition part) | after N4 |
| N6 | graphs | graphs.md | after N5 |
| N7 | evals | evals.md | after N6 |

Notes on the order:
- **The core cuts (L1) run last among the L work packages.** Every other L work package
  first stops using each name that `core.md` deletes: the config helpers, the deleted
  error classes and `updated_settings`. L1 then deletes them with nothing left to break.
  Until then, the landed config pipeline keeps working for everyone.
- The two WPs of a wave touch disjoint files. Each author runs only their own package's
  tests until they finish, then the full suite, ruff and mypy. Failures that lie only in
  the other WP's files are reported, never fixed. The orchestrator runs the full suite
  after both finish.
- L2 runs alone, because the pre-commit hook imports `prompts`.
- After every WP, the full suite, ruff and mypy are green.

## 5. Size targets

| Area | Source lines | Test lines |
|---|---|---|
| Landed packages after the L work packages | about 7.5k (from 14.1k) | about 5k (from 13.2k) |
| New library packages (models … composition) | about 4.5k | about 3k |
| graphs | about 0.9k | — |
| evals | about 0.7k | — |
