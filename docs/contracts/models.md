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
- `Usage` cache fields are Optional (`None` means no cache tokens), and the Optional
  `usage.cache_creation` splits `cache_creation_input_tokens` by time to live into
  `ephemeral_5m_input_tokens` and `ephemeral_1h_input_tokens` (`FakeClaudeServer` sends
  only the total);
- `message.stop_details` is a `RefusalStopDetails{category, explanation}` (both
  Optional) on refusals, else `None`;
- `messages.create` returns a message whose `_request_id` holds the `request-id`
  header; a **streamed** final message has no `_request_id` (reading it raises
  `AttributeError`), and the id is `stream.request_id` instead;
- `message.model` is whatever the server returned, so it is never used for identity.

| File | Contract |
|---|---|
| `model_settings.py` | Settings models (all `HarnessSettings`), described below the table. |
| `retry_settings.py` | `class RetrySettings(HarnessSettings){max_retries: int = 2 (0..10), retry_base_seconds: float = 1.0 (> 0)}`. `max_retries` is the number of retries `ClaudeModelClient` makes after the first attempt; it is **never** passed to an SDK client. `retry_base_seconds` is the first backoff delay. Held by `HarnessRuntimeSettings.retries` (agents.md). |
| `model_request.py` | `@dataclass(frozen=True, slots=True) class ModelRequest{scope: EventScope, model_settings: ModelSettings, system_blocks: tuple[TextBlockParam, ...], messages: tuple[ConversationMessage, ...], tools: tuple[ToolParam, ...], prompt_version_labels: tuple[str, ...]}`. `system_blocks` is the frozen system prompt with no cache markers; `tools` is already ordered. The request carries no budget: the client's `RunBudgetLedger` holds the runtime's run budget and applies it by `scope.run_identifier`, which every request must carry. Also `@dataclass(frozen=True, slots=True) class SystemPromptPart{text: str, version_label: str}` with `system_blocks_from_parts(parts) -> tuple[TextBlockParam, ...]`. |
| `request_parameters.py` | `build_request_parameters(request: ModelRequest, *, native_model_identifier: str) -> dict[str, object]` is pure. It builds `model` (the native id: **the only place** a provider's mapping is applied), `max_tokens`, `system`, `messages`, `tools` (omitted when empty) and `tool_choice={"type": "auto"}` (only with tools; plus `disable_parallel_tool_use` when `parallel_tool_calls` is false). It sets `output_config={"effort": ...}` only when effort is set, `thinking` from `ThinkingSettings`, and `metadata` when a user id is configured, then applies `apply_cache_breakpoints`. It **deep-copies** every message and block it places, so the graph state's history is never touched. |
| `cache_breakpoints.py` | `apply_cache_breakpoints(parameters: dict, settings: PromptCachingSettings) -> dict` is pure and returns new dicts. Nothing when disabled. Otherwise: with `cache_system_prompt`, it marks the **last** system block `{"type": "ephemeral", "ttl": <ttl>}` (no `ttl` key for `5m`); with `automatic_conversation_caching`, it adds a top-level `cache_control` with the same TTL. At most 4 markers in total (the top-level one counts), TTL order valid (1h before 5m). `count_cache_breakpoints(parameters) -> int`. |
| `response_conversion.py` | `@dataclass(frozen=True, slots=True) class StopDetails{category: str \| None, explanation: str \| None}`: the API's `stop_details`, which today only refusals carry. `@dataclass(frozen=True, slots=True) class ModelResponse{assistant_message: ConversationMessage, text: str, thinking_summaries: tuple[str, ...], tool_calls: tuple[ToolCall, ...], stop_reason: str, stop_details: StopDetails \| None, usage: TokenUsage, model_identifier: ModelIdentifier, request_identifier: str \| None, latency_seconds: float, served_by_fallback: bool = False}`; `stop_details` is `None` when the message has none. `assistant_message` has role `assistant` and blocks dumped with `model_dump(mode="json", exclude_none=True)`, so thinking signatures and tool ids survive byte for byte; its content may be empty (`[]`). `convert_sdk_message(message: anthropic.types.Message, *, model_identifier: ModelIdentifier, request_identifier: str \| None, cache_time_to_live: CacheTimeToLive, latency_seconds: float) -> ModelResponse`. The caller passes `request_identifier` because only it can read the id on every path (`stream.request_id` or `message._request_id`), and `cache_time_to_live` from the request's `PromptCachingSettings`. **`model_identifier` is the neutral id that was requested**; nothing reads `message.model`. So pinning a fallback, metrics by model and prices all use neutral ids on every provider. An unknown block type is kept verbatim and logged at DEBUG.<br>`convert_sdk_usage(usage: anthropic.types.Usage, *, cache_time_to_live: CacheTimeToLive) -> TokenUsage` is **the one conversion of SDK usage** (`types` does not import the SDK's `Usage`; core.md). It fills the five `TokenUsage` counts explicitly:<br>- `input_tokens` and `output_tokens` as given;<br>- `cache_read_input_tokens`: `None` reads as 0, the API's meaning (no cache tokens);<br>- the two cache-creation counts from `usage.cache_creation` (`ephemeral_5m_input_tokens`, `ephemeral_1h_input_tokens`) when it is present; a breakdown whose sum differs from a non-`None` `cache_creation_input_tokens` raises `ModelResponseInvalidError`;<br>- without a breakdown, the whole `cache_creation_input_tokens` (`None` reads as 0) goes to the count of `cache_time_to_live`. This is exact, not a guess: every cache marker the client sends carries that one time to live (`cache_breakpoints.py`). |
| `error_translation.py` | `translate_sdk_error(error: Exception, *, model_identifier: ModelIdentifier, provider: ModelProvider) -> ModelError \| None`, described below the table. |
| `retry_policy.py` | `MAXIMUM_RETRY_DELAY_SECONDS = 30.0`. `is_retryable(error: ModelError) -> bool`: true for `ModelRateLimitError`, `ModelOverloadedError` and `ModelConnectionError` only. `retry_delay_seconds(*, attempt: int, base_seconds: float, retry_after_seconds: float \| None, random_fraction: float) -> float`: the server's `retry_after_seconds` when present, else `base_seconds * 2 ** (attempt - 1)` scaled by `0.5 + random_fraction / 2` (equal jitter); either way capped at `MAXIMUM_RETRY_DELAY_SECONDS`. Pure. |
| `run_budget_ledger.py` | `class RunActivity(Protocol)`: `is_running(run_identifier: RunIdentifier) -> bool`, true while the run has an open agent invocation; the composition root passes its `MetricsRegistry`, so the ledger and the registry share one definition of a finished run. `class RunBudgetLedger(price_table: PriceTable, budget: RunBudgetSettings, *, run_activity: RunActivity, maximum_tracked_runs: int)`, thread-safe (one `threading.Lock`). Every argument is required: the price table is the provider's, the budget is the runtime's `run_budget` (agents.md), applied to every run alike, and `maximum_tracked_runs` is `ObservabilitySettings.maximum_tracked_runs`, the same limit as the registry's (no second constant). Per `run_identifier` it keeps the reserved call count and the usage per model. `reserve_call(scope: EventScope, model_identifier: ModelIdentifier) -> None` and `record_usage(scope: EventScope, usage: TokenUsage, model_identifier: ModelIdentifier) -> None`, described below the table. |
| `stop_reason_policy.py` | `check_stop_reason(response: ModelResponse, settings: ModelSettings) -> None` raises `ModelRefusalError` (category and explanation from `response.stop_details`, when present) for `refusal`, `ModelOutputTruncatedError` for `max_tokens`, `ModelContextWindowExceededError` for `model_context_window_exceeded` (R-F21: the generation filled the context window), and `ModelResponseInvalidError` for `pause_turn` (no server tools are used). `end_turn`, `tool_use` and `stop_sequence` pass. Pure: it runs after the attempt loop, on a response whose usage is already recorded. |
| `model_client.py` | `class ModelClient(Protocol)`: `async complete(request: ModelRequest) -> ModelResponse`. `class ClaudeModelClient` implements it, as described below the table. |
| `__init__.py` | Re-exports, including `EffortLevel` (from `types/enumerations.py`). |

**`model_settings.py`.** All of these are `HarnessSettings`. Each default below is
defined only here, as `Field(default=..., description=...)` (core.md); the prompt-caching
defaults are the brief's "caching on by default".
- `EffortLevel` is defined in `types/enumerations.py` (WP1) and re-exported here.
- `ThinkingSettings`:
  - `mode: Literal["adaptive", "omitted"] = "adaptive"`. `"omitted"` sends no `thinking`.
  - `display: Literal["summarized", "omitted"] = "summarized"`.
- `CacheTimeToLive(StrEnum)`: `five_minutes = "5m"`, `one_hour = "1h"`. It is a request
  option of `models/` only, never a `providers` type. The API prices the two kinds of
  cache write differently, so `TokenUsage` counts them separately
  (`convert_sdk_usage`) and the one cost formula (`providers.ModelPrice.cost_of`) prices
  each count at its own rate, with no time-to-live argument.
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

**A conversation that outgrew the context window.** The API rejects such a request with
a 400 `invalid_request_error`. There is no stable signal for this cause: SDK 2.20 defines
no `error_code` for it, and the API message must not be matched (its wording can change).
So it surfaces as `ModelRequestInvalidError` with the API message in the details, and the
translation passes a raise-site hint for `BadRequestError` and `ContentTooLargeError`
that lists an over-long conversation among the causes (remedy: start a new thread or
shorten the inputs). `ModelContextWindowExceededError` comes only from the
`model_context_window_exceeded` stop reason (`stop_reason_policy.py`).

**`RunBudgetLedger`** (R-F09). Every model call belongs to a run, so the budget always
applies: there is no exemption for scopes without a run identifier.
- `reserve_call` raises `ConfigurationError` when `scope.run_identifier` is `None`, with
  a hint to build the scope from a `RunContext` or, for work outside any agent (eval
  judges, evals.md), to mint a run identifier of its own. Otherwise, **atomically under
  the lock**, it checks the caps and then reserves the call: the run's call count goes
  up by one before the request is sent, so parallel branches of one run can never pass
  the call cap together. It raises `ModelBudgetExceededError` (details:
  `run_identifier`, the limit name, its value, the usage so far), reserving nothing,
  when, for a cap that is set (a `None` cap is no cap on that dimension):
  - the run's reserved call count + 1 would exceed `max_model_calls`;
  - the run's total input tokens (`total_input_tokens`, cache included) have reached
    `max_input_tokens`;
  - the run's output tokens have reached `max_output_tokens`;
  - the run's estimated cost (`price_table.cost_of_usage_by_model`, the one cost
    formula: each token count at its own price, 5-minute and 1-hour cache writes
    included, with no time-to-live argument) has reached `max_estimated_cost`.
  Token and cost caps are checked against the usage recorded so far, so the call that
  crosses a cap completes and the next call is refused; calls already in flight when a
  cap is reached also complete. When `max_estimated_cost` is set and `model_identifier`
  or a model already used in the run has no price in the provider's table, it raises
  `ConfigurationError` naming the model.
- `record_usage` adds the usage to the run under the model; it never counts a call
  (`reserve_call` did). It raises the same `ConfigurationError` for a scope without a
  run identifier. A failed attempt records nothing: it adds zero tokens but keeps its
  reserved call, because every request sent counts.
- **Retention** follows the metrics registry's rule (runtime.md). Past
  `maximum_tracked_runs` runs, the least recently used run that `run_activity` reports
  as finished is dropped; reserving or recording marks a run most recently used. A
  running run is never dropped, so its budget never silently restarts at zero. A run
  that makes calls outside any agent invocation (the eval judges' run) has no open
  invocation, so it counts as finished between calls; one process holds few such runs.

**`ClaudeModelClient`.** Constructor:
`(provider: ModelProvider, retries: RetrySettings, events: EventDispatcher, budget_ledger: RunBudgetLedger, *, clock: Callable[[], float] = time.perf_counter, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, random_fraction: Callable[[], float] = random.random)`.
The provider is already opened and owned by the caller; the client never opens or closes
it. The client needs no preview setting: `events.preview(...)` applies the dispatcher's
limit (runtime.md).

`complete(request)`:
1. Builds the parameters with
   `native_model_identifier=provider.native_model_identifier(model)`.
2. Runs the **attempt loop** for the request's model; the loop **returns** the
   `ModelResponse` of the first answered attempt, whatever its stop reason. For attempt
   `n` (1 to `retries.max_retries + 1`):
   - `budget_ledger.reserve_call(request.scope, model)`; every attempt, retries and
     fallbacks included, reserves its call first.
   - Takes `messages = provider.messages()` (a `ConfigurationError` from a provider that
     is not open, or is used from another event loop, propagates unchanged; nothing was
     sent).
   - Emits `ModelCallStarted` and calls the SDK: with `streaming`,
     `async with messages.stream(**parameters) as stream:` then
     `message = await stream.get_final_message()` and
     `request_identifier = stream.request_id`; otherwise
     `message = await messages.create(**parameters)` and
     `request_identifier = message._request_id`.
   - **Exception:** `translate_sdk_error(error, model_identifier=model, provider=provider)`.
     `None` re-raises the original exception unchanged (a bug; no event). Otherwise
     the attempt keeps its reserved call and records no usage (zero tokens, one call:
     every request sent counts toward `max_model_calls`); emit `ModelCallFailed`. When
     `is_retryable` and attempts remain, emit
     `ModelCallRetried{model_identifier, provider_name, attempt, error_code, delay_seconds}`,
     await `sleep(delay)` and try again; otherwise raise. Other errors are never retried.
   - **Response:** `convert_sdk_message(message, model_identifier=model, request_identifier=request_identifier, cache_time_to_live=request.model_settings.prompt_caching.time_to_live, latency_seconds=...)`,
     `budget_ledger.record_usage(scope, response.usage, model)`, and emit
     `ModelCallCompleted` with `text_preview=events.preview(response.text)` and
     `thinking_preview=events.preview(...)` of the joined thinking summaries. This
     happens for every answered attempt, including `stop_reason="refusal"`,
     `max_tokens` and `model_context_window_exceeded`, so a refused call's usage
     reaches the metrics and the ledger **before** any fallback or error.
3. **Refusal fallback** (R-F22, D14), client-side on every provider, decided after the
   loop with the refused response in hand. When the response's `stop_reason` is
   `refusal` and `refusal_fallback_model_identifier` is set and differs from the
   request's model, the client emits `ModelRefusalFallbackUsed` (`category` from
   `response.stop_details`, else `None`) and runs the attempt loop once more on the
   fallback model (mapped through `native_model_identifier`) with otherwise identical
   parameters. The fallback is never chained. The result is the fallback response with
   `served_by_fallback=True`, `model_identifier` equal to the neutral fallback id, and
   `usage` equal to the refused call's plus the fallback call's. Pinning the fallback for
   the rest of a turn is the agent's job (agents.md).
4. Applies `check_stop_reason` to the final response (the fallback's when one ran, so a
   refused fallback raises `ModelRefusalError`) and returns it. Every event carries
   `scope=request.scope` and `provider_name=provider.provider_name`, plus the request's
   `prompt_version_labels` where the event has that field.

All SDK exceptions are translated. A budget refusal emits no model-call event.

## Tests

**Unit tests:**
- parameter building: deterministic output, the native id in `model`, effort and thinking
  presence, tool choice, no `temperature`/`top_p`/`top_k`;
- the history is not mutated (identity and deep-equality checks after a build);
- cache breakpoints: every setting combination, the TTL order, at most 4 markers;
- conversion: text, thinking, tool use, empty content and unknown blocks; the response
  carries the requested neutral id whatever `message.model` says; `stop_details`;
  usage conversion (`None` counts, a `cache_creation` breakdown, a breakdown that
  disagrees with the total, the total assigned to the request's time to live);
- stop-reason policy, including `model_context_window_exceeded` and the refusal
  category and explanation;
- error translation: every SDK class (`RequestTimeoutError`, `ConflictError` and
  `APIResponseValidationError` included), `CredentialsError`, the final `AnthropicError`
  branch, the provider hook first, `None` for a foreign exception, `provider_name` and
  `retry_after_seconds` in the details; the over-long-conversation hint on a 400;
- retry delays (attempts, jitter bounds, retry-after, the cap);
- the ledger: each cap, a scope without a run identifier raising, only finished runs
  dropped, concurrent reservations from many threads never exceeding the call cap, the
  missing price;
- settings validation, including the neutral-id allow-list on both id fields.

**Integration tests** run on **all three surfaces** of `FakeClaudeServer` (`anthropic`,
`bedrock_mantle`, `bedrock_runtime`; protocol validation on) with the real SDK, the real
providers and the test safety net:
- streaming (SSE, and AWS eventstream on bedrock-runtime) and non-streaming; usage
  including cache fields; `request_identifier` set on both paths;
- the thinking signature round-trip (send the converted assistant message back; the
  journal's parsed request body deep-equals it);
- error statuses → harness errors carrying `provider_name`; the SDK client is built with
  `max_retries=0`;
- retries: `standard_http_error(429, retry_after_seconds=0.01)` then success gives two
  journal entries and one `ModelCallRetried`; a 400 is not retried; exhaustion raises
  the last error;
- the budget: a run capped at 2 calls raises `ModelBudgetExceededError` before the
  third request reaches the server; the cost cap priced with the provider's table;
- the refusal fallback: two journal entries (the native fallback id on the wire),
  `served_by_fallback`, the neutral fallback id on the response, summed usage, and no
  fallback when the request already targets the fallback model; a refusal without a
  fallback raises `ModelRefusalError` with the category, after its usage reached the
  metrics and the ledger;
- cache markers on the wire; the native model id on the wire for each surface.
