"""Integration: ``ClaudeModelClient.call`` against ``FakeClaudeServer``, with the real SDK clients.

Contract under test (``models/model_client.py``), in order: a text reply gives usage (cache
writes split by lifetime), cost, ledger record and events; a ``tool_use`` reply gives tool calls;
a flat-usage ``max_tokens`` reply records its cache writes under the configured lifetime, then
raises; two rate limits are retried (``max_retries=2``), a third raises ``ModelRateLimitError``
from the SDK error after ``ModelCallFailed``; a reached budget sends nothing and emits nothing;
one streamed round trip per surface, with the native model id on the wire. Prices are exact.
"""

from contextlib import AbstractContextManager, nullcontext
from typing import Any, Literal

import anthropic
import pytest
from anthropic.types import ToolParam

from base_harness.errors import (
    ModelBudgetExceededError,
    ModelOutputTruncatedError,
    ModelRateLimitError,
)
from base_harness.models import (
    ClaudeModelClient,
    ModelRequest,
    ModelResponse,
    ModelSettings,
    PromptCachingSettings,
)
from base_harness.observability import (
    EventDispatcher,
    EventScope,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallStarted,
)
from base_harness.providers import (
    AnthropicProviderSettings,
    BedrockProviderSettings,
    ModelPrice,
    ProviderSettings,
    build_model_provider,
)
from base_harness.runtime import RunBudgetLedger, RunBudgetSettings
from base_harness.testing import (
    ClaudeSurface,
    FakeClaudeServer,
    ScriptedPolicy,
    max_tokens_reply,
    rate_limited,
    text_reply,
    tool_use_reply,
)
from base_harness.types import AgentName, ModelIdentifier, RunIdentifier, ThreadId, TokenUsage

NEUTRAL_MODEL = ModelIdentifier("claude-opus-5-5")
BEDROCK_MODEL = f"anthropic.{NEUTRAL_MODEL}"
SCOPE = EventScope(ThreadId("thread-1"), RunIdentifier("run-1"), (AgentName("analyst"),))
PRICE = ModelPrice(
    model_identifier=NEUTRAL_MODEL,
    input_per_million=4.0,
    output_per_million=20.0,
    cache_write_five_minutes_per_million=5.0,
    cache_write_one_hour_per_million=8.0,
    cache_read_per_million=0.5,
)
LOOKUP_TOOL = ToolParam(name="lookup", description="Look up.", input_schema={"type": "object"})


class RecordingSink(list[HarnessEvent]):
    def handle(self, event: HarnessEvent) -> None:
        self.append(event)


def anthropic_settings(server: FakeClaudeServer) -> AnthropicProviderSettings:
    base_url = server.base_url_for(ClaudeSurface.ANTHROPIC)
    return AnthropicProviderSettings(
        kind="anthropic", base_url=base_url, max_retries=2, model_prices=(PRICE,)
    )


def model_request(
    ledger: RunBudgetLedger, *tools: ToolParam, time_to_live: Literal["5m", "1h"] = "5m"
) -> ModelRequest:
    caching = PromptCachingSettings(time_to_live=time_to_live)
    settings = ModelSettings(model_identifier=NEUTRAL_MODEL, max_tokens=64, prompt_caching=caching)
    return ModelRequest(
        scope=SCOPE,
        settings=settings,
        system_prompt="You answer briefly.",
        messages=({"role": "user", "content": "Hello"},),
        tools=tools,
        budget=ledger,
    )


async def call_model(
    settings: ProviderSettings, request: ModelRequest, sink: RecordingSink
) -> ModelResponse:
    async with build_model_provider(settings) as provider:
        events = EventDispatcher([sink], max_preview_characters=200)
        return await ClaudeModelClient(provider, events).call(request)


async def test_a_text_reply_gives_usage_cost_the_ledger_record_and_both_events() -> None:
    counts = {"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 400}
    cache_split = {"ephemeral_5m_input_tokens": 100, "ephemeral_1h_input_tokens": 200}
    reply_usage: Any = counts | {"cache_creation": cache_split}  # nested, like the real API
    sink = RecordingSink()
    ledger = RunBudgetLedger(RunBudgetSettings())
    with FakeClaudeServer(ScriptedPolicy([text_reply("Hi.", usage=reply_usage)])) as server:
        response = await call_model(anthropic_settings(server), model_request(ledger), sink)

    usage = TokenUsage(
        **counts,
        cache_creation_five_minutes_input_tokens=100,
        cache_creation_one_hour_input_tokens=200,
    )
    cost = (1000 * 4.0 + 200 * 20.0 + 100 * 5.0 + 200 * 8.0 + 400 * 0.5) / 1e6
    assert (response.usage, response.tool_calls, response.stop_reason) == (usage, (), "end_turn")
    assert (ledger.model_call_count, ledger.usage, ledger.estimated_cost) == (1, usage, cost)
    started, completed = sink
    assert started == ModelCallStarted(SCOPE, started.occurred_at, NEUTRAL_MODEL, "anthropic", 1)
    assert isinstance(completed, ModelCallCompleted)
    assert (completed.model_identifier, completed.usage) == (NEUTRAL_MODEL, usage)
    assert (completed.estimated_cost, completed.text_preview) == (cost, "Hi.")


async def test_a_tool_use_reply_gives_tool_calls() -> None:
    with FakeClaudeServer(ScriptedPolicy([tool_use_reply("lookup", {"term": "cache"})])) as server:
        request = model_request(RunBudgetLedger(RunBudgetSettings()), LOOKUP_TOOL)
        response = await call_model(anthropic_settings(server), request, RecordingSink())

    [tool_call] = response.tool_calls
    assert (tool_call.tool_name, dict(tool_call.arguments)) == ("lookup", {"term": "cache"})


async def test_a_max_tokens_reply_raises_truncated_and_still_records_usage() -> None:
    sink = RecordingSink()
    ledger = RunBudgetLedger(RunBudgetSettings())
    flat_usage = {"input_tokens": 1, "output_tokens": 2, "cache_creation_input_tokens": 3}
    policy = ScriptedPolicy([max_tokens_reply("Cut off", usage=flat_usage)])
    with FakeClaudeServer(policy) as server, pytest.raises(ModelOutputTruncatedError) as caught:
        await call_model(anthropic_settings(server), model_request(ledger, time_to_live="1h"), sink)

    usage = TokenUsage(input_tokens=1, output_tokens=2, cache_creation_one_hour_input_tokens=3)
    assert caught.value.message == "The reply hit max_tokens (64) before it finished."
    assert ledger.usage == usage
    assert [type(event) for event in sink] == [ModelCallStarted, ModelCallCompleted]


@pytest.mark.parametrize(
    ("rate_limit_count", "expectation"),
    [(2, nullcontext()), (3, pytest.raises(ModelRateLimitError))],
)
async def test_rate_limits_are_retried_by_the_sdk_then_translated(
    rate_limit_count: int, expectation: AbstractContextManager[Any]
) -> None:
    sink = RecordingSink()
    policy = ScriptedPolicy([rate_limited()] * rate_limit_count + [text_reply("Done.")])
    with FakeClaudeServer(policy) as server, expectation as caught:
        request = model_request(RunBudgetLedger(RunBudgetSettings()))
        await call_model(anthropic_settings(server), request, sink)

    last_event = ModelCallCompleted if caught is None else ModelCallFailed
    assert len(server.journal.requests) == 3
    assert [type(event) for event in sink] == [ModelCallStarted, last_event]
    assert caught is None or isinstance(caught.value.__cause__, anthropic.RateLimitError)


async def test_a_reached_budget_raises_before_any_request_reaches_the_server() -> None:
    sink = RecordingSink()
    ledger = RunBudgetLedger(RunBudgetSettings(max_model_calls=1))
    ledger.reserve_model_call()
    with FakeClaudeServer(ScriptedPolicy([])) as server, pytest.raises(ModelBudgetExceededError):
        await call_model(anthropic_settings(server), model_request(ledger), sink)

    assert (server.journal.requests, sink) == ((), [])


@pytest.mark.parametrize("surface", list(ClaudeSurface))
async def test_one_round_trip_per_surface(surface: ClaudeSurface) -> None:
    with FakeClaudeServer(ScriptedPolicy([text_reply("Hi.")])) as server:
        settings: ProviderSettings = anthropic_settings(server)
        if surface is not ClaudeSurface.ANTHROPIC:
            settings = BedrockProviderSettings(
                kind="bedrock",
                aws_region="us-east-1",
                model_identifier_prefix="anthropic.",
                endpoint="runtime" if surface is ClaudeSurface.BEDROCK_RUNTIME else "mantle",
                base_url=server.base_url_for(surface),
            )
        request = model_request(RunBudgetLedger(RunBudgetSettings()))
        response = await call_model(settings, request, RecordingSink())

    assert response.message == {"role": "assistant", "content": [{"type": "text", "text": "Hi."}]}
    [sent] = server.journal.requests
    wire_model = NEUTRAL_MODEL if surface is ClaudeSurface.ANTHROPIC else BEDROCK_MODEL
    assert (sent.surface, sent.model_identifier, sent.streaming) == (surface, wire_model, True)
