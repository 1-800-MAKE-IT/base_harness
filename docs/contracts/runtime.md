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
| `events.py` | Frozen `@dataclass(frozen=True, slots=True)` event types. **Every event has `scope: EventScope` and `occurred_at: float`** (wall clock, injected by the emitter); no event has separate `agent_path` or `thread_id` fields. Events: `AgentRunStarted{agent_kind: str, task_preview: str, prompt_version_labels: tuple[str, ...]}`, `AgentRunFinished{model_call_count, tool_call_count, usage: TokenUsage (this invocation and everything beneath it, as AgentResult.usage), duration_seconds, outcome: Literal["succeeded","failed"], error_code: str \| None}`, `ModelCallStarted{model_identifier, provider_name: str, message_count, prompt_version_labels: tuple[str, ...]}`, `ModelCallCompleted{model_identifier, provider_name, usage, latency_seconds, stop_reason, text_preview: str, thinking_preview: str, tool_call_names: tuple[ToolName, ...], prompt_version_labels, request_identifier}`, `ModelCallFailed{model_identifier, provider_name, error_code, latency_seconds}`, `ModelCallRetried{model_identifier, provider_name, attempt: int, error_code: str, delay_seconds: float}`, `ModelRefusalFallbackUsed{original_model_identifier, fallback_model_identifier, provider_name, category}`, `ToolCallStarted{tool_name, tool_call_identifier, arguments_preview}`, `ToolCallCompleted{tool_name, tool_call_identifier, succeeded: bool, error_code, duration_seconds, output_preview}`, `StructuredOutputRejected{attempt_number, feedback_preview}`, `StructuredOutputMissing{attempt_number}`, `StructuredOutputAccepted{output_model_name}`, `GateVerdictIssued{approved: bool, feedback_preview}`, `SubagentDelegationStarted{subagent_name, task_preview}` and `SubagentDelegationFinished{subagent_name, succeeded, error_code}`. `HarnessEvent` is the union. Model identifiers in events are always the neutral ids that were requested, and every model-call event names the `provider_name` that served it. `event_name(event) -> str` gives the snake_case name for JSONL. Previews come from `preview_text(text, limit)` at the emitting site. Prompt versions reach the logs through `AgentRunStarted`, `ModelCallStarted` and `ModelCallCompleted` (there is no prompt-rendering event: prompts are rendered at assembly time, outside any run). |
| `text_preview.py` | `preview_text(text: str, limit: int) -> str` collapses whitespace runs and truncates with `"…"`. `preview_mapping(mapping, limit) -> str` uses compact JSON with sorted keys, then truncates. |
| `event_dispatcher.py` | `class EventSink(Protocol)`: `handle(event: HarnessEvent) -> None`. `class EventDispatcher`: `__init__(sinks: Sequence[EventSink], *, wall_clock: Callable[[], float] = time.time)`, `emit(event)`, `now() -> float`. It calls each sink in order; a raising sink is logged at ERROR on `base_harness.observability` and dispatch continues. `EventDispatcher.silent()` has no sinks, for tests. Thread-safe; sinks must be too. |
| `trace_formatting.py` | Pure `format_trace_lines(event, *, verbosity: TraceVerbosity, max_preview_characters: int) -> tuple[str, ...]`, producing the lines below. Indentation is two spaces per level of `max(len(scope.agent_path) - 1, 0)`. `summary` shows run start (with prompt version labels) and finish, tool names, retries, fallbacks and verdicts; `full` adds previews of thinking, text, arguments and output; `silent` gives nothing. |
| `trace_settings.py` | Re-exports `TraceVerbosity` (defined only in `types/enumerations.py`). `class ObservabilitySettings(HarnessSettings)`: `trace_verbosity: TraceVerbosity = TraceVerbosity.SUMMARY`, `max_preview_characters: int = 400`, `use_colour: bool = False`, `jsonl_event_path: Path \| None = None` (`None` means no JSONL export). These fields are the only definition of the observability defaults. There is no switch to turn metrics off. Observability never knows prices: they belong to the provider (`providers.PriceTable`). |
| `trace_sink.py` | `class TraceLoggingSink(logger: logging.Logger, verbosity, max_preview_characters, use_colour)` logs each formatted line at INFO (default logger `base_harness.trace`). ANSI colour (green success, red failure, yellow gate rejection) only when `use_colour`. Its verbosity is fixed at construction. |
| `metrics_registry.py` | `class MetricsRegistry(*, maximum_tracked_runs: int = 1024)`, thread-safe (`threading.Lock`). `record(event)` aggregates, per `scope.run_identifier` (least recently used run dropped past the limit), by model, by agent path (for snapshots and observability) and by invocation path (for `usage_for`), plus a global total; events without a run identifier count only in the global total. Token usage comes **only** from `ModelCallCompleted` (never from `AgentRunFinished`, which would double count). It also counts calls, failures, retries, latency (count, total, maximum), per-tool calls, failures and duration, output rejections and missing calls, accepted outputs, gate verdicts, refusal fallbacks and delegations. `snapshot(run_identifier: RunIdentifier \| None = None) -> MetricsSnapshot` (`None` = global; an unknown run gives an empty snapshot). `usage_for(run_identifier: RunIdentifier, invocation_path_prefix: tuple[InvocationIdentifier, ...]) -> TokenUsage` sums every `ModelCallCompleted` in that run whose `invocation_path` starts with the prefix (`()` = the whole run): the invocation and everything beneath it, including its gate, structured-output retries, refused calls, fallbacks and subagent invocations, failed ones included. Metrics are in-process only. |
| `metrics_snapshot.py` | `class MetricsSnapshot(HarnessDataModel)` with nested frozen models `ModelMetrics`, `AgentMetrics`, `ToolMetrics` and `OutputMetrics`, held in `FrozenMapping`s keyed by model id, agent path joined with `/`, and tool name. Members: `total_usage`, `usage_by_model() -> Mapping[ModelIdentifier, TokenUsage]` (neutral ids), `render_summary() -> str` (multi-line, for the CLI; tokens, calls and counts, no cost). A caller that wants a cost prices the usage with its provider: `provider.price_table.cost_of_usage_by_model(snapshot.usage_by_model())`. |
| `metrics_sink.py` | `class MetricsSink` satisfies `EventSink` structurally (no inheritance) and forwards each event to `MetricsRegistry.record`. |
| `jsonl_event_sink.py` | `class JsonlEventSink(path: Path)` creates parent directories and appends one JSON object per event (`{"event": name, "scope": {"thread_id", "run_identifier", "agent_path": [...]}, ...fields}`, `TokenUsage` as a dict, sorted keys), under a lock, flushing each line. `close()` is idempotent. |
| `logging_configuration.py` | `class LoggingSettings(HarnessSettings)`: `level: Literal["DEBUG","INFO","WARNING","ERROR"] = "INFO"`, `trace_level: Literal["DEBUG","INFO","WARNING","ERROR"] = "INFO"`, `json_format: bool = False`, `log_file_path: Path \| None = None` (`None` means no file handler), `quiet_loggers: tuple[str, ...] = ("httpx", "httpx2", "httpcore", "httpcore2", "anthropic", "botocore", "urllib3")` (set to WARNING). `configure_logging(settings) -> None` is idempotent: it removes only the handlers it installed. One console handler (the trace logger gets a bare `%(message)s` formatter) and an optional file handler. The JSON formatter emits `{timestamp, level, logger, message}` plus extras. |
| `dispatcher_factory.py` | `build_event_dispatcher(settings: ObservabilitySettings, *, metrics_registry: MetricsRegistry) -> tuple[EventDispatcher, tuple[Closeable, ...]]` always wires the metrics sink (metrics are always collected because `AgentResult.usage` reads them), plus the trace sink and the JSONL sink when a path is set. The composition root closes the closeables. |
| `__init__.py` | Re-exports. |

Trace format, produced by `format_trace_lines`:

```
> Entering agent analyst (gated_react) [thread 3f2a…] prompts: analyst_system@v3#abcdef123456
  Thought: <thinking summary preview>
  Invoking: `sqlite_query` with `{"query": "SELECT ..."}`
  Tool result `sqlite_query` (12 ms): {"columns": ...}
  Tool error `calculator` (1 ms): calculator failed: ZeroDivisionError ...
  Model: claude-opus-5-5 via anthropic | in 1200 (cache read 900, write 0) | out 340 | 2.31 s | stop tool_use
  Retrying model call via bedrock (attempt 1, model.rate_limited) in 1.2 s
  Output rejected (attempt 1): field.path: ...
  Gate: REJECTED - <feedback preview>
  Delegating to fact_checker: <task preview>
< Finished agent analyst: succeeded | 4 model calls | 6 tool calls | in 5200 / out 1100 | 12.4 s
```

Tests are golden tests, one per event type and verbosity, plus:
- registry aggregation per run, per model and per agent path, from concurrent threads;
  `usage_for` invocation prefixes (two invocations of one agent path kept apart); LRU
  eviction; no double counting from `AgentRunFinished`;
- `usage_by_model` keyed by neutral ids; `provider_name` in model-call trace lines and
  JSONL; the JSONL content (scope included); a failing sink isolated;
  `configure_logging` idempotent.

---

## `runtime/`: run settings and the RunnableConfig cascade

| File | Contract |
|---|---|
| `run_budget_settings.py` | `class RunBudgetSettings(HarnessSettings){max_model_calls: int \| None = None (>= 1), max_input_tokens: int \| None = None (>= 1), max_output_tokens: int \| None = None (>= 1), max_estimated_cost: float \| None = None (> 0)}`. `None` means no cap on that dimension. It is runtime configuration (`HarnessRuntimeSettings.run_budget`, agents.md), held by `models.RunBudgetLedger` and enforced per run; every model call of the run counts (subagents, gates, retries and fallbacks included). The estimated cost uses the injected provider's price table. |
| `run_settings.py` | `class AgentRuntimeOverrides(HarnessSettings)`: `model_identifier: ModelIdentifierField \| None = None` (a neutral id, checked by the allow-list, so `--model analyst=anthropic.claude-opus-5-5` fails when the CLI parses it), `effort: EffortLevel \| None = None`, `max_model_calls: int \| None = None` (`>= 1`; ignored for gate targets). `None` on each field means "no override": the agent's configured value applies. `EffortLevel` comes from `types/enumerations.py`. `OverrideTargetField = Annotated[str, AfterValidator(...)]` requires `^[a-z][a-z0-9_]{0,63}(\.gate)?$` (an agent name, or `"<agent name>.gate"` for that agent's gate verifier) and raises `ValueError`. `gate_override_target(agent_name: AgentName) -> str` returns `f"{agent_name}.gate"`. `class RunSettings(HarnessSettings)`: `agent_overrides: FrozenMapping[OverrideTargetField, AgentRuntimeOverrides] = ImmutableMapping()`, `default_overrides: AgentRuntimeOverrides = AgentRuntimeOverrides()` (applied to every target first), `run_label: str \| None = None` (`None` means unlabelled), `tags: tuple[str, ...] = ()`. It holds no budget: the run budget is runtime configuration. `overrides_for(target: str) -> AgentRuntimeOverrides`: `default_overrides` combined with the target's entry, field by field; the target's fields win when not `None`. |
| `run_context.py` | `@dataclass(frozen=True, slots=True) class RunContext{thread_id: ThreadId, run_identifier: RunIdentifier, agent_path: tuple[AgentName, ...], invocation_path: tuple[InvocationIdentifier, ...], run_settings: RunSettings}`. `read_run_context(config: RunnableConfig) -> RunContext` raises `RunContextError` (with a hint showing how to build a config) when `thread_id`, the run settings or the run identifier is missing or mistyped, or when the two paths differ in length. `current_agent_name` (property; `RunContextError` when the path is empty). `event_scope() -> EventScope` (all four scope fields). |
| `runnable_config_keys.py` | `THREAD_IDENTIFIER_KEY = "thread_id"` (the LangGraph key), `RUN_SETTINGS_KEY = "base_harness_run_settings"`, `RUN_IDENTIFIER_KEY = "base_harness_run_identifier"` (a string, persisted to metadata; not a secret), `AGENT_PATH_KEY = "base_harness_agent_path"` and `INVOCATION_PATH_KEY = "base_harness_invocation_path"` (tuples, not persisted). |
| `runnable_config_builder.py` | `build_root_runnable_config(*, thread_id: ThreadId, run_settings: RunSettings, run_identifier: RunIdentifier \| None = None, recursion_limit: int, tags: Sequence[str] = (), metadata: Mapping[str, str] \| None = None) -> RunnableConfig` returns a new dict; `run_settings` is required (pass `RunSettings()` for no overrides); `run_identifier=None` means a fresh `new_run_identifier()`; the agent and invocation paths start as `()`. `derive_child_runnable_config(parent, *, child_agent_name: AgentName, invocation_identifier: InvocationIdentifier, recursion_limit: int \| None = None, thread_id: ThreadId \| None = None) -> RunnableConfig` builds a **new** dict (and `configurable`), copies the parent's keys, appends the child name to the agent path and `invocation_identifier` to the invocation path, and overrides `recursion_limit` when given. A differing `thread_id` raises `ThreadIdMutationError` (the parameter exists only to assert the invariant). It never mutates `parent`. `assert_same_thread(parent, child) -> None` raises `ThreadIdMutationError`. |
| `settings_cascade.py` | `apply_agent_overrides[ModelSettingsT: BaseModel](model_settings: ModelSettingsT, overrides: AgentRuntimeOverrides) -> ModelSettingsT` passes the non-`None` `model_identifier` and `effort` to `config.updated_settings` (re-validated; never `model_copy(update=...)`) and returns the input unchanged when there are none. It needs only those two field names, so it does not import `models/`. `effective_max_model_calls(configured: int, overrides) -> int`. |
| `__init__.py` | Re-exports. |

Tests cover:
- the builder and derivation being non-mutating (deep equality of the parent before and
  after); agent and invocation paths through three levels; thread mutation raising;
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
| `checkpointer_factory.py` | `open_checkpointer(settings) -> AbstractAsyncContextManager[BaseCheckpointSaver \| None]` (an `@asynccontextmanager`). `none` yields `None`. `memory` yields `langgraph.checkpoint.memory.InMemorySaver()`. `sqlite` creates the parent directory and yields `AsyncSqliteSaver.from_conn_string(str(path))`, closed on exit. Failures to open become `CheckpointerUnavailableError` with the path. Async-only. |
| `checkpoint_inspection.py` | `async read_latest_checkpoint_values(saver, thread_id, *, checkpoint_namespace: str = "") -> Mapping[str, object] \| None` uses `saver.aget_tuple(...)` (reliable for nested namespaces). For tests and resume diagnostics. |
| `__init__.py` | Re-exports. |

Tests cover:
- each kind; the validator;
- SQLite persisting across two separately opened savers on a `tmp_path` file, through a
  tiny real graph;
- an unopenable path (a directory in place of the file) raising
  `CheckpointerUnavailableError`.
