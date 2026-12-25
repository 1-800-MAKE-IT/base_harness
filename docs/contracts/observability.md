# Contract: `observability/` (WP-L4)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

This is the custom observability system the user asked to keep (L2, L8), now lean. It is
layer 2: it imports `errors`, `types`, `config`, `pydantic.Field` and the standard library
only.

Flow: emitters build frozen events, then `EventDispatcher.emit` passes each one to every
sink: `TraceLoggingSink`, `MetricsSink` (feeding `MetricsRegistry`) and `JsonlEventSink`.

## Events

### `event_scope.py` (~)
`@dataclass(frozen=True, slots=True) class EventScope{thread_id: ThreadId, run_identifier: RunIdentifier, agent_path: tuple[AgentName, ...]}`.
No field is optional. **Delete** `invocation_path`. It stays in its own module because
the event modules import it, and `events.py` imports the event modules: moving it into
`events.py` would create an import cycle.

### `events.py` (~, target 110 lines)
- `HarnessEvent` is the union of the 10 event classes below.
- `event_name(event) -> str`: the snake_case JSONL name, unchanged rule.

### `agent_events.py` (~) and `call_events.py` (~)
Frozen dataclasses. Every event's first two fields are `scope: EventScope` and
`occurred_at: float`. The other fields, exactly:

| Event | Fields after `scope, occurred_at` |
|---|---|
| `AgentRunStarted` | `agent_kind: Literal["react", "gated_react", "supervisor"]`, `task_preview: str`, `prompt_version_labels: tuple[str, ...]` (every prompt the agent uses, its gate's included), `git_commit: str \| None`, `run_label: str \| None`, `run_tags: tuple[str, ...]` |
| `AgentRunFinished` | `outcome: Literal["succeeded", "failed"]`, `model_call_count: int`, `usage: TokenUsage`, `duration_seconds: float`, `error_code: str \| None` |
| `StructuredOutputRejected` | `feedback_preview: str` |
| `StructuredOutputAccepted` | `output_model_name: str` |
| `GateVerdictIssued` | `approved: bool`, `feedback_preview: str` |
| `ModelCallStarted` | `model_identifier: ModelIdentifier`, `provider_name: str`, `message_count: int` |
| `ModelCallCompleted` | `model_identifier`, `provider_name`, `usage: TokenUsage`, `estimated_cost: float \| None`, `latency_seconds: float`, `stop_reason: str`, `text_preview: str`, `tool_call_names: tuple[ToolName, ...]`, `request_identifier: str \| None` |
| `ModelCallFailed` | `model_identifier`, `provider_name`, `error_code: str`, `latency_seconds: float` |
| `ToolCallStarted` | `tool_name: ToolName`, `tool_call_identifier: ToolCallIdentifier`, `arguments_preview: str` |
| `ToolCallCompleted` | `tool_name`, `tool_call_identifier`, `succeeded: bool`, `duration_seconds: float`, `output_preview: str` |

**Delete** these events: `StructuredOutputMissing`, `SubagentDelegationStarted`,
`SubagentDelegationFinished`, `ModelCallRetried` and `ModelRefusalFallbackUsed`. Also
delete every landed field that the table above does not list (for example
`thinking_preview` and `prompt_version_labels` on the model-call events).

## Dispatch

### `event_dispatcher.py` (~, target 120 lines)
- `class EventSink(Protocol): def handle(self, event: HarnessEvent) -> None`.
- `class EventDispatcher(sinks: Sequence[EventSink], *, max_preview_characters: int)`:
  - `emit(event)` calls each sink in order. A sink that raises is logged with
    `logger.exception` and the next sink still runs. `emit` never raises.
  - `preview(value: str | Mapping[str, object]) -> str` returns a single-line preview,
    truncated to `max_preview_characters`. A mapping is serialised with
    `json.dumps(dict(value), sort_keys=True, default=str, ensure_ascii=False)`, so non-ASCII
    text stays readable (`ensure_ascii=False` is the landed choice).
- The current `preview_text` and `preview_mapping` logic moves in as private helpers,
  and `text_preview.py` is deleted. This is the only place previews are truncated.

## Trace logs (LangChain-style)

**Previews are truncated once, at emission.** Emitters build every preview field with
`EventDispatcher.preview`, so the trace never shortens a preview again.

### `trace_wording.py` (+, target 180 lines)
It merges `trace_line.py`, `trace_line_descriptions.py` and `trace_call_lines.py`,
**moved unchanged**:
- the landed `TraceLine` dataclass (`text`, `preview`, `separator`, `closing`,
  `full_only`, `boundary`);
- `preview_line`, `outcome_text` and `describe_event(event) -> tuple[TraceLine, ...]`.

Exactly these changes:
- it words the 10 kept events only, and removes every mention of invocations, retries,
  fallbacks, delegation events, thinking previews and attempt numbers;
- the `GateVerdictIssued` line text becomes
  `f"Gate: {verdict}"`, with the
  feedback preview attached as before.

### `trace_formatting.py` (~, target 60 lines)
`format_trace_lines(event, *, verbosity: TraceVerbosity) -> tuple[str, ...]`. It is the
landed function minus `max_preview_characters`: at `full` verbosity a line's preview is
appended as is (`text + separator + preview + closing`). The landed rules for
`silent`, `full_only`, `boundary` and indentation stay unchanged.

### `trace_sink.py` (~)
- `TRACE_LOGGER_NAME`, `TRACE_OUTCOME_ATTRIBUTE`, `TraceOutcome` and the per-event
  outcome rule stay as landed, minus the deleted events.
- `TraceLoggingSink(verbosity: TraceVerbosity)` takes no preview length.
  `handle(event)` logs each line of `format_trace_lines(event, verbosity=...)` at INFO on
  the trace logger, with `extra={TRACE_OUTCOME_ATTRIBUTE: outcome}` when the event has
  an outcome.

## Metrics (process level plus per run; L2)

### `metrics_snapshot.py` (~)
Keep `ModelMetrics`, `AgentMetrics`, `ToolMetrics`, `OutputMetrics` and `MetricsSnapshot`
as landed, with exactly these changes:
- **Delete** `MetricsSnapshot.usage_by_model()`. Its only user was the deleted
  `PriceTable.cost_of_usage_by_model`.
- **Delete** these fields, which belonged to deleted events:
  - `ModelMetrics.retry_count`;
  - `OutputMetrics.missing_count`;
  - `MetricsSnapshot.refusal_fallback_count`, `delegation_count` and
    `delegation_failure_count`.
- **Delete** `ModelMetrics.latency_count`: it always equalled `call_count`.
- **Add** `ModelMetrics.estimated_cost: float | None`: the sum of that model's call
  costs. It is `None` once any call of the model had no price (`estimated_cost is None`
  on its `ModelCallCompleted`). It starts at `0.0`. The rule is
  `None if either is None else total + cost`.
- **Add** `MetricsSnapshot.total_estimated_cost: float | None`: the sum over the models,
  `None` if any model's cost is `None`, and `0.0` with no models.
- **Add** `MetricsSnapshot.prompt_version_labels: tuple[str, ...]`: the labels of every
  `AgentRunStarted`, sorted, once each.
- **Add** `MetricsSnapshot.summary_lines() -> tuple[str, ...]`, the CLI summary and the
  only formatter (graphs and evals use it). It returns one line per model, sorted by
  model id, then one total line:
  - `f"{model}: {m.call_count} calls, {m.usage.total_input_tokens} input tokens ({m.usage.cache_read_input_tokens} cache reads), {m.usage.output_tokens} output tokens, {cost_text(m.estimated_cost)}"`;
  - `f"total: {sum of call_count} calls, {total_usage.total_input_tokens} input tokens ({total_usage.cache_read_input_tokens} cache reads), {total_usage.output_tokens} output tokens, {cost_text(total_estimated_cost)}"`.
  The private `cost_text(cost)` gives `"cost unknown"` for `None`, otherwise
  `f"cost ${cost:.4f}"`.

### `metrics_accumulator.py` (~)
`MetricsAccumulator.record(event)` and `snapshot() -> MetricsSnapshot`, as landed, without
the invocation, retry and fallback counters. Usage and cost come only from
`ModelCallCompleted`.

### `metrics_registry.py` (~, target 90 lines)
```python
class MetricsRegistry:
    def __init__(self) -> None
    def record(self, event: HarnessEvent) -> None   # the process accumulator, and the run accumulator for event.scope.run_identifier (created on first use)
    def snapshot(self, run_identifier: RunIdentifier | None = None) -> MetricsSnapshot   # None: process totals; an unknown run: an empty snapshot
    def finish_run(self, run_identifier: RunIdentifier) -> MetricsSnapshot   # removes the run's accumulator and returns its snapshot (empty if unknown)
```
One `threading.Lock` guards every method. **Delete** `usage_for`, `is_running`, the
tracked-run limit and eviction.

### `metrics_sink.py` (=)
`MetricsSink(registry)` forwards every event to the registry.

## JSONL, logging, settings

| File | Contract |
|---|---|
| `jsonl_event_sink.py` (=) | Unchanged: one JSON object per event per line, with `event_name`. |
| `logging_configuration.py` (~, target 150) | `LoggingSettings(HarnessSettings){level: LogLevelName = "INFO", use_colour: bool = True, log_file_path: Path \| None = None, quiet_loggers: tuple[str, ...] = (<landed default>)}`. **Delete** `trace_level` and `json_format`. `configure_logging(settings)` keeps its landed behaviour, minus JSON. `ConsoleFormatter` moves in from `log_formatters.py` (colour by `TRACE_OUTCOME_ATTRIBUTE` when `use_colour`). |
| `observability_settings.py` (~, renamed from `trace_settings.py`) | `ObservabilitySettings(HarnessSettings){trace_verbosity: TraceVerbosity = TraceVerbosity.SUMMARY, max_preview_characters: int = Field(default=400, ge=1), jsonl_event_path: Path \| None = None}`. **Delete** `maximum_tracked_runs`. |
| `__init__.py` (~) | Re-export exactly: `EventScope`, `HarnessEvent`, `event_name`, the 10 event classes, `EventSink`, `EventDispatcher`, `TraceLoggingSink`, `TRACE_LOGGER_NAME`, `TRACE_OUTCOME_ATTRIBUTE`, `TraceOutcome`, `MetricsRegistry`, `MetricsSink`, `MetricsSnapshot`, `ModelMetrics`, `AgentMetrics`, `ToolMetrics`, `OutputMetrics`, `JsonlEventSink`, `LoggingSettings`, `configure_logging` and `ObservabilitySettings`. The trace wording, the formatting and `MetricsAccumulator` stay internal; tests import them from their modules. |

**Delete:** `text_preview.py`, `trace_line.py`,
`trace_line_descriptions.py`, `trace_call_lines.py`, `dispatcher_factory.py`,
`log_formatters.py` and `trace_settings.py` (renamed). The composition root builds the
dispatcher and its sinks itself (agents.md, composition).

## Tests (`tests/unit/observability/`; delete every other file there)

| File | Tests |
|---|---|
| `test_observability_event_dispatcher.py` | 3: every sink gets each event; a failing sink is logged and the others still run; `preview` truncates text and serialises a mapping, keeping non-ASCII text unescaped. |
| `test_observability_trace_golden_lines.py` | 1 parametrised test, one golden line per kept event at `full` verbosity, plus 1 test showing `summary` hides the full-only lines, `silent` gives no lines, and indentation follows the agent depth. |
| `test_observability_trace_sink.py` | 1: lines are logged at INFO with their outcome attribute. |
| `test_observability_metrics.py` | 5: one of each event compared with the whole snapshot; model usage and cost are aggregated, and an unpriced call makes the model's cost and the total `None`; the process totals span two runs; `finish_run` returns and removes the run; `summary_lines` gives the exact lines for one priced and one unpriced model. |
| `test_observability_jsonl_event_sink.py` | 1: two events give two JSON lines with their `event_name`. |
| `test_observability_logging_configuration.py` | 2: it is idempotent; colour applies only when `use_colour` is set. |
