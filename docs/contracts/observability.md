# Contract: `observability/` (WP-L4)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

This is the custom observability system the user asked to keep (L2, L8), now lean. It is
layer 2: it imports `errors`, `types`, `config` and the standard library only.

Flow: emitters build frozen events, then `EventDispatcher.emit` passes each one to every
sink: `TraceLoggingSink`, `MetricsSink` (feeding `MetricsRegistry`) and `JsonlEventSink`.

## Events

### `events.py` (~, target 110 lines)
- `EventScope` moves here from `event_scope.py`:
  `@dataclass(frozen=True, slots=True) class EventScope{thread_id: ThreadId, run_identifier: RunIdentifier, agent_path: tuple[AgentName, ...]}`.
  No field is optional. **Delete** `invocation_path`.
- `HarnessEvent` is the union of the 10 event classes below.
- `event_name(event) -> str`: the snake_case JSONL name, unchanged rule.

### `agent_events.py` (~) and `call_events.py` (~)
Frozen dataclasses. Every event's first two fields are `scope: EventScope` and
`occurred_at: float`. The other fields, exactly:

| Event | Fields after `scope, occurred_at` |
|---|---|
| `AgentRunStarted` | `agent_kind: Literal["react", "gated_react", "supervisor"]`, `task_preview: str`, `prompt_version_labels: tuple[str, ...]`, `run_label: str \| None`, `run_tags: tuple[str, ...]` |
| `AgentRunFinished` | `outcome: Literal["succeeded", "failed"]`, `model_call_count: int`, `usage: TokenUsage`, `duration_seconds: float`, `error_code: str \| None` |
| `StructuredOutputRejected` | `feedback_preview: str` |
| `StructuredOutputAccepted` | `output_model_name: str` |
| `GateVerdictIssued` | `approved: bool`, `feedback_preview: str`, `prompt_version_labels: tuple[str, ...]` (the verifier's system and review prompts) |
| `ModelCallStarted` | `model_identifier: ModelIdentifier`, `provider_name: str`, `message_count: int` |
| `ModelCallCompleted` | `model_identifier`, `provider_name`, `usage: TokenUsage`, `estimated_cost: float \| None`, `latency_seconds: float`, `stop_reason: str`, `text_preview: str`, `tool_call_names: tuple[ToolName, ...]`, `request_identifier: str \| None` |
| `ModelCallFailed` | `model_identifier`, `provider_name`, `error_code: str`, `latency_seconds: float` |
| `ToolCallStarted` | `tool_name: ToolName`, `tool_call_identifier: ToolCallIdentifier`, `arguments_preview: str` |
| `ToolCallCompleted` | `tool_name`, `tool_call_identifier`, `succeeded: bool`, `error_code: str \| None`, `duration_seconds: float`, `output_preview: str` |

**Delete** these events: `StructuredOutputMissing`, `SubagentDelegationStarted`,
`SubagentDelegationFinished`, `ModelCallRetried` and `ModelRefusalFallbackUsed`. Also
delete the fields `attempt_number`, `tool_call_count`, `thinking_preview` and
`prompt_version_labels` on the model-call events.

## Dispatch

### `event_dispatcher.py` (~, target 120 lines)
- `class EventSink(Protocol): def handle(self, event: HarnessEvent) -> None`.
- `class EventDispatcher(sinks: Sequence[EventSink], *, max_preview_characters: int)`:
  - `emit(event)` calls each sink in order. A sink that raises is logged with
    `logger.exception` and the next sink still runs. `emit` never raises.
  - `preview(value: str | Mapping[str, object]) -> str` returns a single-line preview,
    truncated to `max_preview_characters`. A mapping is serialised with
    `json.dumps(sort_keys=True, default=str)`.
- The current `preview_text` and `preview_mapping` logic moves in as private helpers;
  `text_preview.py` is deleted.

## Trace logs (LangChain-style)

### `trace_wording.py` (+, target 180 lines)
- `@dataclass(frozen=True, slots=True) class TraceLine{text: str, outcome: TraceOutcome | None, minimum_verbosity: TraceVerbosity}`.
- `TraceOutcome = Literal["success", "failure", "warning"]`.
- `describe_event(event: HarnessEvent) -> tuple[TraceLine, ...]`.
- The wording is **moved unchanged** from `trace_line.py`, `trace_line_descriptions.py`
  and `trace_call_lines.py`, for the 10 kept events only. Remove every mention of
  invocations, retries, fallbacks and delegation events.

### `trace_formatting.py` (R, target 80 lines)
`format_trace_lines(event, verbosity: TraceVerbosity) -> tuple[tuple[str, TraceOutcome | None], ...]`
keeps the lines whose `minimum_verbosity` is within `verbosity`. It indents each line by
two spaces per entry in `event.scope.agent_path` beyond the first, which is the landed
layout rule.

### `trace_sink.py` (~)
`TRACE_LOGGER_NAME = "base_harness.trace"`, `TRACE_OUTCOME_ATTRIBUTE = "trace_outcome"`.
`TraceLoggingSink(verbosity: TraceVerbosity)`: `handle(event)` logs each formatted line
at INFO on the trace logger, with `extra={TRACE_OUTCOME_ATTRIBUTE: outcome}`.

## Metrics (process level plus per run; L2)

### `metrics_snapshot.py` (~)
Keep `ModelMetrics`, `AgentMetrics`, `ToolMetrics`, `OutputMetrics` and `MetricsSnapshot`
as landed, with these changes:
- delete every retry and fallback field and every invocation field;
- add `estimated_cost: float` to `ModelMetrics`, and `total_estimated_cost: float` to
  `MetricsSnapshot` (the sum of the known costs);
- add `MetricsSnapshot.summary_lines() -> tuple[str, ...]`, the CLI summary: one line
  per model (calls, tokens, cost), then one total line. This is the only formatter;
  graphs and evals use it.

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
| `__init__.py` (~) | Re-export exactly the public names in this contract. |

**Delete:** `event_scope.py`, `text_preview.py`, `trace_line.py`,
`trace_line_descriptions.py`, `trace_call_lines.py`, `dispatcher_factory.py`,
`log_formatters.py` and `trace_settings.py` (renamed). The composition root builds the
dispatcher and its sinks itself (agents.md, composition).

## Tests (`tests/unit/observability/`; delete every other file there)

| File | Tests |
|---|---|
| `test_observability_event_dispatcher.py` | 3: every sink gets each event; a failing sink is logged and the others still run; `preview` truncates text and serialises a mapping. |
| `test_observability_trace_golden_lines.py` | 1 parametrised test, one golden line per kept event at `full` verbosity, plus 1 test showing `summary` hides the full-only lines and that indentation follows the agent depth. |
| `test_observability_trace_sink.py` | 1: lines are logged at INFO with their outcome attribute. |
| `test_observability_metrics.py` | 3: model usage and cost are aggregated; the process totals span two runs; `finish_run` returns and removes the run. |
| `test_observability_jsonl_event_sink.py` | 1: two events give two JSON lines with their `event_name`. |
| `test_observability_logging_configuration.py` | 2: it is idempotent; colour applies only when `use_colour` is set. |
