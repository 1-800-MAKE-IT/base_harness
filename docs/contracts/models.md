# Contract: `models/`, the one Claude call wrapper (WP-N1)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

Layer 3: it imports `errors`, `types`, `config`, `runtime`, `observability`, `providers`
and `anthropic` (types and exceptions only). It never constructs an SDK client.

### `model_settings.py` (+, target 70 lines)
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

### `model_request.py` (+, target 70 lines)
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

### `request_parameters.py` (+, target 80 lines)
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

That makes at most 2 cache markers, both on blocks: bedrock-runtime rejects the top-level
`cache_control` field (automatic caching), and block markers work on every endpoint.

### `error_translation.py` (+, target 90 lines)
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

### `model_client.py` (+, target 150 lines)
```python
class ClaudeModelClient:
    def __init__(self, provider: ModelProvider, events: EventDispatcher) -> None
    @property
    def provider(self) -> ModelProvider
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
   - `"max_tokens"` raises
     `ModelOutputTruncatedError(f"The reply hit max_tokens ({settings.max_tokens}) before it finished.")`;
   - `"refusal"` raises `ModelRefusalError("The model declined the request.")`;
   - `"model_context_window_exceeded"` raises
     `ModelContextWindowExceededError("The conversation exceeds the model's context window.")`.
   Each uses its class's default hint and no details.
   These are raised after the events and the budget record.
10. It returns
    `ModelResponse(assistant_message, tool_calls_in_message(assistant_message), usage, message.stop_reason)`.

Typing: `call` passes `**cast(dict[str, Any], parameters)` to `stream` (the parameters
are a plain dict by contract); the assistant message is `cast(ConversationMessage, ...)`;
`cast(str, message.stop_reason)` carries the comment "a completed stream's final message
always has a stop reason". No other casts.

### Errors edit (`~`, in this WP)
`errors/model_errors.py` must describe what the library does:
- the module docstring lists the statuses each class covers exactly as the translation
  rules above say, drops the `details["timed_out"]` and refusal-details promises, and
  names the raisers as `models/error_translation.py`, `models/model_client.py`, the run
  budget ledger, the providers and `base_harness.types`;
- `ModelOutputTruncatedError.default_hint` is
  `"Raise max_tokens in the model settings, or ask for a shorter answer."`;
- no hint or class docstring promises details the library never sets (the translated
  errors carry only `provider_name`). The hints become:
  - `ModelRequestInvalidError`: `"Read the API's reason in the message and fix the model settings it names."`;
  - `ModelConnectionError`: `"Check network access to the model provider and its configured endpoint, or raise the timeout in the provider settings."`;
  - `ModelResponseInvalidError`: `"Check the model identifier and the installed anthropic SDK version."`.

### `__init__.py` (+)
Re-export exactly: `PromptCachingSettings`, `ModelSettings`, `ModelRequest`,
`ModelResponse`, `build_request_parameters`, `translate_model_error` and
`ClaudeModelClient`.

### Tests
- `tests/unit/models/test_models_request_parameters.py`, 3 tests:
  - caching on gives a system marker and a top-level marker with the TTL;
  - caching off gives no markers;
  - tools, effort, `output_schema` (as `output_config.format`) and thinking are placed
    correctly, and the input messages are unchanged (deep copy).
- `tests/unit/models/test_models_error_translation.py`, 1 test parametrised over rules
  2–8 (one case per SDK class named in rules 2–8, plus one unlisted status for rule 8),
  plus 1 test that a provider translation wins.
- `tests/integration/models/test_models_client.py`, against `FakeClaudeServer`:
  1. a text reply gives usage, cost (with a price), the ledger record and both events;
  2. a tool_use reply gives `tool_calls`;
  3. `max_tokens_reply` raises `ModelOutputTruncatedError` and still records usage
     (its usage is flat, with no `cache_creation` split, and the test asserts the cache
     writes land in the configured TTL's field);
  4. parametrised: `rate_limited()` twice, then success, with `max_retries=2`, succeeds
     (SDK retries); `rate_limited()` three times raises `ModelRateLimitError`, chained
     `from` the SDK error, after a `ModelCallFailed` event;
  5. one round trip per surface (parametrised over 3).
- `tests/integration/models/test_models_client_failures.py`, against `FakeClaudeServer`:
  1. parametrised: a refusal and a full context window raise their errors;
  2. an API key with a trailing newline never appears in the formatted traceback;
  3. parametrised: a reached cap, and a cost cap with an unpriced model, raise before any
     request reaches the server and before any event.
