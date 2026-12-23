# Observability

Agents, tools and the model client emit typed events. `EventDispatcher` passes each one to every
sink:

| Sink | Gives you |
|---|---|
| `TraceLoggingSink` | Readable log lines, indented by agent depth |
| `MetricsSink` | Tokens, cost, calls, latency and failures, per run and per process |
| `JsonlEventSink` | One JSON line per event, for analysis in production |

Set them under `runtime` in the workflow's YAML:

```yaml
runtime:
  observability:
    trace_verbosity: full          # silent, summary or full
    jsonl_event_path: events.jsonl
```

A sink that fails is logged and never stops a run. Previews of text and arguments reach the trace
and the JSONL file, so treat both as sensitive if the data is.

## Add an event

Define it in `agent_events.py` or `call_events.py`, add it to `HarnessEvent` in `events.py`, and
give it its wording in `trace_wording.py`.

Exact API: `docs/contracts/observability.md`.
