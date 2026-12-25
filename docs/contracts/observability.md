# Contract: `observability/`

Each module's docstring states its rules in full; this page is the public API and the behaviour
other packages rely on.

- Layer 2. It imports `errors`, `types`, `config`, `pydantic` and the standard library.
- Flow: an emitter builds a frozen event, and `EventDispatcher.emit` passes it to every sink:
  `TraceLoggingSink`, `MetricsSink` (feeding `MetricsRegistry`) and `JsonlEventSink`.

## Events
`EventScope(thread_id, run_identifier, agent_path)` (`event_scope.py`) says who emitted an event.
`HarnessEvent` (`events.py`) is the union of the ten frozen dataclasses below, defined in
`agent_events.py` and `call_events.py`; `event_name(event)` is its snake_case name. Every event
starts with `scope: EventScope` and `occurred_at: float`, then has exactly:

| Event | Fields |
|---|---|
| `AgentRunStarted` | `agent_kind: "react" \| "gated_react" \| "supervisor"`, `task_preview: str`, `prompt_version_labels: tuple[str, ...]` (every prompt the agent uses, its gate's included), `git_commit: str \| None`, `run_label: str \| None`, `run_tags: tuple[str, ...]` |
| `AgentRunFinished` | `outcome: "succeeded" \| "failed"`, `model_call_count: int`, `usage: TokenUsage`, `duration_seconds: float`, `error_code: str \| None` |
| `StructuredOutputRejected` | `feedback_preview: str` |
| `StructuredOutputAccepted` | `output_model_name: str` |
| `GateVerdictIssued` | `approved: bool`, `feedback_preview: str` |
| `ModelCallStarted` | `model_identifier: ModelIdentifier`, `provider_name: str` |
| `ModelCallCompleted` | `model_identifier`, `provider_name`, `usage: TokenUsage`, `estimated_cost: float \| None`, `latency_seconds: float`, `stop_reason: str \| None`, `text_preview: str`, `request_identifier: str \| None` |
| `ModelCallFailed` | `model_identifier`, `provider_name`, `error_code: str`, `latency_seconds: float` |
| `ToolCallStarted` | `tool_name: ToolName`, `tool_call_identifier: ToolCallIdentifier`, `arguments_preview: str` |
| `ToolCallCompleted` | `tool_name`, `tool_call_identifier`, `succeeded: bool`, `duration_seconds: float`, `output_preview: str` |

## Dispatch (`event_dispatcher.py`)
- `EventSink` (Protocol): `handle(event) -> None`.
- `EventDispatcher(sinks, *, max_preview_characters)`:
  - `emit(event)` calls each sink in order. A sink that raises is logged, and the next one still
    runs: observability never breaks a run.
  - `preview(value: str | Mapping) -> str` makes every `*_preview` field: one line, no
    unprintable characters (so no terminal escape codes), at most `max_preview_characters`. A
    mapping becomes sorted JSON first.

## Trace lines
- `TraceLoggingSink(verbosity)` (`trace_sink.py`) logs each line at INFO on
  `TRACE_LOGGER_NAME`, with the outcome of its event (`TraceOutcome`: `success`, `failure` or
  `warning`) as the record attribute `TRACE_OUTCOME_ATTRIBUTE`.
- `trace_wording.py` (internal) words each event; `trace_formatting.py` (internal) applies the
  verbosity (`silent`, `summary`, `full`) and indents by agent depth.

## Metrics
- `MetricsRegistry` (`metrics_registry.py`), thread-safe: `record(event)`;
  `snapshot(run_identifier=None)` gives the process totals or one run's (empty when unknown);
  `finish_run(run_identifier)` returns the run's snapshot and forgets the run. A long-lived
  application calls it for failed runs too, or their entries stay in memory.
- `MetricsSink(registry)` (`metrics_sink.py`) forwards every event.
- `MetricsSnapshot` (`metrics_snapshot.py`): `total_usage`, `models: ModelMetrics` by model id,
  `agents: AgentMetrics` by agent path (`lead/analyst`), `tools: ToolMetrics` by tool name,
  `outputs: OutputMetrics`, `total_estimated_cost` and `prompt_version_labels`.
  `summary_lines()` is the one text summary, used by both CLIs.
- Usage and cost come only from `ModelCallCompleted`. One call without a price makes the cost of
  its model, and the total, `None`.
- `MetricsAccumulator` (`metrics_accumulator.py`, internal) holds the counters.

## JSONL (`jsonl_event_sink.py`)
`JsonlEventSink(path)` appends one JSON object per event per line, named by `event_name`, and
flushes it at once. `close()` closes the file.

## Settings and process logging
- `ObservabilitySettings`: `trace_verbosity = summary`, `max_preview_characters = 400` (at least
  1), `jsonl_event_path = None`.
- `LoggingSettings`: `level = "INFO"`, `use_colour = True`, `log_file_path = None`,
  `quiet_loggers` (the HTTP and SDK loggers).
- `configured_logging(settings)` (`logging_configuration.py`) is a context manager: a console
  handler, a file handler when there is a path, and the levels, all undone when the block ends.
  Logging is process-wide, so two overlapping blocks each print every line: keep one harness
  open at a time.

## `__init__.py`
Re-exports exactly: `EventScope`, `HarnessEvent`, `event_name`, the ten event classes, `EventSink`,
`EventDispatcher`, `TraceLoggingSink`, `TRACE_LOGGER_NAME`, `TRACE_OUTCOME_ATTRIBUTE`,
`MetricsRegistry`, `MetricsSink`, `MetricsSnapshot`, `ModelMetrics`,
`AgentMetrics`, `ToolMetrics`, `OutputMetrics`, `JsonlEventSink`, `LoggingSettings`,
`configured_logging` and `ObservabilitySettings`.

## Tests (`tests/unit/observability/`)

| File | What it proves |
|---|---|
| `test_observability_event_dispatcher.py` | Every sink gets each event; a failing sink is logged and skipped, an interrupt is not swallowed; the preview rules. |
| `test_observability_trace_golden_lines.py` | The exact lines of every event at `full`; `summary` hides, `silent` is empty, depth indents. |
| `test_observability_trace_sink.py` | One INFO record per line, with the outcome of each event. |
| `test_observability_metrics.py` | One of each event against the whole snapshot; unknown costs; process and run totals; `summary_lines`. |
| `test_observability_jsonl_event_sink.py` | One flushed line per event; a second sink appends. |
| `test_observability_logging_configuration.py` | Console and file formats; everything is undone, also after an error; an unusable file changes nothing. |
