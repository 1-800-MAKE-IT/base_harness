"""``ClaudeModelClient``: the one place where the library calls Claude.

Contract
--------
``class ClaudeModelClient(provider: ModelProvider, events: EventDispatcher)``:
- ``provider`` (property): the injected provider.
- ``async call(request: ModelRequest) -> ModelResponse`` does these steps in order:
  1. ``request.budget.reserve_model_call()`` (may raise ``ModelBudgetExceededError``);
  2. emits ``ModelCallStarted`` (``message_count=len(request.messages)``);
  3. ``build_request_parameters`` for the provider's native id of the model;
  4. ``async with provider.messages.stream(**parameters) as stream`` and
     ``await stream.get_final_message()`` (always streaming). An exception is
     translated: ``None`` re-raises the original with no event; otherwise it emits
     ``ModelCallFailed`` and raises the translated error ``from`` the original;
  5. ``TokenUsage``: the cache writes come from ``usage.cache_creation`` (5m and 1h);
     without it, all of ``cache_creation_input_tokens or 0`` goes to the field of the
     configured ``prompt_caching.time_to_live``;
  6. ``cost = provider.price_table.cost_of(model, usage)``;
  7. ``{"role": "assistant", "content": [block.model_dump(mode="json",
     exclude_none=True), ...]}``;
  8. emits ``ModelCallCompleted`` (preview, tool call names, ``stream.request_id``),
     then ``request.budget.record_usage(usage, cost)``, so a paid call always reaches
     the trace and the metrics even when the ledger then raises;
  9. after the events and the budget record, raises ``ModelOutputTruncatedError``
     (``"max_tokens"``), ``ModelRefusalError`` (``"refusal"``) or
     ``ModelContextWindowExceededError`` (``"model_context_window_exceeded"``), each
     with its class's default hint and no details;
  10. returns ``ModelResponse(message, tool calls, usage, stop_reason)``.

Clocks: events use ``time.time()``; latency is ``time.perf_counter()`` around step 4.
Invariants: events, prices and the ledger see the neutral model id; only the request
carries the native one. ``request.messages`` is never changed.

This module does NOT construct SDK clients, retry (the SDK does) or decide what an
agent does with a response.
"""

import time
from typing import Any, cast

from base_harness.errors import (
    ModelContextWindowExceededError,
    ModelOutputTruncatedError,
    ModelRefusalError,
)
from base_harness.models.error_translation import translate_model_error
from base_harness.models.model_request import ModelRequest, ModelResponse
from base_harness.models.request_parameters import build_request_parameters
from base_harness.observability import (
    EventDispatcher,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallStarted,
)
from base_harness.providers import ModelProvider
from base_harness.types import (
    ConversationMessage,
    ModelIdentifier,
    TokenUsage,
    text_of_message,
    tool_calls_in_message,
)

# ---- Client ----


class ClaudeModelClient:
    """Calls Claude through the injected provider: budget, events, usage, cost and errors."""

    def __init__(self, provider: ModelProvider, events: EventDispatcher) -> None:
        self._provider = provider
        self._events = events

    @property
    def provider(self) -> ModelProvider:
        """The injected model provider."""
        return self._provider

    async def call(self, request: ModelRequest) -> ModelResponse:
        """Make one model call for ``request``; see the module docstring for the steps."""
        settings = request.settings
        model_identifier = ModelIdentifier(settings.model_identifier)
        provider_name = self._provider.provider_name

        # ---- 1. Reserve the call in the run budget ----
        request.budget.reserve_model_call()

        # ---- 2. Started ----
        self._events.emit(
            ModelCallStarted(
                scope=request.scope,
                occurred_at=time.time(),
                model_identifier=model_identifier,
                provider_name=provider_name,
                message_count=len(request.messages),
            )
        )

        # ---- 3. Request parameters ----
        parameters = build_request_parameters(
            request,
            native_model_identifier=self._provider.native_model_identifier(model_identifier),
        )

        # ---- 4. Stream through the provider's SDK client ----
        started_at = time.perf_counter()

        try:
            async with self._provider.messages.stream(**cast(dict[str, Any], parameters)) as stream:
                message = await stream.get_final_message()
        except Exception as error:
            translated = translate_model_error(error, self._provider)
            if translated is None:
                raise

            self._events.emit(
                ModelCallFailed(
                    scope=request.scope,
                    occurred_at=time.time(),
                    model_identifier=model_identifier,
                    provider_name=provider_name,
                    error_code=translated.error_code,
                    latency_seconds=time.perf_counter() - started_at,
                )
            )
            raise translated from error

        latency_seconds = time.perf_counter() - started_at

        # ---- 5. Token usage, with the per-lifetime cache-write split ----
        reported_usage = message.usage
        cache_creation = reported_usage.cache_creation
        unsplit_cache_write_tokens = reported_usage.cache_creation_input_tokens or 0

        if cache_creation is not None:
            five_minutes_cache_write_tokens = cache_creation.ephemeral_5m_input_tokens
            one_hour_cache_write_tokens = cache_creation.ephemeral_1h_input_tokens
        elif settings.prompt_caching.time_to_live == "1h":
            five_minutes_cache_write_tokens = 0
            one_hour_cache_write_tokens = unsplit_cache_write_tokens
        else:
            five_minutes_cache_write_tokens = unsplit_cache_write_tokens
            one_hour_cache_write_tokens = 0

        usage = TokenUsage(
            input_tokens=reported_usage.input_tokens,
            output_tokens=reported_usage.output_tokens,
            cache_creation_five_minutes_input_tokens=five_minutes_cache_write_tokens,
            cache_creation_one_hour_input_tokens=one_hour_cache_write_tokens,
            cache_read_input_tokens=reported_usage.cache_read_input_tokens or 0,
        )

        # ---- 6. Cost ----
        cost = self._provider.price_table.cost_of(model_identifier, usage)

        # ---- 7. The assistant message as plain block dicts ----
        content = [block.model_dump(mode="json", exclude_none=True) for block in message.content]
        assistant_message = cast(ConversationMessage, {"role": "assistant", "content": content})
        tool_calls = tool_calls_in_message(assistant_message)

        # A completed stream's final message always has a stop reason.
        stop_reason = cast(str, message.stop_reason)

        # ---- 8. Completed ----
        self._events.emit(
            ModelCallCompleted(
                scope=request.scope,
                occurred_at=time.time(),
                model_identifier=model_identifier,
                provider_name=provider_name,
                usage=usage,
                estimated_cost=cost,
                latency_seconds=latency_seconds,
                stop_reason=stop_reason,
                text_preview=self._events.preview(text_of_message(assistant_message)),
                tool_call_names=tuple(tool_call.tool_name for tool_call in tool_calls),
                request_identifier=stream.request_id,
            )
        )

        # After the event, so a paid call always reaches the trace and metrics.
        request.budget.record_usage(usage, cost)

        # ---- 9. Stop reasons that end the call ----
        if stop_reason == "max_tokens":
            raise ModelOutputTruncatedError(
                f"The reply hit max_tokens ({settings.max_tokens}) before it finished."
            )

        if stop_reason == "refusal":
            raise ModelRefusalError("The model declined the request.")

        if stop_reason == "model_context_window_exceeded":
            raise ModelContextWindowExceededError(
                "The conversation exceeds the model's context window."
            )

        # ---- 10. Response ----
        return ModelResponse(assistant_message, tool_calls, usage, stop_reason)
