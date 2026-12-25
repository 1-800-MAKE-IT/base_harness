"""Unit tests for ``build_request_parameters``: cache markers, tools, effort, schema and thinking.

Contract under test (``models/request_parameters.py``):
- caching on: the system block carries ``cache_control {"type": "ephemeral", "ttl": ...}``
  and only the last message's last block carries the same marker, never the top level;
- caching off: no marker anywhere. The request is otherwise minimal (thinking omitted,
  no tools, no effort, no schema), so the whole parameter dict is pinned exactly;
- ``tools`` with ``tool_choice {"type": "auto"}``, ``thinking {"type": "adaptive"}`` and
  ``output_config`` holding ``effort`` and ``format`` (the JSON schema) are placed as the
  contract says, and the input messages are unchanged after the parameters are changed
  (a deep copy).
The function is pure, so no server or provider is involved.
"""

from collections.abc import Mapping
from dataclasses import replace

from anthropic.types import ToolParam

from base_harness.models import (
    ModelRequest,
    ModelSettings,
    PromptCachingSettings,
    build_request_parameters,
)
from base_harness.observability import EventScope
from base_harness.runtime import RunBudgetLedger, RunBudgetSettings
from base_harness.types import (
    AgentName,
    EffortLevel,
    RunIdentifier,
    ThreadId,
    user_text_message,
)

SCOPE = EventScope(ThreadId("thread-1"), RunIdentifier("run-1"), (AgentName("planner"),))
SYSTEM_PROMPT = "You plan the work."
WIRE_MODEL = "anthropic.claude-opus-5-5"
LOOKUP_TOOL = ToolParam(
    name="lookup",
    description="Look a term up.",
    input_schema={"type": "object", "properties": {"term": {"type": "string"}}},
)
VERDICT_SCHEMA: Mapping[str, object] = {
    "type": "object",
    "properties": {"approved": {"type": "boolean"}},
    "required": ["approved"],
}


def model_request(
    settings: ModelSettings,
    *,
    tools: tuple[ToolParam, ...] = (),
    output_schema: Mapping[str, object] | None = None,
) -> ModelRequest:
    return ModelRequest(
        scope=SCOPE,
        settings=settings,
        system_prompt=SYSTEM_PROMPT,
        messages=(user_text_message("Plan the report."),),
        tools=tools,
        budget=RunBudgetLedger(RunBudgetSettings()),
        output_schema=output_schema,
    )


def test_caching_on_marks_the_system_prompt_and_only_the_last_message_with_the_ttl() -> None:
    settings = ModelSettings(
        model_identifier="claude-opus-5-5",
        prompt_caching=PromptCachingSettings(time_to_live="1h"),
    )

    request = replace(
        model_request(settings),
        messages=(user_text_message("Plan the report."), user_text_message("Go on.")),
    )

    parameters = build_request_parameters(request, native_model_identifier=WIRE_MODEL)

    marker = {"type": "ephemeral", "ttl": "1h"}
    assert parameters["system"] == [
        {"type": "text", "text": SYSTEM_PROMPT, "cache_control": marker}
    ]
    assert parameters["messages"] == [
        user_text_message("Plan the report."),
        {"role": "user", "content": [{"type": "text", "text": "Go on.", "cache_control": marker}]},
    ]
    assert "cache_control" not in parameters
    assert request.messages[-1] == user_text_message("Go on.")


def test_caching_off_gives_no_markers() -> None:
    settings = ModelSettings(
        model_identifier="claude-opus-5-5",
        thinking="omitted",
        prompt_caching=PromptCachingSettings(enabled=False),
    )

    parameters = build_request_parameters(
        model_request(settings), native_model_identifier=WIRE_MODEL
    )

    assert parameters == {
        "model": WIRE_MODEL,
        "max_tokens": 16000,
        "system": [{"type": "text", "text": SYSTEM_PROMPT}],
        "messages": [user_text_message("Plan the report.")],
    }


def test_tools_effort_schema_and_thinking_are_placed_and_messages_are_copied() -> None:
    settings = ModelSettings(model_identifier="claude-opus-5-5", effort=EffortLevel.HIGH)
    request = model_request(settings, tools=(LOOKUP_TOOL,), output_schema=VERDICT_SCHEMA)

    parameters = build_request_parameters(request, native_model_identifier=WIRE_MODEL)

    assert parameters["tools"] == [LOOKUP_TOOL]
    assert parameters["tool_choice"] == {"type": "auto"}
    assert parameters["thinking"] == {"type": "adaptive"}
    assert parameters["output_config"] == {
        "effort": "high",
        "format": {"type": "json_schema", "schema": dict(VERDICT_SCHEMA)},
    }

    # Changing the parameters' nested message content leaves the graph state untouched.
    copied_messages = parameters["messages"]
    assert isinstance(copied_messages, list)
    copied_messages[0]["content"][0]["text"] = "Changed."

    assert request.messages == (user_text_message("Plan the report."),)
