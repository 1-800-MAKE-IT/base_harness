# Contract: `providers/` (WP-L3, together with runtime.md)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

- Layer 2. It imports `errors`, `types`, `config`, `pydantic`, `anthropic`, `botocore` and
  the standard library.
- It is the only package that constructs SDK clients or imports `boto3`/`botocore`.
- Credentials come only from the SDK and AWS credential chains. No settings field holds
  a credential.

### `model_provider.py` (~, target 80 lines)
```python
class ModelProvider(Protocol):
    @property
    def provider_name(self) -> str: ...            # "anthropic" | "bedrock_mantle" | "bedrock_runtime"
    @property
    def price_table(self) -> PriceTable: ...
    def native_model_identifier(self, model: ModelIdentifier) -> str: ...
    @property
    def messages(self) -> AsyncMessages: ...       # the SDK client's messages resource
    def translate_provider_error(self, error: Exception) -> ModelError | None: ...
    async def __aenter__(self) -> Self: ...        # returns self; does nothing else
    async def __aexit__(self, *exception_details: object) -> None: ...   # closes the SDK client
```

### `provider_settings.py` (~)
- Keep `TimeoutSettings`, `AnthropicProviderSettings`, `BedrockProviderSettings`,
  `ProviderSettings` (the `kind` discriminated union) and `ProviderSettingsDocument{provider}`
  as landed.
- Add to both provider settings:
  `max_retries: int = Field(default=2, ge=0, le=10, description="Retries the SDK makes for rate limits, overloads and connection errors.")`.
- Add one method to `TimeoutSettings`:
  `def client_timeout(self) -> anthropic.Timeout`, which returns
  `Timeout(self.request_timeout_seconds, connect=self.connect_timeout_seconds)`. It is
  the logic moved from `client_construction_options.py`.
- Defaults are written as `Field(default=...)` / `Field(default_factory=ImmutableMapping)`
  (core.md).

### `model_pricing.py` (=)
`ModelPrice` with `cost_of(usage)`, and `PriceTable` with `price_for` and `cost_of`,
unchanged. **Delete** `PriceTable.cost_of_usage_by_model` and its test, and the table's
repeated-model check: `provider_settings.py` alone owns the unique-price rule. Costs now reach
the metrics per call, through `ModelCallCompleted.estimated_cost`.

### `anthropic_provider.py` (~, target 70 lines)
`AnthropicProvider(settings: AnthropicProviderSettings)` builds the client **in
`__init__`**:
`AsyncAnthropic(base_url=settings.base_url, timeout=settings.timeouts.client_timeout(), max_retries=settings.max_retries)`.
A `base_url` of `None` is passed as is: the SDK then resolves its own endpoint, exactly
as when the argument is omitted. The same holds for both Bedrock clients.
- `provider_name` is `"anthropic"`.
- `native_model_identifier` is the identity.
- `translate_provider_error` returns `None`. With no credential configured at all, the SDK
  raises its own `TypeError` at the first request; it stays raw, like any other wrong
  configuration.
- `__aexit__` awaits `client.close()`.
- **Delete** `_require_credentials` and every lifecycle check.

### `bedrock_provider.py` (~, target 90 lines; it picks the client class, then makes one constructor call)
`BedrockProvider(settings: BedrockProviderSettings)` builds the client in `__init__`.
- For `endpoint == "mantle"`:
  `AsyncAnthropicBedrockMantle(aws_region=..., aws_profile=..., base_url=..., timeout=..., max_retries=...)`.
- For `"runtime"`: `AsyncAnthropicBedrock(...)` with the same arguments.
- `provider_name` is `"bedrock_mantle"` or `"bedrock_runtime"`.
- `native_model_identifier` is the landed rule:
  `settings.model_identifier_overrides.get(model, settings.model_identifier_prefix + model)`.
- `translate_provider_error` delegates to
  `bedrock_errors.translate_bedrock_error(error, provider_name=self.provider_name)`.
- `__aexit__` closes the client.

### `bedrock_errors.py` (+, replaces `bedrock_credentials.py`, target 100 lines)
Move these from `bedrock_credentials.py`, with their behaviour unchanged:
`BEDROCK_CREDENTIALS_HINT`, `MISSING_CREDENTIALS_RUNTIME_MESSAGE` and
`translate_bedrock_error`. **Delete** `preflight_bedrock_credentials` and its
preflight-only branches.
- The one signature change: it becomes
  `translate_bedrock_error(error, *, provider_name: str) -> ModelAuthenticationError | None`.
- The error's details carry the provider's own name (`bedrock_mantle` or
  `bedrock_runtime`), like every other error from that provider.

### `provider_factory.py` (~)
`build_model_provider(settings: ProviderSettings) -> ModelProvider` matches on `kind`.

### `__init__.py` (~)
Re-export exactly: `ModelProvider`, `AnthropicProvider`, `BedrockProvider`,
`AnthropicProviderSettings`, `BedrockProviderSettings`, `ProviderSettings`,
`ProviderSettingsDocument`, `TimeoutSettings`, `ModelPrice`, `PriceTable` and
`build_model_provider`.

**Delete:** `client_lifecycle.py`, `client_construction_options.py`,
`provider_presets.py` and `bedrock_credentials.py`.

**Move:** `presets/anthropic.yaml` and `presets/bedrock.yaml` to
`graphs/configs/providers/` (repo files, not package data). Update their header comments:
"Pass this file with `--provider-config`". Remove `export-config` from the comments.

### Tests
Delete every file in `tests/unit/providers/` except the four rewritten here.
- `test_providers_settings.py`: keep its validator tests (the discriminator, the
  `base_url` rule, the unique price ids, the `max_retries` bounds).
- `test_providers_model_pricing.py`: keep.
- `test_providers_anthropic_provider.py`: 2 tests.
  - The client gets `base_url`, timeouts and `max_retries`, and the model id is the
    identity.
  - `async with` closes the client.
- `test_providers_bedrock_provider.py`: 3 tests.
  - mantle and runtime build the right client classes (parametrised);
  - the native id comes from the prefix, or from an override;
  - the missing-credentials `RuntimeError`, a `ClientError` and a `BotoCoreError`
    (parametrised) translate to `ModelAuthenticationError`, without the original text.
- `tests/integration/providers/test_providers_fake_server_round_trip.py`: keep. One
  `messages.create` round trip per surface against `FakeClaudeServer`. WP-L5 has already
  adapted it to the new testing API. WP-L3b changes only its provider assertions:
  - the client's `max_retries` equals the settings' value (the test sets 4, not the SDK's
    default 2, so the check proves the value is passed);
  - `provider.provider_name` equals the case's surface (the surface names are exactly
    the provider names);
  - the provider is used with `async with` and no lifecycle checks.
