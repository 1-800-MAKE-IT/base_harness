"""Unit tests for ``build_event_dispatcher`` and ``ObservabilitySettings``.

Contract under test
-------------------
- The metrics sink is always wired: an emitted event reaches the injected registry.
- The trace sink is always wired, on the ``base_harness.trace`` logger, with the
  settings' verbosity; the dispatcher previews with the settings' preview limit.
- Without ``jsonl_event_path`` there are no closeables; with it, the JSONL sink is wired
  and returned as the one closeable.
- ``ObservabilitySettings`` loads its documented defaults from an empty mapping and
  rejects a ``max_preview_characters`` or ``maximum_tracked_runs`` below 1.
"""

import json
import logging
from pathlib import Path

import pytest

from base_harness.config import updated_settings, validate_settings
from base_harness.errors import ConfigurationValidationError
from base_harness.observability import (
    TRACE_LOGGER_NAME,
    EventScope,
    MetricsRegistry,
    ModelCallCompleted,
    ObservabilitySettings,
    TraceVerbosity,
    build_event_dispatcher,
)
from base_harness.types import (
    AgentName,
    InvocationIdentifier,
    ModelIdentifier,
    RunIdentifier,
    ThreadId,
    TokenUsage,
)

SCOPE = EventScope(
    ThreadId("t"), RunIdentifier("run-1"), (AgentName("analyst"),), (InvocationIdentifier("i"),)
)
COMPLETED = ModelCallCompleted(
    SCOPE, 0.0, ModelIdentifier("claude-opus-5-5"), "anthropic",
    TokenUsage(input_tokens=3, output_tokens=4), 1.0, "end_turn", "", "", (), (), None,
)  # fmt: skip


def test_metrics_and_trace_sinks_are_always_wired(caplog: pytest.LogCaptureFixture) -> None:
    registry = MetricsRegistry(maximum_tracked_runs=16)
    settings = updated_settings(
        ObservabilitySettings(),
        {"trace_verbosity": TraceVerbosity.FULL, "max_preview_characters": 5},
    )
    dispatcher, closeables = build_event_dispatcher(settings, metrics_registry=registry)

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        dispatcher.emit(COMPLETED)

    assert closeables == ()
    assert registry.usage_for(RunIdentifier("run-1"), ()) == TokenUsage(
        input_tokens=3, output_tokens=4
    )
    assert [record.name for record in caplog.records] == [TRACE_LOGGER_NAME]
    assert caplog.records[0].getMessage().startswith("  Model: claude-opus-5-5 via anthropic")
    assert dispatcher.preview("abcdefgh") == "abcd…"


def test_jsonl_sink_is_wired_and_closeable_when_a_path_is_set(tmp_path: Path) -> None:
    path = tmp_path / "events.jsonl"
    settings = updated_settings(ObservabilitySettings(), {"jsonl_event_path": path})
    dispatcher, closeables = build_event_dispatcher(
        settings, metrics_registry=MetricsRegistry(maximum_tracked_runs=16)
    )

    dispatcher.emit(COMPLETED)
    for closeable in closeables:
        closeable.close()

    assert len(closeables) == 1
    [line] = path.read_text(encoding="utf-8").splitlines()
    assert json.loads(line)["event"] == "model_call_completed"


def test_settings_defaults_load_from_an_empty_mapping() -> None:
    settings = validate_settings({}, ObservabilitySettings, source_description="test")

    assert settings == ObservabilitySettings(
        trace_verbosity=TraceVerbosity.SUMMARY,
        max_preview_characters=400,
        maximum_tracked_runs=1024,
        jsonl_event_path=None,
    )


@pytest.mark.parametrize("field_name", ["max_preview_characters", "maximum_tracked_runs"])
def test_limits_below_one_are_rejected(field_name: str) -> None:
    with pytest.raises(ConfigurationValidationError, match=field_name):
        validate_settings({field_name: 0}, ObservabilitySettings, source_description="test")
