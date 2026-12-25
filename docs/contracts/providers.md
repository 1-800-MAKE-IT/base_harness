# Contract: `providers/`, where Claude is served

Each module's docstring states its rules in full; this page is the public API and the behaviour
other packages rely on.

- Layer 2. It imports `errors`, `types`, `config`, `pydantic`, `anthropic`, `botocore` and
  the standard library.
- It is the only package that constructs SDK clients or imports `botocore`.
- Credentials come only from the SDK and AWS credential chains. No settings field holds a
  credential.

### `model_provider.py`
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

### `provider_settings.py`
All are `HarnessSettings`. A field without a default is required.

| Settings | Fields |
|---|---|
| `TimeoutSettings` | `request_timeout_seconds = 600.0`, `connect_timeout_seconds = 10.0`; `client_timeout() -> anthropic.Timeout` |
| `AnthropicProviderSettings` | `kind: "anthropic"`, `base_url = None`, `timeouts`, `max_retries = 2`, `model_prices = ()` |
| `BedrockProviderSettings` | `kind: "bedrock"`, `aws_region`, `model_identifier_prefix`, `endpoint: "mantle" \| "runtime"`, `aws_profile = None`, `base_url = None`, `timeouts`, `max_retries = 2`, `model_identifier_overrides = {}`, `model_prices = ()` |

`ProviderSettings` is the union of the two, chosen by `kind`; `ProviderSettingsDocument{provider}`
is the shape of a provider YAML file. A `base_url` of `None` leaves the endpoint to the SDK.
Price ids are unique; `max_retries` lies between 0 and 10.

### `model_pricing.py`
- `ModelPrice`: `model_identifier`, `input_per_million`, `output_per_million`,
  `cache_write_five_minutes_per_million`, `cache_write_one_hour_per_million` and
  `cache_read_per_million`, all required; `cost_of(usage) -> float` is the one cost formula.
- `PriceTable(prices)`: `price_for(model)` and `cost_of(model, usage)`, both `None` for an
  unpriced model.
- One price per model, whatever the prompt length: Claude Haiku 5.5 costs five times more for a
  prompt over 100,000 tokens, so its cost is underestimated there.

### `anthropic_provider.py`
`AnthropicProvider(settings)` builds `AsyncAnthropic` in its constructor from `base_url`, the
timeouts and `max_retries`.
- `provider_name` is `"anthropic"`; `native_model_identifier` is the identity.
- No usable credentials raise `ModelAuthenticationError` at once, with a hint that names
  `ANTHROPIC_API_KEY`. `translate_provider_error` returns `None`.

### `bedrock_provider.py`
`BedrockProvider(settings)` builds `AsyncAnthropicBedrockMantle` (`endpoint: mantle`) or
`AsyncAnthropicBedrock` (`endpoint: runtime`) in its constructor, with the same arguments plus
`aws_region` and `aws_profile`.
- `provider_name` is `"bedrock_mantle"` or `"bedrock_runtime"`.
- `native_model_identifier` is the model's entry in `model_identifier_overrides`, else
  `model_identifier_prefix + model`.
- `translate_provider_error` turns botocore errors and the SDK's missing-credentials
  `RuntimeError` into `ModelAuthenticationError` (`bedrock_errors.py`). It never quotes their
  text; the details are `provider_name` and `failure_type`. Anything else gives `None`.

### `provider_factory.py`
`build_model_provider(settings: ProviderSettings) -> ModelProvider` matches on `kind`.

### `__init__.py`
Re-exports exactly: `ModelProvider`, `AnthropicProvider`, `BedrockProvider`,
`AnthropicProviderSettings`, `BedrockProviderSettings`, `ProviderSettings`,
`ProviderSettingsDocument`, `TimeoutSettings`, `ModelPrice`, `PriceTable` and
`build_model_provider`.

Example provider files are in `graphs/configs/providers/`.

### Tests
- `test_providers_settings.py`: the discriminator, the `base_url` rule, and one case per shared
  rule on each provider.
- `test_providers_model_pricing.py`: the cost formula and the table.
- `test_providers_anthropic_provider.py`: the client gets the settings; `async with` closes it;
  missing credentials name the variable to set.
- `test_providers_bedrock_provider.py`: the client class, region and profile per endpoint; the
  native id; credential errors translate without their text, and nothing else does.
- `tests/integration/providers/test_providers_fake_server_round_trip.py`: one `create` and one
  `stream` per surface, with the wire model id, the authorization scheme and the signed region.
