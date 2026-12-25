"""Integration: the failures of ``ClaudeModelClient.call`` that never retry, with the real SDK.

Contract under test (``models/model_client.py``), against ``FakeClaudeServer``:
- a refusal, a full context window and a reply cut off before its stop reason raise their
  error, after the events and the budget record;
- so does ``max_tokens``, whose flat usage counts cache writes under the configured lifetime;
- an API key with a trailing newline (an illegal header value) raises
  ``ModelConnectionError``, and the key never appears in the formatted traceback;
- a refused reservation (a reached cap, or a cost cap with an unpriced model) sends no
  request and emits no event;
- an exception no rule names is a bug: it propagates raw, without ``ModelCallFailed``.
The successes and rate limits are in ``test_models_client.py``.
"""

import traceback
from collections.abc import Sequence
from typing import Literal

import pytest

from base_harness.errors import (
    ConfigurationError,
    HarnessError,
    ModelBudgetExceededError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelOutputTruncatedError,
    ModelRefusalError,
    ModelResponseInvalidError,
)
from base_harness.models import (
    ClaudeModelClient,
    ModelRequest,
    ModelSettings,
    PromptCachingSettings,
)
from base_harness.observability import (
    EventDispatcher,
    EventScope,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallStarted,
)
from base_harness.providers import AnthropicProviderSettings, build_model_provider
from base_harness.runtime import RunBudgetLedger, RunBudgetSettings
from base_harness.testing import (
    ClaudeSurface,
    FakeClaudeServer,
    ScriptedPolicy,
    SimulatedResponse,
    max_tokens_reply,
    refusal_reply,
)
from base_harness.testing.simulated_responses import DEFAULT_USAGE
from base_harness.types import AgentName, RunIdentifier, ThreadId, TokenUsage, user_text_message


class RecordingSink(list[HarnessEvent]):
    def handle(self, event: HarnessEvent) -> None:
        self.append(event)


async def failed_call[ErrorT: Exception](
    error_type: type[ErrorT],
    *,
    replies: Sequence[SimulatedResponse] = (),
    ledger: RunBudgetLedger | None = None,
    time_to_live: Literal["5m", "1h"] = "5m",
) -> tuple[ErrorT, int, list[HarnessEvent]]:
    """Make one call with an unpriced model; return its error, request count and events."""
    sink = RecordingSink()
    request = ModelRequest(
        scope=EventScope(ThreadId("thread-1"), RunIdentifier("run-1"), (AgentName("analyst"),)),
        settings=ModelSettings(
            model_identifier="claude-opus-5-5",
            max_tokens=64,
            prompt_caching=PromptCachingSettings(time_to_live=time_to_live),
        ),
        system_prompt="You answer briefly.",
        messages=(user_text_message("Hello"),),
        tools=(),
        budget=ledger if ledger is not None else RunBudgetLedger(RunBudgetSettings()),
    )

    with FakeClaudeServer(ScriptedPolicy(replies)) as server:
        settings = AnthropicProviderSettings(
            kind="anthropic", base_url=server.base_url_for(ClaudeSurface.ANTHROPIC), max_retries=0
        )
        async with build_model_provider(settings) as provider:
            client = ClaudeModelClient(
                provider, EventDispatcher([sink], max_preview_characters=200)
            )
            with pytest.raises(error_type) as caught:
                await client.call(request)

    return caught.value, len(server.journal.requests), sink


@pytest.mark.parametrize(
    ("reply", "error_type"),
    [
        (refusal_reply(), ModelRefusalError),
        (
            SimulatedResponse((), "model_context_window_exceeded", DEFAULT_USAGE),
            ModelContextWindowExceededError,
        ),
        (SimulatedResponse((), None, DEFAULT_USAGE), ModelResponseInvalidError),
    ],
    ids=["refusal", "context_window", "cut_off_stream"],
)
async def test_a_reply_without_an_answer_raises_the_error_of_its_stop_reason(
    reply: SimulatedResponse, error_type: type[HarnessError]
) -> None:
    ledger = RunBudgetLedger(RunBudgetSettings())

    _, request_count, events = await failed_call(error_type, replies=[reply], ledger=ledger)

    assert request_count == 1
    assert [type(event) for event in events] == [ModelCallStarted, ModelCallCompleted]
    assert ledger.usage.input_tokens == DEFAULT_USAGE["input_tokens"]


@pytest.mark.parametrize(
    ("time_to_live", "cache_write_field"),
    [
        ("5m", "cache_creation_five_minutes_input_tokens"),
        ("1h", "cache_creation_one_hour_input_tokens"),
    ],
)
async def test_a_max_tokens_reply_raises_truncated_and_still_records_usage(
    time_to_live: Literal["5m", "1h"], cache_write_field: str
) -> None:
    ledger = RunBudgetLedger(RunBudgetSettings())
    flat_usage = {"input_tokens": 1, "output_tokens": 2, "cache_creation_input_tokens": 3}
    reply = max_tokens_reply("Cut off", usage=flat_usage)

    error, _, _ = await failed_call(
        ModelOutputTruncatedError, replies=[reply], ledger=ledger, time_to_live=time_to_live
    )

    assert error.message == "The reply hit max_tokens (64) before it finished."
    assert ledger.usage == TokenUsage(input_tokens=1, output_tokens=2, **{cache_write_field: 3})


async def test_a_malformed_api_key_never_reaches_the_traceback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-CANARY\n")

    error, _, _ = await failed_call(ModelConnectionError)

    assert "sk-CANARY" not in "".join(traceback.format_exception(error))


@pytest.mark.parametrize(
    ("budget", "error_type"),
    [
        (RunBudgetSettings(max_model_calls=1), ModelBudgetExceededError),
        (RunBudgetSettings(max_estimated_cost=1.0), ConfigurationError),
    ],
    ids=["reached_cap", "unpriced_model_under_a_cost_cap"],
)
async def test_a_refused_reservation_sends_and_emits_nothing(
    budget: RunBudgetSettings, error_type: type[HarnessError]
) -> None:
    ledger = RunBudgetLedger(budget)
    ledger.reserve_model_call(is_priced=True)

    _, request_count, events = await failed_call(error_type, ledger=ledger)

    assert (request_count, events) == (0, [])


async def test_an_unknown_exception_propagates_raw(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_stream(*_: object, **__: object) -> None:
        raise ValueError("A bug.")

    monkeypatch.setattr("anthropic.resources.messages.AsyncMessages.stream", broken_stream)

    _, _, events = await failed_call(ValueError)

    assert [type(event) for event in events] == [ModelCallStarted]
