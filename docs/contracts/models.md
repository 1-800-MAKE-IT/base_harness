# Contract: `models/`, the one Claude call wrapper

Each module's docstring states its rules in full; this page is the public API and the behaviour
other packages rely on.

Layer 3: it imports `errors`, `types`, `config`, `runtime`, `observability`, `providers`
and `anthropic` (types and exceptions only). It never constructs an SDK client.

### `model_settings.py`
```python
class PromptCachingSettings(HarnessSettings):
    enabled: bool = Field(default=True, description="Prompt caching is on by default (brief).")
    time_to_live: Literal["5m", "1h"] = Field(default="5m", description="Cache lifetime of both breakpoints.")

class ModelSettings(HarnessSettings):
    model_identifier: ModelIdentifierField = Field(description="Neutral Claude model id, e.g. claude-opus-5-5.")  # required
    max_tokens: int = Field(default=16000, ge=1, description="Output token cap per call.")
    effort: EffortLevel | None = Field(default=None, description="None: the model's own default effort.")
    thinking: Literal["adaptive", "omitted"] = Field(default="adaptive", description="adaptive sends {type: adaptive}; omitted sends no thinking field.")
    prompt_caching: PromptCachingSettings = Field(default_factory=PromptCachingSettings, description="Cache breakpoints.")
```

### `model_request.py`
```python
@dataclass(frozen=True, slots=True)
class ModelRequest:
    scope: EventScope
    settings: ModelSettings
    system_prompt: str
    messages: tuple[ConversationMessage, ...]
    tools: tuple[ToolParam, ...]          # already in final order
    budget: RunBudgetLedger
    output_schema: Mapping[str, object] | None = None   # None: free-form reply; set: structured output (the gate)

@dataclass(frozen=True, slots=True)
class ModelResponse:
    message: ConversationMessage          # {"role": "assistant", "content": [block dicts]}
    tool_calls: tuple[ToolCall, ...]
    usage: TokenUsage
    stop_reason: str
```

### `request_parameters.py`
`build_request_parameters(request: ModelRequest, *, native_model_identifier: str) -> dict[str, object]`
is pure. It returns:
- `model`: the native id; `max_tokens`;
- `system`: `[{"type": "text", "text": request.system_prompt}]`, plus
  `"cache_control": {"type": "ephemeral", "ttl": <time_to_live>}` on that block when
  caching is enabled;
- `messages`: `copy.deepcopy(list(request.messages))`, so the graph state is never
  touched, with the same `cache_control` on the last block of the last message when
  caching is enabled;
- `tools` and `tool_choice: {"type": "auto"}`, only when `request.tools` is not empty;
- `thinking: {"type": "adaptive"}` when `settings.thinking == "adaptive"`;
- `output_config`, holding `"effort": settings.effort.value` when effort is set and
  `"format": {"type": "json_schema", "schema": dict(request.output_schema)}` when
  `output_schema` is set. It is omitted when neither is set.

That makes at most 2 cache markers, both on blocks: every endpoint accepts those, while the
top-level `cache_control` field (automatic caching) is not supported everywhere.

### `error_translation.py`
`translate_model_error(error: Exception, provider: ModelProvider) -> HarnessError | None`
checks in this order:
1. `provider.translate_provider_error(error)`, if it returns an error;
2. `anthropic.AuthenticationError`, `PermissionDeniedError` or `CredentialsError` (a
   credential source that cannot be read) → `ModelAuthenticationError`;
3. `NotFoundError` → `ModelNotFoundError`;
4. `RateLimitError` → `ModelRateLimitError`;
5. `InternalServerError`, which includes `OverloadedError` (status ≥ 500), or any
   `APIStatusError` with a status below 400 (an `error` event inside a stream that began
   with HTTP 200, for example a mid-reply `overloaded_error`: a server-side failure) →
   `ModelOverloadedError`;
6. `BadRequestError`, `ContentTooLargeError` (413), `UnprocessableEntityError` (422) or
   `RequestHeaderFieldsTooLargeError` (431) → `ModelRequestInvalidError` (the request is
   wrong);
7. `APIConnectionError` (which includes `APITimeoutError`) or `RequestTimeoutError` (408)
   → `ModelConnectionError`;
8. any other `APIStatusError` (for example 402, 409, 412, 499) → the area base
   `ModelError`: an unclassified API error, not an invalid response;
9. anything else → `None`, and the caller re-raises the original.

Each message is `f"{provider.provider_name}: {error}"`, and the details are
`{"provider_name": ...}`. The caller chains the cause with `raise ... from error`.

### `model_client.py`
```python
class ClaudeModelClient:
    def __init__(self, provider: ModelProvider, events: EventDispatcher) -> None
    async def call(self, request: ModelRequest) -> ModelResponse
```
Clocks: every event's `occurred_at` is `time.time()`. Latency is measured with
`time.perf_counter()` around step 4.

`call` does these steps in order:
1. `request.budget.reserve_model_call(is_priced=provider.price_table.price_for(settings.model_identifier) is not None)`.
   It may raise `ModelBudgetExceededError`, or `ConfigurationError` for an unpriced model
   under a cost cap. Nothing is sent and no event is emitted in either case.
2. It emits `ModelCallStarted` (`message_count=len(request.messages)`).
3. `parameters = build_request_parameters(request, native_model_identifier=provider.native_model_identifier(settings.model_identifier))`.
4. `async with provider.messages.stream(**parameters) as stream: message = await stream.get_final_message()`
   (always streaming, one code path). On an exception it translates the error; if the
   result is `None` it re-raises, with no event. Otherwise it emits `ModelCallFailed`
   (`error_code=translated.error_code`) and raises the translated error `from` the
   original. For an `APIConnectionError` it first sets `error.__cause__ = None`: the HTTP
   library's error beneath it can quote an API key (a key with a trailing newline gives
   `Illegal header value b'Bearer ...'`), and the SDK's own message already states the
   reason, redacted.
5. It builds the usage:
   `TokenUsage(input_tokens=u.input_tokens, output_tokens=u.output_tokens, cache_creation_five_minutes_input_tokens=..., cache_creation_one_hour_input_tokens=..., cache_read_input_tokens=u.cache_read_input_tokens or 0)`.
   The two cache-write fields come from `u.cache_creation.ephemeral_5m_input_tokens` and
   `u.cache_creation.ephemeral_1h_input_tokens`. When `u.cache_creation is None`, all of
   `u.cache_creation_input_tokens or 0` goes to the field of the configured
   `settings.prompt_caching.time_to_live` (`"5m"` or `"1h"`), so the write is priced at
   the rate that was requested.
6. `cost = provider.price_table.cost_of(settings.model_identifier, usage)`.
7. `content = [block.model_dump(mode="json", exclude_none=True) for block in message.content]`,
   and `assistant_message = {"role": "assistant", "content": content}`.
8. It emits `ModelCallCompleted`, with:
   - `text_preview=events.preview(text_of_message(assistant_message))`;
   - `tool_call_names`;
   - `request_identifier=stream.request_id`.

   Then `request.budget.record_usage(usage, cost)`.
9. Stop reasons:
   - none at all (the stream ended before the reply was complete) raises
     `ModelResponseInvalidError("The reply stream ended before the reply was complete.")`;
   - `"max_tokens"` raises
     `ModelOutputTruncatedError(f"The reply hit max_tokens ({settings.max_tokens}) before it finished.")`;
   - `"refusal"` raises `ModelRefusalError("The model declined the request.")`;
   - `"model_context_window_exceeded"` raises
     `ModelContextWindowExceededError("The conversation exceeds the model's context window.")`.
   Each uses its class's default hint and no details.
   These are raised after the events and the budget record.
10. It returns
    `ModelResponse(assistant_message, tool_calls_in_message(assistant_message), usage, message.stop_reason)`.

A cancelled call, or one that dies on a bug, leaves `ModelCallStarted` without a partner: the
`AgentRunFinished` of the agent around it carries the error code.

### `__init__.py`
Re-export exactly: `PromptCachingSettings`, `ModelSettings`, `ModelRequest`,
`ModelResponse`, `build_request_parameters`, `translate_model_error` and
`ClaudeModelClient`.

### Tests
- `tests/unit/models/test_models_request_parameters.py`: caching on marks the system block and
  the last block of the last message with the TTL, never the top level; caching off gives no
  markers; tools, effort, `output_schema` and thinking are placed, and the input messages are
  unchanged (deep copy).
- `tests/unit/models/test_models_error_translation.py`: one case per SDK class named in rules
  2-8, plus one unlisted status; the provider's own translation wins.
- `tests/integration/models/test_models_client.py`, against `FakeClaudeServer`:
  1. a text reply gives usage, cost, the ledger record and both events;
  2. a tool_use reply gives `tool_calls`, and the request carried the tools, thinking and markers;
  3. two rate limits then success; three raise `ModelRateLimitError` after `ModelCallFailed`;
  4. on Bedrock only the request carries the native model id, and an unpriced call has no cost.
- `tests/integration/models/test_models_client_failures.py`, against `FakeClaudeServer`:
  1. a refusal, a full context window and a cut-off reply raise their errors, after the events
     and the budget record;
  2. `max_tokens` raises too, and flat cache writes land in the configured TTL's field;
  3. an API key with a trailing newline never appears in the formatted traceback;
  4. a reached cap, and a cost cap with an unpriced model, send nothing and emit nothing;
  5. an exception no rule names propagates raw, without `ModelCallFailed`.
