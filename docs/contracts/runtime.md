# Contracts: `observability/`, `runtime/`, `checkpointing/` (WP6)

These packages are layer 2. They import `errors`, `types`, `config`, `langgraph` and
`langchain_core.runnables.RunnableConfig` (`runtime` and `checkpointing` only). The one
same-layer import is `runtime` → `observability` (`EventScope` only); `observability`
never imports `runtime`.

LangGraph 1.3.3 facts are in `.scratch/research/langgraph-semantics.md`:
- Nodes get `config` injected by parameter name, annotated `RunnableConfig`.
- Each task receives a **shallow** copy of `config` and `configurable`, so nested
  objects are shared. Values placed in `configurable` must therefore be immutable.
- `str`, `int`, `float` and `bool` values in `configurable` are copied into checkpoint
  metadata, so they must never hold secrets.
- The default `recursion_limit` is 10007, so we always set it explicitly.
- A child graph invoked inside a node with the node's config sees the same `thread_id`
  and the same `configurable` keys.

---

## `observability/`

| File | Contract |
|---|---|
| `event_scope.py` | `@dataclass(frozen=True, slots=True) class EventScope{thread_id: ThreadId \| None, run_identifier: RunIdentifier \| None, agent_path: tuple[AgentName, ...], invocation_path: tuple[InvocationIdentifier, ...]}`. `invocation_path` runs parallel to `agent_path`: the same length (checked in `__post_init__`, `ValueError`), one entry per nested agent invocation, so two runs of the same agent in one run have distinct paths. `EventScope.unscoped() -> EventScope` (classmethod) has `None` ids and empty paths, for work outside a run (eval judges, unit tests). Built inside runs by `RunContext.event_scope()`. |
| `events.py` | Frozen `@dataclass(frozen=True, slots=True)` event types. **Every event has `scope: EventScope` and `occurred_at: float`** (wall clock, injected by the emitter); no event has separate `agent_path` or `thread_id` fields. Events: `AgentRunStarted{agent_kind: str, task_preview: str, prompt_version_labels: tuple[str, ...], run_label: str \| None, run_tags: tuple[str, ...]}` (the run's `RunSettings.run_label` and `RunSettings.tags`, copied by the emitter from `RunContext.run_settings`; they reach the root agent's trace line and every JSONL run-start record), `AgentRunFinished{model_call_count, tool_call_count, usage: TokenUsage (this invocation and everything beneath it, as AgentResult.usage), duration_seconds, outcome: Literal["succeeded","failed"], error_code: str \| None}`, `ModelCallStarted{model_identifier, provider_name: str, message_count, prompt_version_labels: tuple[str, ...]}`, `ModelCallCompleted{model_identifier, provider_name, usage, latency_seconds, stop_reason, text_preview: str, thinking_preview: str, tool_call_names: tuple[ToolName, ...], prompt_version_labels, request_identifier}`, `ModelCallFailed{model_identifier, provider_name, error_code, latency_seconds}`, `ModelCallRetried{model_identifier, provider_name, attempt: int, error_code: str, delay_seconds: float}`, `ModelRefusalFallbackUsed{original_model_identifier, fallback_model_identifier, provider_name, category}`, `ToolCallStarted{tool_name, tool_call_identifier, arguments_preview}`, `ToolCallCompleted{tool_name, tool_call_identifier, succeeded: bool, error_code, duration_seconds, output_preview}`, `StructuredOutputRejected{attempt_number, feedback_preview}`, `StructuredOutputMissing{attempt_number}`, `StructuredOutputAccepted{output_model_name}`, `GateVerdictIssued{approved: bool, feedback_preview}`, `SubagentDelegationStarted{subagent_name, task_preview}` and `SubagentDelegationFinished{subagent_name, succeeded, error_code}`. `HarnessEvent` is the union. Model identifiers in events are always the neutral ids that were requested, and every model-call event names the `provider_name` that served it. `event_name(event) -> str` gives the snake_case name for JSONL. Every `*_preview` field comes from `EventDispatcher.preview(...)` at the emitting site, so emitters need no limit of their own. Prompt versions reach the logs through `AgentRunStarted`, `ModelCallStarted` and `ModelCallCompleted` (there is no prompt-rendering event: prompts are rendered at assembly time, outside any run). To stay within 200 lines per file, the event classes live in `agent_events.py` (agent runs, structured output, gate verdicts, delegations) and `call_events.py` (model and tool calls). `events.py` re-exports them alongside `HarnessEvent` and `event_name`. |
| `text_preview.py` | `preview_text(text: str, limit: int) -> str` collapses whitespace runs into single spaces, strips the ends, and cuts a longer result to `limit - 1` characters plus `"…"` (never more than `limit` characters). `preview_mapping(mapping, limit) -> str` writes single-line JSON with sorted keys, `", "` and `": "` separators and non-ASCII text kept (the `{"query": "SELECT ..."}` form in the trace below). Nested mappings become objects and other non-JSON values become their `str()`. It then shortens the result with `preview_text`. Both raise `ConfigurationError` when `limit < 1`. Emitters do not call them directly: they call `EventDispatcher.preview`, which supplies the limit. |
| `event_dispatcher.py` | `class EventSink(Protocol)`: `handle(event: HarnessEvent) -> None`. `class EventDispatcher`: `__init__(sinks: Sequence[EventSink], *, max_preview_characters: int, wall_clock: Callable[[], float] = time.time)`. A limit below 1 raises `ConfigurationError`. Its methods are `emit(event)`, `now() -> float` and `preview(content: str \| Mapping[str, object]) -> str`. The dispatcher **owns the preview limit**: `build_event_dispatcher` passes `ObservabilitySettings.max_preview_characters`. `preview` gives `preview_text` for text and `preview_mapping` for a mapping (tool arguments), both with that limit. It is the one way event producers (model client, tool executor, agent runner) make a `*_preview` field, so they need no setting of their own. `emit` calls each sink in order; a raising sink is logged at ERROR on `base_harness.observability` and dispatch continues. `EventDispatcher.silent(*, max_preview_characters)` has no sinks, for tests. Thread-safe; sinks must be too. |
| `trace_line.py`, `trace_line_descriptions.py`, `trace_call_lines.py` | Internal (not re-exported). `trace_line.py` defines `TraceLine{text, preview, separator, closing, full_only, boundary}` and the shared `preview_line` and `outcome_text` helpers. `trace_line_descriptions.describe_event(event) -> tuple[TraceLine, ...]` holds the wording of every line below. It words agent runs, outputs, gate verdicts and delegations itself, and model and tool calls through `trace_call_lines.py`. None of them apply verbosity, shortening or indentation. |
| `trace_formatting.py` | Pure `format_trace_lines(event, *, verbosity: TraceVerbosity, max_preview_characters: int) -> tuple[str, ...]` produces the lines below, filtered by the verbosity table, with each preview shortened by `preview_text`. Indentation is two spaces per level of `max(len(scope.agent_path) - 1, 0)`. Agent boundaries (`>`/`<`) start at that indentation and every other line is indented two spaces more. |
| `trace_settings.py` | Re-exports `TraceVerbosity` (defined only in `types/enumerations.py`). `class ObservabilitySettings(HarnessSettings)`: `trace_verbosity: TraceVerbosity = TraceVerbosity.SUMMARY`, `max_preview_characters: int = 400` (`>= 1`), `maximum_tracked_runs: int = 1024` (`>= 1`; passed by the composition root to `MetricsRegistry`), `jsonl_event_path: Path \| None = None` (`None` means no JSONL export). Colour is a console concern and lives on `LoggingSettings`. These fields are the only definition of the observability defaults. There is no switch to turn metrics off. Observability never knows prices: they belong to the provider (`providers.PriceTable`). |
| `trace_sink.py` | `TRACE_LOGGER_NAME = "base_harness.trace"`: the logger that `build_event_dispatcher` gives the sink and that `configure_logging` formats with a bare `%(message)s`. `TraceOutcome = Literal["success", "failure", "warning"]` and `TRACE_OUTCOME_ATTRIBUTE = "trace_outcome"`. `class TraceLoggingSink(logger: logging.Logger, verbosity, max_preview_characters)` (every argument required) logs each formatted line as one plain-text INFO record. Its verbosity is fixed at construction. Records of events with an outcome carry it as the `trace_outcome` extra: `success` for finished runs, tool results, finished delegations, accepted outputs and gate approvals; `failure` for failed runs, tool errors, failed model calls and failed delegations; `warning` for gate rejections. Messages never contain ANSI codes. |
| `metrics_accumulator.py` | Internal (not re-exported). `MetricsAccumulator` holds the mutable counters for one scope (one run, or the whole process): `record(event)` and `snapshot() -> MetricsSnapshot`. It is not thread-safe on its own; the registry calls it under its lock. Agent paths are joined with `/`, and an empty path is not counted per agent. |
| `metrics_registry.py` | `class MetricsRegistry(*, maximum_tracked_runs: int)` (required: the composition root passes `ObservabilitySettings.maximum_tracked_runs`; a limit below 1 raises `ConfigurationError`), thread-safe (`threading.Lock`). `record(event)` aggregates, per `scope.run_identifier`, by model, by agent path (for snapshots and observability) and by invocation path (for `usage_for`), plus a global total; events without a run identifier count only in the global total. Token usage comes **only** from `ModelCallCompleted` (never from `AgentRunFinished`, which would double count). It also counts calls, failures, retries, latency (count, total, maximum), per-tool calls, failures and duration, output rejections and missing calls, accepted outputs, gate verdicts, refusal fallbacks and delegations. `snapshot(run_identifier: RunIdentifier \| None = None) -> MetricsSnapshot` (`None` = global). `usage_for(run_identifier: RunIdentifier, invocation_path_prefix: tuple[InvocationIdentifier, ...]) -> TokenUsage` sums every `ModelCallCompleted` in that run whose `invocation_path` starts with the prefix (`()` = the whole run): the invocation and everything beneath it, including its gate, structured-output retries, refused calls, fallbacks and subagent invocations, failed ones included. A prefix that matches nothing gives `TokenUsage()`. **Retention:** each run counts its open invocations (`AgentRunStarted` minus `AgentRunFinished`). Past `maximum_tracked_runs` runs, the least recently used *finished* run (no open invocation) is dropped. Recording to or reading a run marks it most recently used. A running run is never dropped, so more runs than the limit are kept while they run. **Reading a run the registry does not hold** (no event of it arrived, or it finished and was dropped) raises `ConfigurationError` (`run_identifier` and `maximum_tracked_runs` in `details`), so a read never returns silently wrong usage. Metrics are in-process only. |
| `metrics_snapshot.py` | `class MetricsSnapshot(HarnessDataModel)` with nested frozen models `ModelMetrics{usage, call_count, failure_count, retry_count, latency_count, latency_total_seconds, latency_maximum_seconds}`, `AgentMetrics{usage, run_count, failed_run_count, model_call_count, model_failure_count, tool_call_count, tool_failure_count}`, `ToolMetrics{call_count, failure_count, duration_total_seconds}` and `OutputMetrics{rejected_count, missing_count, accepted_count, gate_approved_count, gate_rejected_count}`. Its fields are `total_usage`; `models`, `agents` and `tools`, `FrozenMapping`s keyed by model id, agent path joined with `/`, and tool name; `outputs`; `refusal_fallback_count`, `delegation_count` and `delegation_failure_count`. Methods: `usage_by_model() -> Mapping[ModelIdentifier, TokenUsage]` (neutral ids), `render_summary() -> str` (multi-line, for the CLI; tokens, calls and counts, no cost). A caller that wants a cost prices the usage with its provider: `provider.price_table.cost_of_usage_by_model(snapshot.usage_by_model())`. |
| `metrics_sink.py` | `class MetricsSink` satisfies `EventSink` structurally (no inheritance) and forwards each event to `MetricsRegistry.record`. |
| `jsonl_event_sink.py` | `class JsonlEventSink(path: Path)` creates parent directories and opens the file for appending (UTF-8, `\n` line endings) at construction. It writes one JSON object per event: `{"event": name, "scope": {"thread_id", "run_identifier", "agent_path": [...], "invocation_path": [...]}, "occurred_at", ...fields}`, with `TokenUsage` as a dict, tuples as lists, sorted keys and non-ASCII text kept. Writes happen under a lock and each line is flushed. `close()` is idempotent. It raises `ConfigurationError` (path in `details`) when the directory or file cannot be opened, and when `handle` is called after `close()`. |
| `logging_configuration.py` | `class LoggingSettings(HarnessSettings)`: `level: Literal["DEBUG","INFO","WARNING","ERROR"] = "INFO"`, `trace_level: Literal["DEBUG","INFO","WARNING","ERROR"] = "INFO"`, `json_format: bool = False`, `use_colour: bool = False` (ANSI colour for console trace lines only), `log_file_path: Path \| None = None` (`None` means no file handler), `quiet_loggers: tuple[str, ...] = ("httpx", "httpx2", "httpcore", "httpcore2", "anthropic", "botocore", "urllib3")` (set to WARNING). `configure_logging(settings) -> None` is idempotent: it removes only the handlers it installed, which it recognises by name. It also closes them. It installs one console handler (the trace logger gets a bare `%(message)s` formatter, coloured with `use_colour`) and an optional file handler (text or JSON, never coloured). A log file that cannot be opened raises `ConfigurationError` (path in `details`). |
| `log_formatters.py` | Internal (not re-exported). `build_record_formatter(*, json_format)` gives the text format `%(asctime)s %(levelname)s %(name)s: %(message)s` or `JsonFormatter`. `ConsoleFormatter(record_formatter, *, use_colour)` shows trace records as their bare message. With `use_colour`, it wraps a record that carries a `trace_outcome` in ANSI colour (green `success`, red `failure`, yellow `warning`). It passes other records to `record_formatter`. `JsonFormatter` emits `{timestamp, level, logger, message}` plus every extra (`trace_outcome` included) and an `exception` text. ANSI codes appear only in console output, never in file or JSON records. |
| `dispatcher_factory.py` | `class Closeable(Protocol)`: `close() -> None`. `build_event_dispatcher(settings: ObservabilitySettings, *, metrics_registry: MetricsRegistry) -> tuple[EventDispatcher, tuple[Closeable, ...]]` gives the dispatcher `settings.max_preview_characters` and wires its sinks in this order: the metrics sink, always (metrics are always collected because `AgentResult.usage` reads them); the trace sink on `TRACE_LOGGER_NAME`; the JSONL sink when a path is set. The closeables are the JSONL sink when present, else `()`. The composition root closes them. |
| `__init__.py` | Re-exports the public names of every module above (`Closeable`, `TRACE_LOGGER_NAME`, `TraceOutcome` and `TRACE_OUTCOME_ATTRIBUTE` included). The internal `trace_line.py`, `trace_line_descriptions.py`, `trace_call_lines.py`, `metrics_accumulator.py` and `log_formatters.py` are not re-exported. |

Trace format, produced by `format_trace_lines` (at `full`):

```
> Entering agent analyst (gated_react) [thread 3f2a…] label: nightly tags: sales, eu prompts: analyst_system@v3#abcdef123456
  Task: <task preview>
  Thought: <thinking summary preview>
  Text: <text preview>
  Model: claude-opus-5-5 via anthropic | in 1200 (cache read 900, write 0) | out 340 | 2.31 s | stop tool_use
  Invoking: `sqlite_query` with `{"query": "SELECT ..."}`
  Tool result `sqlite_query` (12 ms): {"columns": ...}
  Tool error `calculator` (1 ms, tool.execution_failed): calculator failed: ZeroDivisionError ...
  Model call failed: claude-opus-5-5 via bedrock (model.rate_limited) after 0.50 s
  Retrying model call via bedrock (attempt 1, model.rate_limited) in 1.2 s
  Refusal fallback via anthropic: claude-opus-5-5 -> claude-sonnet-5-5 (category cyber)
  Output rejected (attempt 1): field.path: ...
  Output missing (attempt 2)
  Output accepted: AnalysisReport
  Gate: REJECTED - <feedback preview>
  Delegating to fact_checker: <task preview>
  Delegation to fact_checker: failed (agent.iteration_limit_exceeded)
< Finished agent analyst: succeeded | 4 model calls | 6 tool calls | in 5200 / out 1100 | 12.4 s
```

`in` counts are total input tokens (cache reads and writes included). `[thread 3f2a…]`
shows the first four characters of the thread id. The run's `label:` and `tags:` (from
`RunSettings`, carried by `AgentRunStarted`) appear on the root agent's line only (an
agent path of at most one entry), each only when set; `prompts:` appears on every
agent's line when it has labels. The outcome reads `succeeded`,
`failed` or `failed (<error code>)`. A tool error shows its error code at every
verbosity.

| Verbosity | Lines shown |
|---|---|
| `silent` | None. |
| `summary` | Agent start (with prompt version labels; the root agent's start, with the run label and tags, and its finish are the run's) and finish; delegation start and finish; tool calls (`Invoking`, `Tool result`, `Tool error`); failed model calls and model-call retries; structured-output rejections and missing calls; refusal fallbacks; gate verdicts. No previews. Every failure is visible here. |
| `full` | Everything in `summary`, plus each line's preview (task, arguments, output, feedback) and the `Task:`, `Thought:` and `Text:` preview lines, all shortened to `max_preview_characters`; the `Model:` line of every completed call; accepted outputs. |

`ModelCallStarted` never produces a line.

Tests are golden tests, one per event type and verbosity, plus:
- registry aggregation per run, per model and per agent path, from concurrent threads;
  `usage_for` invocation prefixes (two invocations of one agent path kept apart);
  retention (only finished runs dropped, least recently used first; reading a dropped
  or unknown run raises); no double counting from `AgentRunFinished`;
- `usage_by_model` keyed by neutral ids; `provider_name` in model-call trace lines and
  JSONL; the JSONL content (scope included, and the run label and tags of run starts),
  readable before `close()`; `EventDispatcher.preview` applying its own limit to text
  and mappings; a failing sink
  isolated; trace records carrying their outcome without ANSI codes; colour on console
  trace lines only, never in file or JSON records; `configure_logging` idempotent and
  closing the handlers it removes.

---

## `runtime/`: run settings and the RunnableConfig cascade

| File | Contract |
|---|---|
| `run_budget_settings.py` | `class RunBudgetSettings(HarnessSettings){max_model_calls: int \| None = None (>= 1), max_input_tokens: int \| None = None (>= 1), max_output_tokens: int \| None = None (>= 1), max_estimated_cost: float \| None = None (> 0)}`. `None` means no cap on that dimension. It is runtime configuration (`HarnessRuntimeSettings.run_budget`, agents.md), held by `models.RunBudgetLedger` and enforced per run; every model call of the run counts (subagents, gates, retries and fallbacks included). The estimated cost uses the injected provider's price table. |
| `run_settings.py` | `class AgentRuntimeOverrides(HarnessSettings)`: `model_identifier: ModelIdentifierField \| None = None` (a neutral id, checked by the allow-list, so `--model analyst=anthropic.claude-opus-5-5` fails when the CLI parses it), `effort: EffortLevel \| None = None`, `max_model_calls: int \| None = None` (`>= 1`; ignored for gate targets). `None` on each field means "no override": the agent's configured value applies. `EffortLevel` comes from `types/enumerations.py`. `OverrideTargetField = Annotated[str, AfterValidator(...)]` requires `^[a-z][a-z0-9_]{0,63}(\.gate)?$` (an agent name, or `"<agent name>.gate"` for that agent's gate verifier) and raises `ValueError`. `gate_override_target(agent_name: AgentName) -> str` returns `f"{agent_name}.gate"`. `class RunSettings(HarnessSettings)`: `agent_overrides: FrozenMapping[OverrideTargetField, AgentRuntimeOverrides] = ImmutableMapping()`, `default_overrides: AgentRuntimeOverrides = AgentRuntimeOverrides()` (applied to every target first), `run_label: str \| None = None` (`None` means unlabelled), `tags: tuple[str, ...] = ()` (both reach the observability output through `AgentRunStarted.run_label` and `run_tags`: the root agent's trace line and the JSONL run-start records). It holds no budget: the run budget is runtime configuration. `overrides_for(target: str) -> AgentRuntimeOverrides`: `default_overrides` combined with the target's entry, field by field; the target's fields win when not `None`. |
| `run_context.py` | `@dataclass(frozen=True, slots=True) class RunContext{thread_id: ThreadId, run_identifier: RunIdentifier, agent_path: tuple[AgentName, ...], invocation_path: tuple[InvocationIdentifier, ...], run_settings: RunSettings}`. `read_run_context(config: RunnableConfig) -> RunContext` raises `RunContextError` (with a hint showing how to build a config) in these cases: `configurable` is missing or not a mapping; `thread_id` or the run identifier is missing or not a non-empty string; the run settings are missing or not a `RunSettings`; either path is missing or not a tuple of strings; the two paths differ in length. `current_agent_name` (property; `RunContextError` when the path is empty). `event_scope() -> EventScope` (all four scope fields). |
| `runnable_config_keys.py` | `THREAD_IDENTIFIER_KEY = "thread_id"` (the LangGraph key), `RUN_SETTINGS_KEY = "base_harness_run_settings"`, `RUN_IDENTIFIER_KEY = "base_harness_run_identifier"` (a string, persisted to metadata; not a secret), `AGENT_PATH_KEY = "base_harness_agent_path"` and `INVOCATION_PATH_KEY = "base_harness_invocation_path"` (tuples, not persisted). |
| `runnable_config_builder.py` | `build_root_runnable_config(*, thread_id: ThreadId, run_settings: RunSettings, run_identifier: RunIdentifier \| None = None, recursion_limit: int, tags: tuple[str, ...] = (), metadata: Mapping[str, str] \| None = None) -> RunnableConfig` returns a new dict; `run_settings` is required (pass `RunSettings()` for no overrides); `run_identifier=None` means a fresh `new_run_identifier()`; the agent and invocation paths start as `()`. Its inputs are checked strictly, and the result is checked with `read_run_context`, so the root follows the same rules as every reader. It raises `RunContextError` for: a `recursion_limit` that is not an integer of at least 1 (`bool` rejected); `tags` that is not a tuple of strings (a `str` is rejected, never split into characters); `metadata` that is not a mapping of strings to strings; an empty or mistyped `thread_id` or `run_identifier`; `run_settings` that is not a `RunSettings`. `derive_child_runnable_config(parent, *, child_agent_name: AgentName, invocation_identifier: InvocationIdentifier, recursion_limit: int, thread_id: ThreadId \| None = None) -> RunnableConfig` first checks `parent` against the `read_run_context` rules (`RunContextError`). It then builds a **new** dict (with a new `configurable` and new `tags` and `metadata` containers), copies the parent's keys, appends the child name to the agent path and `invocation_identifier` to the invocation path, and sets `recursion_limit`. It is **required**, because `recursion_limit` counts one graph's supersteps: each agent's graph gets its own value (`recursion_limit_for` its own `max_model_calls`), never the parent's. A value below 1 raises `RunContextError`. A differing `thread_id` raises `ThreadIdMutationError` (the parameter exists only to assert the invariant). It never mutates `parent`. `assert_same_thread(parent, child) -> None` raises `ThreadIdMutationError`. |
| `settings_cascade.py` | `apply_agent_overrides[ModelSettingsT: BaseModel](model_settings: ModelSettingsT, overrides: AgentRuntimeOverrides) -> ModelSettingsT` passes the non-`None` `model_identifier` and `effort` to `config.updated_settings` (re-validated; never `model_copy(update=...)`) and returns the input unchanged when there are none. It needs only those two field names, so it does not import `models/`. `effective_max_model_calls(configured: int, overrides) -> int`. |
| `__init__.py` | Re-exports. |

Tests cover:
- the builder and derivation being non-mutating (deep equality of the parent before and
  after); agent and invocation paths through three levels, each with its own recursion
  limit; thread mutation raising; every invalid root argument and a child recursion
  limit below 1 raising `RunContextError`;
- every `RunContextError` case; `event_scope()`;
- override precedence; override target validation (`analyst`, `analyst.gate` accepted;
  `Analyst`, `analyst.judge` rejected); `RunSettings` surviving `model_dump_json`,
  `copy.deepcopy` and hashing;
- `apply_agent_overrides` re-running validators;
- a real LangGraph check: a parent graph node derives a child config and invokes a child
  graph, and the child node reads the same `RunContext.thread_id` and the extended path.

---

## `checkpointing/`

| File | Contract |
|---|---|
| `checkpointer_settings.py` | `CheckpointerKind(StrEnum)`: `none`, `memory`, `sqlite`. `class CheckpointerSettings(HarnessSettings)`: `kind: CheckpointerKind = CheckpointerKind.memory` and `sqlite_path: Path \| None = None` (`None` means no file: the kind is not `sqlite`). A validator (raising `ValueError`) requires `sqlite_path` when `kind == sqlite` and forbids it otherwise. |
| `checkpointer_factory.py` | `open_checkpointer(settings) -> AbstractAsyncContextManager[BaseCheckpointSaver[str] \| None]` (an `@asynccontextmanager`). `none` yields `None`. `memory` yields `langgraph.checkpoint.memory.InMemorySaver()`. `sqlite` creates the parent directory, then runs a rolled-back write probe on the file (`BEGIN; CREATE TABLE ...; ROLLBACK` with the standard `sqlite3` module, in a worker thread). Only then does it open `AsyncSqliteSaver.from_conn_string(str(path))` and await its `setup()`. So a directory, a file that is not a SQLite database, or a read-only file fails at open, never at the first checkpoint. (`setup()` alone writes nothing when the tables exist, and accepts a read-only database.) The probe comes before `aiosqlite` connects because a failed `aiosqlite` connect leaves a callback for its worker thread that can fire after the event loop has closed. It then yields the saver and closes it on exit, also when the body raises. A failure to create the directory, open or write the file, or run setup becomes `CheckpointerUnavailableError` (`sqlite_path` in `details`). Exceptions from the body propagate unchanged. Async-only. |
| `checkpoint_inspection.py` | `async read_latest_checkpoint_values(saver, thread_id, *, checkpoint_namespace: str = "") -> Mapping[str, object] \| None` uses `saver.aget_tuple(...)` (reliable for nested namespaces). For tests and resume diagnostics. |
| `__init__.py` | Re-exports. |

Tests cover:
- each kind; the validator;
- SQLite persisting across two separately opened savers on a `tmp_path` file, through a
  tiny real graph;
- the tables existing as soon as the saver is open (`setup()` at open);
- a directory in place of the file, a file that is not a SQLite database, and a
  read-only checkpoint file each raising `CheckpointerUnavailableError` at open.
