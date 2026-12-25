"""Integration: the failures of ``ClaudeModelClient.call`` that never retry, with the real SDK.

Contract under test (``models/model_client.py``), against ``FakeClaudeServer``:
- a refusal and a full context window raise the error of their stop reason;
- an API key with a trailing newline (an illegal header value) raises
  ``ModelConnectionError``, and the key never appears in the formatted traceback;
- a refused reservation (a reached cap, or a cost cap with an unpriced model) sends no
  request and emits no event.
The successes, truncation and rate limits are in ``test_models_client.py``.
"""

import traceback
from collections.abc import Sequence

import pytest

from base_harness.errors import (
    ConfigurationError,
    HarnessError,
    ModelBudgetExceededError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelRefusalError,
)
from base_harness.models import ClaudeModelClient, ModelRequest, ModelSettings
from base_harness.observability import EventDispatcher, EventScope, HarnessEvent
from base_harness.providers import AnthropicProviderSettings, build_model_provider
from base_harness.runtime import RunBudgetLedger, RunBudgetSettings
from base_harness.testing import (
    ClaudeSurface,
    FakeClaudeServer,
    ScriptedPolicy,
    SimulatedResponse,
    refusal_reply,
)
from base_harness.testing.simulated_responses import DEFAULT_USAGE
from base_harness.types import AgentName, RunIdentifier, ThreadId, user_text_message


class RecordingSink(list[HarnessEvent]):
    def handle(self, event: HarnessEvent) -> None:
        self.append(event)


async def failed_call(
    error_type: type[HarnessError],
    *,
    replies: Sequence[SimulatedResponse] = (),
    ledger: RunBudgetLedger | None = None,
) -> tuple[HarnessError, int, list[HarnessEvent]]:
    """Make one call with an unpriced model; return its error, request count and events."""
    sink = RecordingSink()
    request = ModelRequest(
        scope=EventScope(ThreadId("thread-1"), RunIdentifier("run-1"), (AgentName("analyst"),)),
        settings=ModelSettings(model_identifier="claude-opus-5-5"),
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
            client = ClaudeModelClient(provider, EventDispatcher([sink], max_preview_characters=9))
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
    ],
    ids=["refusal", "context_window"],
)
async def test_a_reply_without_an_answer_raises_the_error_of_its_stop_reason(
    reply: SimulatedResponse, error_type: type[HarnessError]
) -> None:
    _, request_count, _ = await failed_call(error_type, replies=[reply])

    assert request_count == 1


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
