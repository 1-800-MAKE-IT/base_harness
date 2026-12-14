# Contracts: `models/`, the Bedrock model client (WP3)

`models/` turns a `ModelRequest` (our own frozen value) into one or more Bedrock Messages
calls through the official SDK and returns a `ModelResponse`.
- It owns: connection settings, per-agent model settings, cache markers, response
  conversion, SDK error translation, **its own retries** and the **run budget** check.
  `BedrockModelClient` is the single wrapper every model call goes through.
- It imports `errors`, `types`, `config`, `observability` (events, `EventScope`,
  `ModelPrice`) and `runtime` (`RunBudgetSettings` only).
- No module here imports `langgraph`.

SDK facts are in `contracts/testing.md` and `.scratch/research/anthropic-sdk-bedrock.md`:
- clients are `anthropic.AsyncAnthropicBedrockMantle` and `anthropic.AsyncAnthropicBedrock`;
- the `create` keywords include `system`, `tools`, `cache_control`, `output_config`,
  `thinking`, `tool_choice` and `metadata`;
- there is **no** `temperature` (nor `top_p`/`top_k`);
- `Usage` cache fields are Optional.

| File | Contract |
|---|---|
| `model_settings.py` | Settings models (all `HarnessSettings`), described below the table. |
| `connection_settings.py` | `class BedrockConnectionSettings(HarnessSettings)`, described below the table. |
| `endpoint_compatibility.py` | `check_endpoint_compatibility(model_settings: ModelSettings, connection: BedrockConnectionSettings, *, subject: str) -> None` raises `ConfigurationError` (hint: set `streaming: false`) when `streaming` is true and `endpoint_kind` is `bedrock_runtime`. It replaces the old in-model check (R-F14: `ModelSettings` cannot see the endpoint). Called by `composition.validate_agent_tree` (agents and gates) and by the evals suite validation (judges). |
| `client_factory.py` | `create_bedrock_client(settings: BedrockConnectionSettings) -> AsyncAnthropicBedrockMantle \| AsyncAnthropicBedrock` constructs the SDK client with keyword arguments only, timeouts from the settings, and **always `max_retries=0`** (R-F27: `BedrockModelClient` retries). It never logs credentials and passes `aws_profile` only when set. A construction `ValueError` or `AnthropicError` becomes `ModelAuthenticationError` or `ConfigurationError` with a hint. |
| `model_request.py` | `@dataclass(frozen=True, slots=True) class ModelRequest{scope: EventScope, model_settings: ModelSettings, system_blocks: tuple[TextBlockParam, ...], messages: tuple[ConversationMessage, ...], tools: tuple[ToolParam, ...], prompt_version_labels: tuple[str, ...], budget: RunBudgetSettings \| None = None}`. `system_blocks` is the frozen system prompt with no cache markers; `tools` is already ordered; `budget` is the run's budget (`None` means no cap). Also `@dataclass(frozen=True, slots=True) class SystemPromptPart{text: str, version_label: str}` with `system_blocks_from_parts(parts) -> tuple[TextBlockParam, ...]`. |
| `request_parameters.py` | `build_request_parameters(request: ModelRequest) -> dict[str, object]` is pure. It builds `model`, `max_tokens`, `system`, `messages`, `tools` (omitted when empty) and `tool_choice={"type": "auto"}` (only with tools; plus `disable_parallel_tool_use` when `parallel_tool_calls` is false). It sets `output_config={"effort": ...}` only when effort is set, `thinking` from `ThinkingSettings`, and `metadata` when a user id is configured, then applies `apply_cache_breakpoints`. It **deep-copies** every message and block it places, so the graph state's history is never touched. |
| `cache_breakpoints.py` | `apply_cache_breakpoints(parameters: dict, settings: PromptCachingSettings) -> dict` is pure and returns new dicts. Nothing when disabled. Otherwise: with `cache_system_prompt`, it marks the **last** system block `{"type": "ephemeral", "ttl": <ttl>}` (no `ttl` key for `5m`); with `automatic_conversation_caching`, it adds a top-level `cache_control` with the same TTL. At most 4 markers in total (the top-level one counts), TTL order valid (1h before 5m). `count_cache_breakpoints(parameters) -> int`. |
| `response_conversion.py` | `@dataclass(frozen=True, slots=True) class ModelResponse{assistant_message: ConversationMessage, text: str, thinking_summaries: tuple[str, ...], tool_calls: tuple[ToolCall, ...], stop_reason: str, usage: TokenUsage, model_identifier: ModelIdentifier, request_identifier: str \| None, latency_seconds: float, served_by_fallback: bool = False}`. `assistant_message` has role `assistant` and blocks dumped with `model_dump(mode="json", exclude_none=True)`, so thinking signatures and tool ids survive byte for byte; its content may be empty (`[]`). `model_identifier` is the model that produced this response. `convert_sdk_message(message: anthropic.types.Message, *, latency_seconds: float) -> ModelResponse`. An unknown block type is kept verbatim and logged at DEBUG. |
| `error_translation.py` | `translate_sdk_error(error: anthropic.AnthropicError, *, model_identifier) -> ModelError` maps: `AuthenticationError`/`PermissionDeniedError` → `ModelAuthenticationError`; `NotFoundError` → `ModelNotFoundError`; `BadRequestError`/`UnprocessableEntityError`/`ContentTooLargeError` → `ModelRequestInvalidError`; `RateLimitError` → `ModelRateLimitError`; `InternalServerError` and subclasses (`OverloadedError` 529) → `ModelOverloadedError`; `APITimeoutError` → `ModelConnectionError(details timed_out=True)`; `APIConnectionError` → `ModelConnectionError`; a botocore `NoCredentialsError` → `ModelAuthenticationError`. Details carry `status_code`, `request_id`, the API message and `retry_after_seconds` (parsed from `retry-after-ms`, else `retry-after`) when present; never headers or credentials. |
| `retry_policy.py` | `MAXIMUM_RETRY_DELAY_SECONDS = 30.0`. `is_retryable(error: ModelError) -> bool`: true for `ModelRateLimitError`, `ModelOverloadedError` and `ModelConnectionError` only. `retry_delay_seconds(*, attempt: int, base_seconds: float, retry_after_seconds: float \| None, random_fraction: float) -> float`: the server's `retry_after_seconds` when present, else `base_seconds * 2 ** (attempt - 1)` scaled by `0.5 + random_fraction / 2` (equal jitter); either way capped at `MAXIMUM_RETRY_DELAY_SECONDS`. Pure. |
| `run_budget_ledger.py` | `class RunBudgetLedger(model_prices: Sequence[ModelPrice], *, maximum_tracked_runs: int = 1024)`, thread-safe (`threading.Lock`). Per `run_identifier` it keeps the call count and the usage per model; the least recently used run is dropped past `maximum_tracked_runs`. `check(scope: EventScope, budget: RunBudgetSettings \| None, model_identifier: ModelIdentifier) -> None` and `record(scope: EventScope, usage: TokenUsage, model_identifier: ModelIdentifier) -> None`, described below the table. |
| `stop_reason_policy.py` | `check_stop_reason(response: ModelResponse, settings: ModelSettings) -> None` raises `ModelRefusalError` (category and explanation from `stop_details`) for `refusal`, `ModelOutputTruncatedError` for `max_tokens`, `ModelContextWindowExceededError` for `model_context_window_exceeded` (R-F21), and `ModelResponseInvalidError` for `pause_turn` (no server tools are used). `end_turn`, `tool_use` and `stop_sequence` pass. |
| `model_client.py` | `class ModelClient(Protocol)`: `async complete(request: ModelRequest) -> ModelResponse`. `class BedrockModelClient` implements it, as described below the table. |
| `client_pool.py` | `class ModelClientPool(connection: BedrockConnectionSettings, *, events: EventDispatcher, budget_ledger: RunBudgetLedger)` lazily creates one SDK client and exposes `model_client() -> BedrockModelClient`. `async close()` closes the SDK client. It is an async context manager. Agents receive a `ModelClient`, never the pool. |
| `__init__.py` | Re-exports, including `EffortLevel` (from `types/enumerations.py`). |

**`model_settings.py`.** All of these are `HarnessSettings`.
- `EffortLevel` is defined in `types/enumerations.py` (WP1) and re-exported here.
- `ThinkingSettings`:
  - `mode: Literal["adaptive", "omitted"] = "adaptive"`. `"omitted"` sends no `thinking`.
  - `display: Literal["summarized", "omitted"] = "summarized"`.
- `CacheTimeToLive(StrEnum)`: `five_minutes = "5m"`, `one_hour = "1h"`.
- `PromptCachingSettings`: `enabled: bool = True`, `time_to_live: CacheTimeToLive = "5m"`,
  `cache_system_prompt: bool = True`, `automatic_conversation_caching: bool = True`.
- `ModelSettings`:
  - `model_identifier: ModelIdentifier`. **Required**, for example
    `anthropic.claude-opus-5-5`.
  - `effort: EffortLevel | None`. **Required key**; `null` means the model default.
  - `max_output_tokens: int = 32000`, within `1..128000`.
  - `thinking: ThinkingSettings = ThinkingSettings()`
  - `streaming: bool = True`
  - `prompt_caching: PromptCachingSettings = PromptCachingSettings()`
  - `parallel_tool_calls: bool = True`
  - `refusal_fallback_model_identifier: ModelIdentifier | None = None`
  - `metadata_user_identifier: str | None = None`

  Validator (raises `ValueError`): `max_output_tokens > 16000` with `streaming=False` is
  rejected, with a hint to enable streaming. The endpoint check lives in
  `endpoint_compatibility.py`.

**`connection_settings.py`.** `class BedrockConnectionSettings(HarnessSettings)`:
- `endpoint_kind: Literal["mantle", "bedrock_runtime"] = "mantle"`
- `aws_region: str | None = None` (else `AWS_REGION` / `AWS_DEFAULT_REGION`)
- `aws_profile: str | None = None`
- `base_url: str | None = None` (tests and proxies)
- `request_timeout_seconds: float = 600.0`
- `connect_timeout_seconds: float = 10.0`
- `max_retries: int = 2`, within `0..10`: retries `BedrockModelClient` makes after the
  first attempt. It is **never** passed to the SDK client.
- `retry_base_seconds: float = 1.0` (`> 0`): the first backoff delay.

There are no credential fields: credentials come only from the AWS chain or the
environment.

**`RunBudgetLedger`** (R-F09).
- `check` does nothing when `budget` is `None` or `scope.run_identifier` is `None`.
  Otherwise it raises `ModelBudgetExceededError` (details: `run_identifier`, the limit
  name, its value, the usage so far) when:
  - the run's call count + 1 would exceed `max_model_calls`;
  - the run's total input tokens (`total_input_tokens`, cache included) have reached
    `max_input_tokens`;
  - the run's output tokens have reached `max_output_tokens`;
  - the run's estimated cost (`ModelPrice.cost_of`) has reached `max_estimated_cost`.
  Token and cost caps are checked against the usage so far, so the call that crosses a
  cap completes and the next call is refused. When `max_estimated_cost` is set and
  `model_identifier` or a model already used in the run has no `ModelPrice`, `check`
  raises `ConfigurationError` naming the model.
- `record` ignores scopes without a run identifier; otherwise it adds one call and the
  usage under the model.

**`BedrockModelClient`.** Constructor:
`(sdk_client, connection: BedrockConnectionSettings, events: EventDispatcher, budget_ledger: RunBudgetLedger, *, clock: Callable[[], float] = time.perf_counter, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, random_fraction: Callable[[], float] = random.random)`.

`complete(request)`:
1. Builds the parameters.
2. Runs the **attempt loop** for the request's model. For attempt `n` (1 to
   `max_retries + 1`):
   - `budget_ledger.check(request.scope, request.budget, model)`; every attempt, retries
     and fallbacks included, passes this check first.
   - Emits `ModelCallStarted` and calls the SDK: with `streaming`,
     `async with client.messages.stream(**parameters) as stream:` then
     `await stream.get_final_message()`; otherwise `await client.messages.create(**parameters)`.
   - **SDK exception:** translate it, `record(scope, TokenUsage.ZERO, model)`: a failed
     attempt adds **zero tokens but one call**, so it counts toward `max_model_calls`
     (every request sent counts); emit `ModelCallFailed`. When
     `is_retryable` and attempts remain, emit
     `ModelCallRetried{model_identifier, attempt, error_code, delay_seconds}`, await
     `sleep(delay)` and try again; otherwise raise. Other errors are never retried.
   - **Response:** convert it, `record(scope, usage, model)`, emit `ModelCallCompleted`
     (every returned response, including `stop_reason="refusal"`, `max_tokens` and
     `model_context_window_exceeded`), then apply the stop-reason policy.
3. **Refusal fallback** (R-F22). On `ModelRefusalError`, when
   `refusal_fallback_model_identifier` is set and differs from the request's model, it
   emits `ModelRefusalFallbackUsed` and runs the attempt loop once more on the fallback
   model with otherwise identical parameters. The fallback is never chained. The result
   has `served_by_fallback=True`, and its `usage` is the refused call's plus the
   fallback call's. Pinning the fallback for the rest of a turn is the agent's job
   (agents.md).
4. Returns the response. Every event carries `scope=request.scope` and the request's
   `prompt_version_labels` where the event has that field.

All SDK exceptions are translated. A budget refusal emits no model-call event.

## Tests

**Unit tests:**
- parameter building: deterministic output, effort and thinking presence, tool choice,
  no `temperature`/`top_p`/`top_k`;
- the history is not mutated (identity and deep-equality checks after a build);
- cache breakpoints: every setting combination, the TTL order, at most 4 markers;
- conversion: text, thinking, tool use, empty content and unknown blocks;
- stop-reason policy, including `model_context_window_exceeded`;
- error translation for every SDK class, including `retry_after_seconds`;
- retry delays (attempts, jitter bounds, retry-after, the cap);
- the ledger: each cap, unscoped requests, LRU eviction, concurrent threads, the missing
  price;
- endpoint compatibility; settings validation.

**Integration tests**, against `FakeBedrockServer` (protocol validation on) with the
real SDK and SigV4 signing via `applied_fake_aws_environment()`:
- streaming and non-streaming; usage including cache fields;
- the thinking signature round-trip (send the converted assistant message back; the
  journal body is byte-equal);
- error statuses → harness errors; the SDK client is built with `max_retries=0`;
- retries: `standard_http_error(429, retry_after_seconds=0.01)` then success gives two
  journal entries and one `ModelCallRetried`; a 400 is not retried; exhaustion raises
  the last error;
- the budget: a run capped at 2 calls raises `ModelBudgetExceededError` before the
  third request reaches the server;
- the refusal fallback: two journal entries, `served_by_fallback`, summed usage, and
  no fallback when the request already targets the fallback model;
- cache markers on the wire; bedrock-runtime non-streaming invoke; the pool closing.
