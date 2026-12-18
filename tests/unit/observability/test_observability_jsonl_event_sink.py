"""Unit tests for ``JsonlEventSink`` on real files in ``tmp_path``.

Contract under test
-------------------
- The sink creates missing parent directories and appends one flushed line per event:
  ``{"event": <name>, "scope": {thread_id, run_identifier, agent_path, invocation_path},
  "occurred_at", ...fields}`` with ``TokenUsage`` as a dict of its five counts (the
  five-minute and one-hour cache writes kept apart), tuples as lists, sorted keys and
  non-ASCII text kept; ``provider_name`` is included for model calls, and the run's
  label and tags for run starts.
- Reopening the same path appends; events written from many threads never interleave.
- ``close()`` is idempotent; an event after ``close()`` raises ``ConfigurationError``,
  as does a path that cannot be opened (a directory).
"""

import json
import threading
from pathlib import Path

import pytest

from base_harness.errors import ConfigurationError
from base_harness.observability import (
    AgentRunStarted,
    EventScope,
    JsonlEventSink,
    ModelCallCompleted,
    StructuredOutputMissing,
)
from base_harness.types import (
    AgentName,
    InvocationIdentifier,
    ModelIdentifier,
    RunIdentifier,
    ThreadId,
    TokenUsage,
    ToolName,
)

SCOPE = EventScope(
    ThreadId("thread-1"),
    RunIdentifier("run-1"),
    (AgentName("supervisor"), AgentName("analyst")),
    (InvocationIdentifier("i1"), InvocationIdentifier("i2")),
)
USAGE = TokenUsage(
    input_tokens=1,
    output_tokens=2,
    cache_creation_five_minutes_input_tokens=3,
    cache_creation_one_hour_input_tokens=5,
    cache_read_input_tokens=4,
)
COMPLETED = ModelCallCompleted(
    SCOPE, 12.5, ModelIdentifier("claude-opus-5-5"), "bedrock", USAGE, 0.75,
    "tool_use", "Grüße", "", (ToolName("calculator"),), ("system@v1#abc",), None,
)  # fmt: skip
MISSING = StructuredOutputMissing(EventScope.unscoped(), 13.0, 1)


def read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def test_writes_one_sorted_json_object_per_event(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "events.jsonl"
    sink = JsonlEventSink(path)

    sink.handle(COMPLETED)
    sink.handle(MISSING)
    lines_before_close = read_lines(path)  # every line is flushed as soon as it is written
    sink.close()

    [first_line, second_line] = lines_before_close
    first = json.loads(first_line)
    assert first == {
        "event": "model_call_completed",
        "scope": {
            "thread_id": "thread-1",
            "run_identifier": "run-1",
            "agent_path": ["supervisor", "analyst"],
            "invocation_path": ["i1", "i2"],
        },
        "occurred_at": 12.5,
        "model_identifier": "claude-opus-5-5",
        "provider_name": "bedrock",
        "usage": {
            "input_tokens": 1,
            "output_tokens": 2,
            "cache_creation_five_minutes_input_tokens": 3,
            "cache_creation_one_hour_input_tokens": 5,
            "cache_read_input_tokens": 4,
        },
        "latency_seconds": 0.75,
        "stop_reason": "tool_use",
        "text_preview": "Grüße",
        "thinking_preview": "",
        "tool_call_names": ["calculator"],
        "prompt_version_labels": ["system@v1#abc"],
        "request_identifier": None,
    }
    assert first_line == json.dumps(first, sort_keys=True, ensure_ascii=False)
    assert json.loads(second_line)["event"] == "structured_output_missing"
    assert json.loads(second_line)["scope"]["thread_id"] is None


def test_run_starts_record_the_run_label_and_tags(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    sink = JsonlEventSink(path)

    sink.handle(AgentRunStarted(SCOPE, 1.0, "react", "", (), "nightly", ("sales", "eu")))
    sink.close()

    [line] = read_lines(path)
    record = json.loads(line)
    assert (record["run_label"], record["run_tags"]) == ("nightly", ["sales", "eu"])


def test_reopening_appends_and_threads_never_interleave(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    first_sink = JsonlEventSink(path)
    first_sink.handle(MISSING)
    first_sink.close()

    second_sink = JsonlEventSink(path)

    def write_fifty() -> None:
        for _ in range(50):
            second_sink.handle(COMPLETED)

    threads = [threading.Thread(target=write_fifty) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    second_sink.close()

    lines = read_lines(path)
    assert len(lines) == 201
    assert all(json.loads(line)["event"] for line in lines)


def test_close_is_idempotent_and_later_events_raise(tmp_path: Path) -> None:
    sink = JsonlEventSink(tmp_path / "events.jsonl")

    sink.close()
    sink.close()

    with pytest.raises(ConfigurationError, match="after it was closed"):
        sink.handle(MISSING)


def test_unopenable_path_raises_configuration_error(tmp_path: Path) -> None:
    directory = tmp_path / "events.jsonl"
    directory.mkdir()

    with pytest.raises(ConfigurationError) as raised:
        JsonlEventSink(directory)

    assert raised.value.details["jsonl_event_path"] == str(directory)
