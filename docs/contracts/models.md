# Contracts: `models/`, the provider-neutral Claude model client (WP3)

`models/` turns a `ModelRequest` (our own frozen value) into one or more Messages API
calls through the injected `ModelProvider` and returns a `ModelResponse`.
- It owns: per-agent model settings, retry settings, request parameters, cache markers,
  response conversion, SDK error translation, **its own retries** and the **run budget**
  check. `ClaudeModelClient` is the single wrapper every model call goes through, on
  every provider.
- It never constructs an SDK client and never knows which provider it talks to: the
  provider supplies the SDK resource, the wire model id, its own exceptions and its
  prices (providers.md).
- It imports `errors`, `types`, `config`, `providers`, `observability` (events,
  `EventScope`) and `runtime` (`RunBudgetSettings` only).
- No module here imports `langgraph`.

SDK facts are in `contracts/testing.md` and `.scratch/research/anthropic-sdk-bedrock.md`:
- the provider's `messages()` returns `anthropic.resources.messages.AsyncMessages`, the
  same class on every SDK client;
- the `create` keywords include `system`, `tools`, `cache_control`, `output_config`,
  `thinking`, `tool_choice` and `metadata`;
- there is **no** `temperature` (nor `top_p`/`top_k`);
- `Usage` cache fields are Optional;
- `message.model` is whatever the server returned, so it is never used for identity.

| File | Contract |
|---|---|
| `model_settings.py` | Settings models (all `HarnessSettings`), described below the table. |
| `retry_settings.py` | `class RetrySettings(HarnessSettings){max_retries: int = 2 (0..10), retry_base_seconds: float = 1.0 (> 0)}`. `max_retries` is the number of retries `ClaudeModelClient` makes after the first attempt; it is **never** passed to an SDK client. `retry_base_seconds` is the first backoff delay. Held by `HarnessRuntimeSettings.retries` (agents.md). |
| `model_request.py` | `@dataclass(frozen=True, slots=True) class ModelRequest{scope: EventScope, model_settings: ModelSettings, system_blocks: tuple[TextBlockParam, ...], messages: tuple[ConversationMessage, ...], tools: tuple[ToolParam, ...], prompt_version_labels: tuple[str, ...]}`. `system_blocks` is the frozen system prompt with no cache markers; `tools` is already ordered. The request carries no budget: the client's `RunBudgetLedger` holds the runtime's run budget and applies it by `scope.run_identifier`. Also `@dataclass(frozen=True, slots=True) class SystemPromptPart{text: str, version_label: str}` with `system_blocks_from_parts(parts) -> tuple[TextBlockParam, ...]`. |
| `request_parameters.py` | `build_request_parameters(request: ModelRequest, *, native_model_identifier: str) -> dict[str, object]` is pure. It builds `model` (the native id: **the only place** a provider's mapping is applied), `max_tokens`, `system`, `messages`, `tools` (omitted when empty) and `tool_choice={"type": "auto"}` (only with tools; plus `disable_parallel_tool_use` when `parallel_tool_calls` is false). It sets `output_config={"effort": ...}` only when effort is set, `thinking` from `ThinkingSettings`, and `metadata` when a user id is configured, then applies `apply_cache_breakpoints`. It **deep-copies** every message and block it places, so the graph state's history is never touched. |
| `cache_breakpoints.py` | `apply_cache_breakpoints(parameters: dict, settings: PromptCachingSettings) -> dict` is pure and returns new dicts. Nothing when disabled. Otherwise: with `cache_system_prompt`, it marks the **last** system block `{"type": "ephemeral", "ttl": <ttl>}` (no `ttl` key for `5m`); with `automatic_conversation_caching`, it adds a top-level `cache_control` with the same TTL. At most 4 markers in total (the top-level one counts), TTL order valid (1h before 5m). `count_cache_breakpoints(parameters) -> int`. |
| `response_conversion.py` | `@dataclass(frozen=True, slots=True) class ModelResponse{assistant_message: ConversationMessage, text: str, thinking_summaries: tuple[str, ...], tool_calls: tuple[ToolCall, ...], stop_reason: str, usage: TokenUsage, model_identifier: ModelIdentifier, request_identifier: str \| None, latency_seconds: float, served_by_fallback: bool = False}`. `assistant_message` has role `assistant` and blocks dumped with `model_dump(mode="json", exclude_none=True)`, so thinking signatures and tool ids survive byte for byte; its content may be empty (`[]`). `convert_sdk_message(message: anthropic.types.Message, *, model_identifier: ModelIdentifier, latency_seconds: float) -> ModelResponse`. **`model_identifier` is the neutral id that was requested**; nothing reads `message.model`. So pinning a fallback, metrics by model and prices all use neutral ids on every provider. An unknown block type is kept verbatim and logged at DEBUG. |
| `error_translation.py` | `translate_sdk_error(error: Exception, *, model_identifier: ModelIdentifier, provider: ModelProvider) -> ModelError \| None`, described below the table. |
| `retry_policy.py` | `MAXIMUM_RETRY_DELAY_SECONDS = 30.0`. `is_retryable(error: ModelError) -> bool`: true for `ModelRateLimitError`, `ModelOverloadedError` and `ModelConnectionError` only. `retry_delay_seconds(*, attempt: int, base_seconds: float, retry_after_seconds: float \| None, random_fraction: float) -> float`: the server's `retry_after_seconds` when present, else `base_seconds * 2 ** (attempt - 1)` scaled by `0.5 + random_fraction / 2` (equal jitter); either way capped at `MAXIMUM_RETRY_DELAY_SECONDS`. Pure. |
| `run_budget_ledger.py` | `class RunBudgetLedger(price_table: PriceTable, budget: RunBudgetSettings, *, maximum_tracked_runs: int = 1024)`, thread-safe (`threading.Lock`). The price table is the provider's; the budget is the runtime's `run_budget` (agents.md), applied to every run alike. Per `run_identifier` it keeps the call count and the usage per model; the least recently used run is dropped past `maximum_tracked_runs`. `check(scope: EventScope, model_identifier: ModelIdentifier) -> None` and `record(scope: EventScope, usage: TokenUsage, model_identifier: ModelIdentifier) -> None`, described below the table. |
| `stop_reason_policy.py` | `check_stop_reason(response: ModelResponse, settings: ModelSettings) -> None` raises `ModelRefusalError` (category and explanation from `stop_details`) for `refusal`, `ModelOutputTruncatedError` for `max_tokens`, `ModelContextWindowExceededError` for `model_context_window_exceeded` (R-F21), and `ModelResponseInvalidError` for `pause_turn` (no server tools are used). `end_turn`, `tool_use` and `stop_sequence` pass. |
| `model_client.py` | `class ModelClient(Protocol)`: `async complete(request: ModelRequest) -> ModelResponse`. `class ClaudeModelClient` implements it, as described below the table. |
| `__init__.py` | Re-exports, including `EffortLevel` (from `types/enumerations.py`). |

**`model_settings.py`.** All of these are `HarnessSettings`. Each default below is
defined only here, as `Field(default=..., description=...)` (core.md); the prompt-caching
defaults are the brief's "caching on by default".
- `EffortLevel` is defined in `types/enumerations.py` (WP1) and re-exported here.
- `ThinkingSettings`:
  - `mode: Literal["adaptive", "omitted"] = "adaptive"`. `"omitted"` sends no `thinking`.
  - `display: Literal["summarized", "omitted"] = "summarized"`.
- `CacheTimeToLive(StrEnum)`: `five_minutes = "5m"`, `one_hour = "1h"`.
- `PromptCachingSettings`: `enabled: bool = True`,
  `time_to_live: CacheTimeToLive = CacheTimeToLive.five_minutes`,
  `cache_system_prompt: bool = True`, `automatic_conversation_caching: bool = True`.
- `ModelSettings`:
  - `model_identifier: ModelIdentifierField`. **Required**, a neutral id, for example
    `claude-opus-5-5`.
  - `effort: EffortLevel | None`. **Required key** with no default (there is no
    universally right effort, D11); `null` means the model's own default.
  - `max_output_tokens: int = 32000`, within `1..128000`.
  - `thinking: ThinkingSettings = ThinkingSettings()`
  - `streaming: bool = True`
  - `prompt_caching: PromptCachingSettings = PromptCachingSettings()`
  - `parallel_tool_calls: bool = True`
  - `refusal_fallback_model_identifier: ModelIdentifierField | None = None`: `None`
    means no refusal fallback.
  - `metadata_user_identifier: str | None = None`: `None` means no `metadata` is sent.

  Validator (raises `ValueError`): `max_output_tokens > 16000` with `streaming=False` is
  rejected, with a hint to enable streaming. Every provider supports streaming, so the
  settings never depend on the provider.

**`translate_sdk_error`**, in order:
1. `provider.translate_provider_error(error)`; a result is returned as is.
2. The SDK table:
   - `AuthenticationError`, `PermissionDeniedError` → `ModelAuthenticationError`;
   - `NotFoundError` → `ModelNotFoundError`;
   - `BadRequestError`, `UnprocessableEntityError`, `ContentTooLargeError` (413) →
     `ModelRequestInvalidError`;
   - `RateLimitError` → `ModelRateLimitError`;
   - `InternalServerError` and its subclasses (`OverloadedError`, 529) →
     `ModelOverloadedError`;
   - `ConflictError` (409, transient) → `ModelOverloadedError`;
   - `RequestTimeoutError` (408) → `ModelConnectionError` (`details["timed_out"] = True`);
   - `APITimeoutError` → `ModelConnectionError` (`details["timed_out"] = True`);
   - `APIConnectionError` → `ModelConnectionError`;
   - `CredentialsError` → `ModelAuthenticationError`;
   - `APIResponseValidationError` → `ModelResponseInvalidError`.

   The retryable classes therefore follow the SDK's own retry set (408, 409, 429, 5xx
   and connection errors), with retries owned by `ClaudeModelClient`.
3. Any other `AnthropicError` → `ModelRequestInvalidError` (not retryable, carrying the
   SDK's message), so no SDK exception goes untranslated.
4. Anything else returns `None`: it is neither an SDK exception nor claimed by the
   provider, so the caller re-raises it unchanged as a bug.

Hints for server-side 401, 403 and 404 are neutral (they name no provider). Details carry
`provider_name`, and when present `status_code`, `request_id`, the API message and
`retry_after_seconds` (parsed from `retry-after-ms`, else `retry-after`); never headers or
credentials.

**`RunBudgetLedger`** (R-F09).
- `check` does nothing when `scope.run_identifier` is `None` (work outside any run, such
  as eval judges). Otherwise it raises `ModelBudgetExceededError` (details:
  `run_identifier`, the limit name, its value, the usage so far) when, for a cap that
  is set (a `None` cap is no cap on that dimension):
  - the run's call count + 1 would exceed `max_model_calls`;
  - the run's total input tokens (`total_input_tokens`, cache included) have reached
    `max_input_tokens`;
  - the run's output tokens have reached `max_output_tokens`;
  - the run's estimated cost (`price_table.cost_of_usage_by_model`) has reached
    `max_estimated_cost`.
  Token and cost caps are checked against the usage so far, so the call that crosses a
  cap completes and the next call is refused. When `max_estimated_cost` is set and
  `model_identifier` or a model already used in the run has no price in the provider's
  table, `check` raises `ConfigurationError` naming the model.
- `record` ignores scopes without a run identifier; otherwise it adds one call and the
  usage under the model.

**`ClaudeModelClient`.** Constructor:
`(provider: ModelProvider, retries: RetrySettings, events: EventDispatcher, budget_ledger: RunBudgetLedger, *, clock: Callable[[], float] = time.perf_counter, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, random_fraction: Callable[[], float] = random.random)`.
The provider is already opened and owned by the caller; the client never opens or closes
it.

`complete(request)`:
1. Builds the parameters with
   `native_model_identifier=provider.native_model_identifier(model)`.
2. Runs the **attempt loop** for the request's model. For attempt `n` (1 to
   `retries.max_retries + 1`):
   - `budget_ledger.check(request.scope, model)`; every attempt, retries and fallbacks
     included, passes this check first.
   - Takes `messages = provider.messages()` (a `ConfigurationError` from a provider that
     is not open, or is used from another event loop, propagates unchanged; nothing was
     sent).
   - Emits `ModelCallStarted` and calls the SDK: with `streaming`,
     `async with messages.stream(**parameters) as stream:` then
     `await stream.get_final_message()`; otherwise `await messages.create(**parameters)`.
   - **Exception:** `translate_sdk_error(error, model_identifier=model, provider=provider)`.
     `None` re-raises the original exception unchanged (a bug; no event). Otherwise
     `record(scope, TokenUsage.ZERO, model)`: a failed attempt adds **zero tokens but
     one call**, so it counts toward `max_model_calls` (every request sent counts); emit
     `ModelCallFailed`. When `is_retryable` and attempts remain, emit
     `ModelCallRetried{model_identifier, provider_name, attempt, error_code, delay_seconds}`,
     await `sleep(delay)` and try again; otherwise raise. Other errors are never retried.
   - **Response:** `convert_sdk_message(message, model_identifier=model, latency_seconds=...)`,
     `record(scope, usage, model)`, emit `ModelCallCompleted` (every returned response,
     including `stop_reason="refusal"`, `max_tokens` and
     `model_context_window_exceeded`), then apply the stop-reason policy.
3. **Refusal fallback** (R-F22, D14), client-side on every provider. On
   `ModelRefusalError`, when `refusal_fallback_model_identifier` is set and differs from
   the request's model, it emits `ModelRefusalFallbackUsed` and runs the attempt loop
   once more on the fallback model (mapped through `native_model_identifier`) with
   otherwise identical parameters. The fallback is never chained. The result has
   `served_by_fallback=True`, `model_identifier` equal to the neutral fallback id, and
   `usage` equal to the refused call's plus the fallback call's. Pinning the fallback
   for the rest of a turn is the agent's job (agents.md).
4. Returns the response. Every event carries `scope=request.scope` and
   `provider_name=provider.provider_name`, plus the request's `prompt_version_labels`
   where the event has that field.

All SDK exceptions are translated. A budget refusal emits no model-call event.

## Tests

**Unit tests:**
- parameter building: deterministic output, the native id in `model`, effort and thinking
  presence, tool choice, no `temperature`/`top_p`/`top_k`;
- the history is not mutated (identity and deep-equality checks after a build);
- cache breakpoints: every setting combination, the TTL order, at most 4 markers;
- conversion: text, thinking, tool use, empty content and unknown blocks; the response
  carries the requested neutral id whatever `message.model` says;
- stop-reason policy, including `model_context_window_exceeded`;
- error translation: every SDK class (`RequestTimeoutError`, `ConflictError` and
  `APIResponseValidationError` included), `CredentialsError`, the final `AnthropicError`
  branch, the provider hook first, `None` for a foreign exception, `provider_name` and
  `retry_after_seconds` in the details;
- retry delays (attempts, jitter bounds, retry-after, the cap);
- the ledger: each cap, unscoped requests, LRU eviction, concurrent threads, the missing
  price;
- settings validation, including the neutral-id allow-list on both id fields.

**Integration tests** run on **all three surfaces** of `FakeClaudeServer` (`anthropic`,
`bedrock_mantle`, `bedrock_runtime`; protocol validation on) with the real SDK, the real
providers and the test safety net:
- streaming (SSE, and AWS eventstream on bedrock-runtime) and non-streaming; usage
  including cache fields;
- the thinking signature round-trip (send the converted assistant message back; the
  journal body is byte-equal);
- error statuses → harness errors carrying `provider_name`; the SDK client is built with
  `max_retries=0`;
- retries: `standard_http_error(429, retry_after_seconds=0.01)` then success gives two
  journal entries and one `ModelCallRetried`; a 400 is not retried; exhaustion raises
  the last error;
- the budget: a run capped at 2 calls raises `ModelBudgetExceededError` before the
  third request reaches the server; the cost cap priced with the provider's table;
- the refusal fallback: two journal entries (the native fallback id on the wire),
  `served_by_fallback`, the neutral fallback id on the response, summed usage, and no
  fallback when the request already targets the fallback model;
- cache markers on the wire; the native model id on the wire for each surface.
