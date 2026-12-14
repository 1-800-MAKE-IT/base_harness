# Contracts: `models/`, the Bedrock model client (WP3)

`models/` turns a `ModelRequest` (our own frozen value) into one Bedrock Messages call
through the official SDK. It returns a `ModelResponse`.
- It owns: connection settings, per-agent model settings, cache markers, response
  conversion and SDK error translation.
- It imports `errors`, `types`, `config` and `observability` (events only).
- It never imports LangGraph.

SDK facts are in `contracts/testing.md` and `.scratch/research/anthropic-sdk-bedrock.md`:
- clients are `anthropic.AsyncAnthropicBedrockMantle` and `anthropic.AsyncAnthropicBedrock`;
- the `create` keywords include `system`, `tools`, `cache_control`, `output_config`,
  `thinking`, `tool_choice` and `metadata`;
- there is **no** `temperature`;
- `Usage` cache fields are Optional.

| File | Contract |
|---|---|
| `model_settings.py` | Settings models (all `HarnessSettings`), described below the table. |
| `connection_settings.py` | `class BedrockConnectionSettings(HarnessSettings)`, described below the table. |
| `client_factory.py` | `create_bedrock_client(settings: BedrockConnectionSettings) -> AsyncAnthropicBedrockMantle \| AsyncAnthropicBedrock` constructs the SDK client with keyword arguments only. It never logs credentials, and passes `aws_profile` only when set. A construction `ValueError` or `AnthropicError` becomes `ModelAuthenticationError` or `ConfigurationError` with a hint. |
| `model_request.py` | `@dataclass(frozen=True, slots=True) class ModelRequest` with fields `agent_path: tuple[AgentName, ...]`, `model_settings: ModelSettings`, `system_blocks: tuple[TextBlockParam, ...]` (the frozen system prompt; no cache markers here), `messages: tuple[ConversationMessage, ...]`, `tools: tuple[ToolParam, ...]` (already deterministic and ordered) and `prompt_version_labels: tuple[str, ...]`. Also `@dataclass(frozen=True, slots=True) class SystemPromptPart{text: str, version_label: str}` with `system_blocks_from_parts(parts) -> tuple[TextBlockParam, ...]`. |
| `request_parameters.py` | `build_request_parameters(request: ModelRequest) -> dict[str, object]` is a pure function. It builds `model`, `max_tokens`, `system`, `messages`, `tools` (omitted when empty) and `tool_choice={"type": "auto"}` (only when tools are present; plus `disable_parallel_tool_use` when `parallel_tool_calls` is false). It sets `output_config={"effort": ...}` only when effort is set, `thinking` from `ThinkingSettings`, and `metadata` when a user id is configured. It then applies `apply_cache_breakpoints`. It **deep-copies** every message and block it places, so later changes never touch the history stored in the graph state. |
| `cache_breakpoints.py` | `apply_cache_breakpoints(parameters: dict, settings: PromptCachingSettings) -> dict` is pure and returns new dicts. It does nothing when disabled. Otherwise: with `cache_system_prompt`, it marks the **last** system block with `{"type": "ephemeral", "ttl": <ttl>}` (the `ttl` key is omitted for `5m`); with `automatic_conversation_caching`, it adds a top-level `cache_control` with the same TTL. It never adds more than 4 markers, and leaves the TTL order valid (1h before 5m). `count_cache_breakpoints(parameters) -> int` is a test and observability helper. |
| `response_conversion.py` | `@dataclass(frozen=True, slots=True) class ModelResponse` with fields `assistant_message: ConversationMessage` (role `assistant`; content blocks dumped with `model_dump(mode="json", exclude_none=True)`, so thinking signatures and tool ids are preserved byte-for-byte), `text: str` (the joined text blocks), `thinking_summaries: tuple[str, ...]`, `tool_calls: tuple[ToolCall, ...]`, `stop_reason: str`, `usage: TokenUsage`, `model_identifier: ModelIdentifier`, `request_identifier: str \| None` and `latency_seconds: float`. `convert_sdk_message(message: anthropic.types.Message, *, latency_seconds: float) -> ModelResponse`. An unknown block type is kept verbatim in `assistant_message` (forward compatible) and logged at DEBUG. |
| `error_translation.py` | `translate_sdk_error(error: anthropic.AnthropicError, *, model_identifier) -> ModelError` maps: `AuthenticationError`/`PermissionDeniedError` → `ModelAuthenticationError`; `NotFoundError` → `ModelNotFoundError`; `BadRequestError`/`UnprocessableEntityError`/`ContentTooLargeError` → `ModelRequestInvalidError`; `RateLimitError` → `ModelRateLimitError`; `InternalServerError` (and subclasses, `OverloadedError` 529) → `ModelOverloadedError`; `APITimeoutError` → `ModelConnectionError(details timed_out=True)`; `APIConnectionError` → `ModelConnectionError`; a botocore `NoCredentialsError` (raised during signing) → `ModelAuthenticationError`. Details carry `status_code`, `request_id` and the API message when present, never headers or credentials. |
| `stop_reason_policy.py` | `check_stop_reason(response: ModelResponse, settings: ModelSettings) -> None` raises `ModelRefusalError` (with the category and explanation from `stop_details`) for `refusal`, `ModelOutputTruncatedError` for `max_tokens` and `model_context_window_exceeded`, and `ModelResponseInvalidError` for `pause_turn` (no server tools are used). `end_turn`, `tool_use` and `stop_sequence` pass. |
| `model_client.py` | `class ModelClient(Protocol)`: `async complete(request: ModelRequest) -> ModelResponse`. `class BedrockModelClient` implements it, as described below the table. |
| `client_pool.py` | `class ModelClientPool` is built from `BedrockConnectionSettings`, lazily creates one SDK client, and exposes `model_client() -> BedrockModelClient`. `async close()` closes the SDK client (`await client.close()`). It is an async context manager. Agents receive a `ModelClient`, never the pool. |
| `__init__.py` | Re-exports. |

**`model_settings.py`.** All of these are `HarnessSettings`.
- `EffortLevel(StrEnum)`: `low`, `medium`, `high`, `xhigh`, `max`. It is **defined in
  `types/enumerations.py`**, which the orchestrator creates before WP3 and WP6 start,
  because `runtime` needs it too. It is re-exported here.
- `ThinkingSettings`:
  - `mode: Literal["adaptive", "omitted"] = "adaptive"`. `"omitted"` sends no `thinking`
    parameter.
  - `display: Literal["summarized", "omitted"] = "summarized"`.
- `CacheTimeToLive(StrEnum)`: `five_minutes = "5m"`, `one_hour = "1h"`.
- `PromptCachingSettings`:
  - `enabled: bool = True`
  - `time_to_live: CacheTimeToLive = "5m"`
  - `cache_system_prompt: bool = True`
  - `automatic_conversation_caching: bool = True`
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

  Validator: `max_output_tokens > 16000` with `streaming=False` is rejected, with a hint
  to enable streaming.

**`connection_settings.py`.** `class BedrockConnectionSettings(HarnessSettings)`:
- `endpoint_kind: Literal["mantle", "bedrock_runtime"] = "mantle"`
- `aws_region: str | None = None` (else `AWS_REGION` / `AWS_DEFAULT_REGION`)
- `aws_profile: str | None = None`
- `base_url: str | None = None` (tests and proxies)
- `request_timeout_seconds: float = 600.0`
- `connect_timeout_seconds: float = 10.0`
- `max_retries: int = 2`, within `0..10`

There are no credential fields: credentials come only from the AWS chain or the
environment.

**`BedrockModelClient`.** Constructor:
`(sdk_client, connection: BedrockConnectionSettings, events: EventDispatcher, clock: Callable[[], float] = time.perf_counter)`.

`complete` does the following:
1. Builds the parameters.
2. Emits `ModelCallStarted`.
3. Calls the SDK.
   - With `streaming`: `async with client.messages.stream(**parameters) as stream:` then
     `await stream.get_final_message()`.
   - Otherwise: `await client.messages.create(**parameters)`.
   - Streaming is rejected for `bedrock_runtime` at settings validation time, with
     `ConfigurationValidationError` and a hint to set `streaming: false`.
4. Converts the result.
5. Applies the stop-reason policy.
   - On `ModelRefusalError` with `refusal_fallback_model_identifier` set, it re-issues
     the identical request once on the fallback model, emits a `ModelRefusalFallbackUsed`
     event, and applies the policy again. The fallback is never chained.
6. Emits `ModelCallCompleted` (usage, latency, stop reason, prompt version labels) or
   `ModelCallFailed` (error code), and returns or raises.

All SDK exceptions are translated.

## Tests

**Unit tests:**
- parameter building: deterministic output, effort and thinking presence, tool choice,
  no `temperature`;
- the history is not mutated, by identity and deep-equality checks after a build;
- cache breakpoints: every setting combination and the TTL order;
- conversion: text, thinking, tool use and unknown blocks;
- stop-reason policy;
- error translation for every SDK class;
- settings validation.

**Integration tests**, against `FakeBedrockServer` with the real SDK and SigV4 signing via
`applied_fake_aws_environment()`:
- streaming and non-streaming;
- usage including cache fields;
- the thinking signature round-trip, by sending the converted assistant message back and
  checking the journal body is byte-equal;
- error statuses → harness errors (with `max_retries=0`);
- the refusal fallback;
- cache markers present on the wire;
- bedrock-runtime non-streaming invoke;
- the client pool closing.
