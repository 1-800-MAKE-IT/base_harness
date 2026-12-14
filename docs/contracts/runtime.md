# Contracts: `observability/`, `runtime/`, `checkpointing/` (WP6)

These packages are layer 2. They import `errors`, `types`, `config`, `langgraph` and
`langchain_core.runnables.RunnableConfig` (`runtime` and `checkpointing` only).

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
| `events.py` | Frozen `@dataclass(frozen=True, slots=True)` event types. Every event has `agent_path: tuple[AgentName, ...]`, `thread_id: ThreadId \| None` and `occurred_at: float` (wall clock, injected by the emitter). The events are: `AgentRunStarted{agent_kind: str, task_preview: str}`, `AgentRunFinished{model_call_count, tool_call_count, usage: TokenUsage, duration_seconds, outcome: Literal["succeeded","failed"], error_code: str \| None}`, `ModelCallStarted{model_identifier, message_count, prompt_version_labels: tuple[str,...]}`, `ModelCallCompleted{model_identifier, usage, latency_seconds, stop_reason, text_preview: str, thinking_preview: str, tool_call_names: tuple[ToolName,...], prompt_version_labels, request_identifier}`, `ModelCallFailed{model_identifier, error_code, latency_seconds}`, `ModelRefusalFallbackUsed{original_model_identifier, fallback_model_identifier, category}`, `ToolCallStarted{tool_name, tool_call_identifier, arguments_preview}`, `ToolCallCompleted{tool_name, tool_call_identifier, succeeded: bool, error_code, duration_seconds, output_preview}`, `StructuredOutputRejected{attempt_number, feedback_preview}`, `StructuredOutputMissing{attempt_number}` (the model ended its turn without calling `emit_output`), `StructuredOutputAccepted{output_model_name}`, `GateVerdictIssued{approved: bool, feedback_preview}`, `SubagentDelegationStarted{subagent_name, task_preview}`, `SubagentDelegationFinished{subagent_name, succeeded, error_code}` and `PromptRendered{prompt_name, version_label}`. `HarnessEvent` is the union type. `event_name(event) -> str` returns a snake_case name for JSONL. Previews are made by `preview_text(text, limit)` (in `text_preview.py`) at the emitting site. |
| `text_preview.py` | `preview_text(text: str, limit: int) -> str` collapses whitespace runs to single spaces and truncates with `"…"`. `preview_mapping(mapping, limit) -> str` uses compact JSON with sorted keys, then truncates. |
| `event_dispatcher.py` | `class EventSink(Protocol)`: `handle(event: HarnessEvent) -> None`. `class EventDispatcher`: `__init__(sinks: Sequence[EventSink], *, wall_clock: Callable[[], float] = time.time)`, `emit(event)`, and `now() -> float` for emitters. It calls each sink in order. A sink raising is logged at ERROR on `base_harness.observability` with the sink type, and then dispatch continues: one bad sink never breaks a run. `EventDispatcher.silent()` returns a dispatcher with no sinks, for tests. It is thread-safe: sinks must be too. |
| `trace_formatting.py` | Pure functions `format_trace_lines(event, *, verbosity: TraceVerbosity, max_preview_characters: int) -> tuple[str, ...]`, which produce the LangChain-style lines shown below the table. Indentation is two spaces per level of `len(agent_path) - 1`. `verbosity=summary` shows only start/finish, tool names and verdicts; `full` adds previews of thinking, text, arguments and output. |
| `trace_settings.py` | `TraceVerbosity(StrEnum)`: `off`, `summary`, `full`. `class ObservabilitySettings(HarnessSettings)`: `trace_verbosity = summary`, `max_preview_characters: int = 400`, `use_colour: bool = False`, `jsonl_event_path: Path \| None = None`, `collect_metrics: bool = True`, `model_prices: tuple[ModelPrice, ...] = ()`. `class ModelPrice(HarnessSettings)` holds the per-million-token prices: `model_identifier`, `input_per_million`, `output_per_million`, `cache_write_per_million` and `cache_read_per_million`. |
| `trace_sink.py` | `class TraceLoggingSink` is built from `(logger: logging.Logger, verbosity, max_preview_characters, use_colour)`. It logs each formatted line at INFO on the given logger (default name `base_harness.trace`). Colour uses ANSI codes (green for success, red for failure, yellow for gate rejection) only when `use_colour`. `off` logs nothing. |
| `metrics_registry.py` | `class MetricsRegistry` is thread-safe (`threading.Lock`). `record(event)` aggregates: per-model usage (`TokenUsage` sums), model call counts and failures, latency (count, total, maximum), per-tool calls, failures and duration, structured output rejections and missing calls, gate approvals and rejections, refusal fallbacks, and delegations. `snapshot() -> MetricsSnapshot`. |
| `metrics_snapshot.py` | `class MetricsSnapshot(HarnessDataModel)`, with nested frozen models `ModelMetrics`, `ToolMetrics` and `OutputMetrics`. Members: `total_usage`, `estimated_cost(prices: Sequence[ModelPrice]) -> float \| None` (`None` when any used model lacks a price), and `render_summary() -> str` (multi-line, human-readable, for the CLI). |
| `metrics_sink.py` | `class MetricsSink(EventSink)`, implemented as a Protocol implementation, not by inheritance: it forwards each event to `MetricsRegistry.record`. |
| `jsonl_event_sink.py` | `class JsonlEventSink`: `__init__(path: Path)`. It creates parent directories, appends one JSON object per event (`{"event": name, ...fields}`, with `TokenUsage` as a dict and sorted keys), holds a lock, and flushes each line. `close()` is idempotent. |
| `logging_configuration.py` | `class LoggingSettings(HarnessSettings)`: `level: Literal["DEBUG","INFO","WARNING","ERROR"] = "INFO"`, `trace_level = "INFO"`, `json_format: bool = False`, `log_file_path: Path \| None = None`, `quiet_loggers: tuple[str,...] = ("httpx", "httpx2", "httpcore", "httpcore2", "anthropic", "botocore", "urllib3")` (set to WARNING). `configure_logging(settings) -> None` is idempotent: it removes the handlers it installed previously, never others. It installs one console handler with a readable formatter (the trace logger gets a bare `%(message)s` formatter) and, optionally, a file handler. The JSON formatter emits `{timestamp, level, logger, message}` plus extras. |
| `dispatcher_factory.py` | `build_event_dispatcher(settings: ObservabilitySettings, *, metrics_registry: MetricsRegistry \| None) -> tuple[EventDispatcher, tuple[Closeable, ...]]` wires the trace sink, the metrics sink (when a registry is given) and the JSONL sink (when a path is set). The closeables must be closed by the composition root. |
| `__init__.py` | Re-exports. |

Trace format, produced by `format_trace_lines` in `trace_formatting.py`:

```
> Entering agent analyst (gated_react) [thread 3f2a…]
  Thought: <thinking summary preview>
  Invoking: `sqlite_query` with `{"query": "SELECT ..."}`
  Tool result `sqlite_query` (12 ms): {"columns": ...}
  Tool error `calculator` (1 ms): calculator failed: ZeroDivisionError ...
  Model: anthropic.claude-opus-5-5 | in 1200 (cache read 900, write 0) | out 340 | 2.31 s | stop tool_use
  Output rejected (attempt 1): field.path: ...
  Gate: REJECTED - <feedback preview>
  Delegating to fact_checker: <task preview>
< Finished agent analyst: succeeded | 4 model calls | 6 tool calls | in 5200 / out 1100 | 12.4 s
```

Tests are golden tests, one per event type and verbosity, plus tests for:
- registry aggregation, including from concurrent threads;
- cost estimation;
- the JSONL file content;
- a failing sink being isolated;
- `configure_logging` being idempotent.

---

## `runtime/`: run settings and the RunnableConfig cascade

| File | Contract |
|---|---|
| `run_settings.py` | `class AgentRuntimeOverrides(HarnessSettings)`: `model_identifier: ModelIdentifier \| None = None`, `effort: EffortLevel \| None = None`, `max_model_calls: int \| None = None` (`>= 1`) and `trace_verbosity: TraceVerbosity \| None = None`. **Import rule:** `EffortLevel` comes from `models/model_settings.py`, but `runtime` is layer 2 and `models` is layer 3, so `EffortLevel` is **defined in `types/enumerations.py`** and re-exported by both. `TraceVerbosity` is defined there too. WP3 and WP6 run in parallel, so the orchestrator creates `types/enumerations.py` before spawning them, and neither WP edits it. `class RunSettings(HarnessSettings)`: `agent_overrides: Mapping[AgentName, AgentRuntimeOverrides] = {}` (an immutable `MappingProxyType` after validation), `default_overrides: AgentRuntimeOverrides = AgentRuntimeOverrides()` (applied to every agent before the per-agent overrides), `run_label: str \| None = None` and `tags: tuple[str, ...] = ()`. Members: `overrides_for(agent_name) -> AgentRuntimeOverrides` (default merged with per-agent; per-agent fields win when not `None`). |
| `run_context.py` | `@dataclass(frozen=True, slots=True) class RunContext`: `thread_id: ThreadId`, `run_identifier: RunIdentifier`, `agent_path: tuple[AgentName, ...]` and `run_settings: RunSettings`. `read_run_context(config: RunnableConfig) -> RunContext` raises `RunContextError` with a hint showing how to build a config when `thread_id`, the run settings or the run identifier is missing or of the wrong type. `current_agent_name` is a property (the last path element, or a `RunContextError` if the path is empty). |
| `runnable_config_keys.py` | Constants: `THREAD_IDENTIFIER_KEY = "thread_id"` (the LangGraph key), `RUN_SETTINGS_KEY = "base_harness_run_settings"`, `RUN_IDENTIFIER_KEY = "base_harness_run_identifier"` (a string, so it is persisted to metadata: fine, it is not a secret) and `AGENT_PATH_KEY = "base_harness_agent_path"` (a tuple, so it is not persisted). |
| `runnable_config_builder.py` | `build_root_runnable_config(*, thread_id: ThreadId, run_settings: RunSettings \| None = None, run_identifier: RunIdentifier \| None = None, recursion_limit: int, tags: Sequence[str] = (), metadata: Mapping[str, str] \| None = None) -> RunnableConfig` returns a new dict. The agent path starts empty: `()`. `derive_child_runnable_config(parent: RunnableConfig, *, child_agent_name: AgentName, recursion_limit: int \| None = None, thread_id: ThreadId \| None = None) -> RunnableConfig` builds a **new** dict (and a new `configurable` dict), copies the parent's keys, appends the child name to the agent path, and overrides `recursion_limit` when given. If `thread_id` is passed and differs from the parent's, it raises `ThreadIdMutationError`: the parameter exists only so callers can assert the invariant. It never mutates `parent`. `assert_same_thread(parent, child) -> None` raises `ThreadIdMutationError`. |
| `settings_cascade.py` | `apply_agent_overrides(model_settings: ModelSettingsLike, overrides: AgentRuntimeOverrides) -> ModelSettingsLike` uses `model_copy(update=...)` for non-`None` model fields only, and returns a new object. `effective_max_model_calls(configured: int, overrides) -> int`. It is generic over a Protocol with `model_identifier` and `effort` fields, so it does not import `models/`. |
| `__init__.py` | Re-exports. |

Tests cover:
- the builder and derivation being non-mutating (deep equality of the parent before and
  after);
- agent paths through three levels;
- thread mutation raising;
- every `RunContextError` case;
- override precedence;
- a real LangGraph check: a parent graph node derives a child config and invokes a child
  graph, and the child node reads the same `RunContext.thread_id` and the extended path.

---

## `checkpointing/`

| File | Contract |
|---|---|
| `checkpointer_settings.py` | `CheckpointerKind(StrEnum)`: `none`, `memory`, `sqlite`. `class CheckpointerSettings(HarnessSettings)`: `kind = memory` and `sqlite_path: Path \| None = None`. A validator requires `sqlite_path` when `kind == sqlite` and forbids it otherwise. |
| `checkpointer_factory.py` | `open_checkpointer(settings) -> AbstractAsyncContextManager[BaseCheckpointSaver \| None]` (an `@asynccontextmanager`). `none` yields `None`. `memory` yields `langgraph.checkpoint.memory.InMemorySaver()`. `sqlite` creates the parent directory and yields `AsyncSqliteSaver` from `langgraph.checkpoint.sqlite.aio.AsyncSqliteSaver.from_conn_string(str(path))`, closed on exit. Failures to open become `CheckpointerUnavailableError` with the path. Async-only: never call the sync methods of `AsyncSqliteSaver`. |
| `checkpoint_inspection.py` | `async read_latest_checkpoint_values(saver, thread_id, *, checkpoint_namespace: str = "") -> Mapping[str, object] \| None` uses `saver.aget_tuple(...)`, which the research shows is reliable for nested namespaces. It exists for tests and for resume diagnostics. |
| `__init__.py` | Re-exports. |

Tests cover:
- each kind;
- the validator;
- SQLite persisting across two separately opened savers on a `tmp_path` file, through a
  tiny real graph;
- an unopenable path (a directory in place of the file) raising
  `CheckpointerUnavailableError`.
