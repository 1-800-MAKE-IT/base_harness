# Contracts: `providers/`, where Claude is served (WP3)

`providers/` answers three questions: where Claude is served, how to reach it, and what
it costs there. It holds no request logic: `models/` builds requests, retries, converts
responses and enforces the run budget for every provider alike.

- The library talks to Claude through exactly one of two providers, chosen by
  dependency injection: the **Anthropic API** (`AsyncAnthropic`) or **Amazon Bedrock**
  (`AsyncAnthropicBedrockMantle` or `AsyncAnthropicBedrock`). Never OpenAI.
- `ModelProvider` is the public injection point. The caller opens one provider and
  passes it to `HarnessRuntime.open` (agents.md). Inside the library only `models` and
  `composition` import `providers`; the composition roots, CLIs and eval targets of the
  workspace members (`harness_graphs`, `harness_evals`) may import it too. Below the
  composition roots, no layer above `models` sees a provider: agents, tools and
  workflows see only `ModelClient`.
- It is layer 2. It imports `errors`, `types`, `config`, `anthropic` and
  `boto3`/`botocore`, and nothing else from the library (not `observability`, not
  `runtime`). It is the only package that constructs SDK clients or imports `boto3` or
  `botocore`.
- `anthropic[bedrock]` is a mandatory dependency, so there is one install path and no
  lazy-import branch for Bedrock.

## The seam

The three SDK clients expose `.messages` as the same public class,
`anthropic.resources.messages.AsyncMessages`, and accept identical `max_retries` and
`timeout` options. The providers differ in exactly four places, and each is a member of
`ModelProvider`:
- client construction and credential resolution (`__aenter__`);
- the wire model identifier (`native_model_identifier`);
- provider-specific exceptions (`translate_provider_error`);
- prices (`price_table`).

Streaming is not a difference: the SDK streams on every surface, bedrock-runtime
included (AWS eventstream through `invoke-with-response-stream`).

**Model identifiers.** Everything outside `providers/` uses **neutral** model
identifiers such as `claude-opus-5-5` (`types.ModelIdentifierField`, core.md). A provider
maps a neutral id to its wire id only when a request is built
(`models.build_request_parameters`). Responses are attributed to the neutral id that was
requested, never to the wire value.

## Files

| File | Contract |
|---|---|
| `provider_settings.py` | `TimeoutSettings(HarnessSettings){request_timeout_seconds: float = 600.0, connect_timeout_seconds: float = 10.0}` (both `> 0`; these model fields are the only definition of the timeouts). `AnthropicProviderSettings`, `BedrockProviderSettings`, the `ProviderSettings` union and `ProviderSettingsDocument`, described below the table. |
| `model_pricing.py` | `ModelPrice(HarnessSettings){model_identifier: ModelIdentifierField, input_per_million, output_per_million, cache_write_per_million, cache_read_per_million}` (floats `>= 0`, USD per million tokens) with `cost_of(usage: TokenUsage) -> float`, **the one cost formula**: input, output, cache-write and cache-read tokens, each times its price. `PriceTable(prices: Sequence[ModelPrice])`: the ids must be unique (`ConfigurationError` naming the duplicate). `price_for(model: ModelIdentifier) -> ModelPrice \| None`; `cost_of(model, usage) -> float \| None` (`None` when the model is unpriced); `cost_of_usage_by_model(usage_by_model: Mapping[ModelIdentifier, TokenUsage]) -> float \| None` (`None` when any used model is unpriced). |
| `model_provider.py` | `class ModelProvider(Protocol)`, described below the table. |
| `sdk_client_options.py` | `sdk_client_options(timeouts: TimeoutSettings, *, base_url: str \| None) -> dict[str, object]`. The result always contains `max_retries=0` and `timeout=anthropic.Timeout(request_timeout_seconds, connect=connect_timeout_seconds)`, plus `base_url` when it is not `None`. Both built-in providers construct their SDK clients only through it. |
| `anthropic_provider.py` | `class AnthropicProvider(settings: AnthropicProviderSettings)`, `provider_name = "anthropic"`. Behaviour below the table. |
| `bedrock_provider.py` | `class BedrockProvider(settings: BedrockProviderSettings)`, `provider_name = "bedrock"`. Behaviour below the table. |
| `provider_factory.py` | `build_model_provider(settings: ProviderSettings) -> ModelProvider`: a `match` on `kind` that returns an **unopened** provider. The caller opens it with `async with`. |
| `provider_presets.py` | `ProviderPresetName = Literal["anthropic", "bedrock"]`. `provider_preset_text(name: ProviderPresetName) -> str`: the packaged preset `presets/<name>.yaml`, read unchanged with `config.read_packaged_configuration` (the CLIs' `export-config --provider NAME` writes it to a file). `load_provider_preset(name: ProviderPresetName) -> ProviderSettings` parses that text with `config.parse_yaml_mapping`, validates it as a `ProviderSettingsDocument` with `config.validate_settings` (source description from `describe_packaged_resource`) and returns its `provider`. `select_provider_settings(*, preset: ProviderPresetName \| None, config_path: Path \| None) -> ProviderSettings` returns the named preset, or the document at `config_path` (`config.load_settings`); `None` means "not chosen". Exactly one must be given; otherwise it raises `ConfigurationError` whose hint names `--provider` and `--provider-config`. The CLIs use it (graphs.md, evals.md). |
| `presets/anthropic.yaml`, `presets/bedrock.yaml` | The packaged presets, each a `ProviderSettingsDocument` that writes only the required keys: `anthropic.yaml` is `provider: {kind: anthropic}`; `bedrock.yaml` writes `kind: bedrock`, `aws_region: us-east-1` and `model_identifier_prefix: "anthropic."`. Neither writes `model_prices`, so both have the model default, an empty price table: the library ships no price it cannot verify. A user who needs prices (for a cost cap or a cost report), another region, a cross-region inference profile (`global.anthropic.`) or the runtime endpoint exports a preset with `export-config --provider NAME`, edits it, and passes it with `--provider-config PATH` (shape below the table). |
| `__init__.py` | Re-exports every public name above. |

**Prices.** A provider config file carries its prices in the YAML shape below, copied from
the provider's own pricing page (Anthropic pricing for `anthropic`, Amazon Bedrock pricing
for `bedrock`, which sets its prices separately), with a `# source, date` comment:

```yaml
provider:
  kind: bedrock
  aws_region: us-east-1
  model_identifier_prefix: "anthropic."
  model_prices:
    # source: <provider pricing page URL>, <date checked>
    - model_identifier: claude-opus-5-5
      input_per_million: <USD>
      output_per_million: <USD>
      cache_write_per_million: <USD>
      cache_read_per_million: <USD>
```

An unpriced model stays unpriced: `cost_of` returns `None`, the CLIs print "unpriced",
and a `max_estimated_cost` cap raises `ConfigurationError` naming the model (models.md).
The default of `HarnessRuntimeSettings.run_budget` (agents.md) caps model calls only, so
it never needs prices.

**Settings models** (`provider_settings.py`). All are `HarnessSettings`, and **none has a
credential field**: credentials are secrets, not configuration, and come only from the
SDK and AWS credential chains. Each default below is defined only here, as
`Field(default=..., description=...)` (core.md).
- `AnthropicProviderSettings`:
  - `kind: Literal["anthropic"]`: **required**;
  - `base_url: str | None = None`: `None` means the provider's official endpoint;
  - `timeouts: TimeoutSettings = TimeoutSettings()`;
  - `model_prices: tuple[ModelPrice, ...] = ()`: empty means every model is unpriced
    (unique ids; the validator raises `ValueError` stating the rule).
- `BedrockProviderSettings`:
  - `kind: Literal["bedrock"]`: **required**;
  - `aws_region: str`: **required** and non-empty; there is no fallback to the
    `AWS_REGION` variable;
  - `model_identifier_prefix: str`: **required** (for example `anthropic.` or
    `global.anthropic.`);
  - `endpoint: Literal["mantle", "runtime"] = "mantle"`;
  - `aws_profile: str | None = None`: `None` means the default AWS credential chain;
  - `base_url: str | None = None`: `None` means the official Bedrock endpoint for
    `aws_region`;
  - `timeouts: TimeoutSettings = TimeoutSettings()`;
  - `model_identifier_overrides: FrozenMapping[ModelIdentifierField, str] = ImmutableMapping()`:
    a neutral id mapped to a native id, an inference profile id or an ARN (non-empty
    values); a model without an entry uses `model_identifier_prefix`;
  - `model_prices: tuple[ModelPrice, ...] = ()`: empty means every model is unpriced
    (unique ids).
- `ProviderSettings = Annotated[AnthropicProviderSettings | BedrockProviderSettings, Field(discriminator="kind")]`.
- `ProviderSettingsDocument(HarnessSettings){provider: ProviderSettings}`: the YAML
  document shape (`provider: {kind: ..., ...}`), always loaded through the config
  loaders.

**`ModelProvider`** (`model_provider.py`), a `Protocol`. Members:
- `provider_name: str`: a short lowercase name used in events, traces and error details
  (`anthropic`, `bedrock`).
- `price_table: PriceTable`: built from the settings' `model_prices`.
- `native_model_identifier(model: ModelIdentifier) -> str`: the wire model id for a
  neutral id. Pure.
- `messages() -> AsyncMessages`: the SDK resource for the current request.
- `translate_provider_error(error: Exception) -> ModelError | None`.
- `async __aenter__() -> Self` and `async __aexit__(...)`.

The contract every implementation keeps:
- **Lifecycle.** The SDK client exists only inside the provider's `async with` scope. It
  is created in `__aenter__`, in the running event loop, which the provider records, and
  closed in `__aexit__`. A provider is opened at most once; closed is terminal.
- **`messages()`** is synchronous, so there is no first-call race. It raises
  `ConfigurationError` (not retryable) when the provider has not been opened, has been
  closed, or is called from a different event loop than the one that opened it.
- **No SDK retries.** The SDK client **must** be built with `max_retries=0`:
  `ClaudeModelClient` owns retries, so every attempt reaches the run budget and the
  `ModelCallRetried` events. The built-in providers guarantee this through
  `sdk_client_options`.
- **`translate_provider_error`** handles only non-SDK exceptions that the provider's own
  machinery raises (for example botocore credential errors). `None` means "not mine".
  It takes `Exception`, never `BaseException`, so cancellation is never offered for
  translation.
- **Hints.** Credential problems are detected by the provider and raised with a
  provider-specific hint. Server-side 401, 403 and 404 responses are translated by
  `models` with neutral hints, and every model error carries `provider_name` in its
  details.

**`AnthropicProvider`.**
- `__aenter__` builds `AsyncAnthropic(**sdk_client_options(settings.timeouts, base_url=settings.base_url))`.
  The SDK resolves credentials at construction (an API key, an auth token, a profile or
  federation); our code never reads or handles a key.
- Right after construction it checks credentials: when `client.api_key`,
  `client.auth_token` and `client.credentials` are all `None`, it raises
  `ModelAuthenticationError` (hint: set `ANTHROPIC_API_KEY` or run `ant auth login`).
- A construction `CredentialsError` (for example a bad `ANTHROPIC_PROFILE`) becomes
  `ModelAuthenticationError`; a construction `ValueError` becomes `ConfigurationError`.
- `native_model_identifier` is the identity.
- `translate_provider_error` always returns `None`.

**`BedrockProvider`.**
- `__aenter__` builds `AsyncAnthropicBedrockMantle` (`endpoint: mantle`) or
  `AsyncAnthropicBedrock` (`endpoint: runtime`) through `sdk_client_options`, always
  passing `aws_region`, and passing `aws_profile` only when it is not `None`.
- It then runs a **credential preflight** that mirrors the SDK's own choice of
  authentication (verified against the installed SDK source). The SDK uses a bearer key
  instead of SigV4 when one is set: on Mantle `AWS_BEARER_TOKEN_BEDROCK` or
  `ANTHROPIC_AWS_API_KEY`, on runtime `AWS_BEARER_TOKEN_BEDROCK`. With a bearer key the
  preflight is skipped. On runtime, a bearer key together with `aws_profile` makes the
  client raise `ValueError`, which becomes `ConfigurationError`. When the SDK would sign
  with SigV4, a fresh `boto3.Session(profile_name=aws_profile, region_name=aws_region).get_credentials()`
  must not be `None`. Otherwise, or when the session raises a `BotoCoreError` such as
  `ProfileNotFound`, it raises `ModelAuthenticationError` (hint: configure the AWS
  credential chain or the profile). The preflight never uses the SDK's process-cached
  session.
- A construction `AnthropicError` or `ValueError` becomes `ConfigurationError`, for
  example only one of the two AWS keys.
- `native_model_identifier(model)`: the override for `model` when present, else
  `model_identifier_prefix + model`.
- `translate_provider_error` maps to `ModelAuthenticationError`:
  - a botocore `BotoCoreError` raised while signing (credential resolution);
  - the SDK's `RuntimeError("Could not resolve AWS credentials from session")`,
    identified by its exact type and message. Every other `RuntimeError` returns
    `None`, so real bugs still propagate.

## Tests

**Unit tests:**
- settings: `kind` required; the Bedrock `aws_region` and prefix required (no
  `AWS_REGION` fallback); override keys and price ids checked by the neutral-id
  allow-list; duplicate price ids rejected; timeouts `> 0`; no credential fields; the
  `provider:` document shape; both packaged presets load, validate and price nothing;
- `select_provider_settings`: preset, config file, neither and both;
  `provider_preset_text` returns the packaged file unchanged;
- `PriceTable`: the cost formula, unique ids, `price_for`, `None` for an unpriced model
  in `cost_of` and `cost_of_usage_by_model`;
- `sdk_client_options`: `max_retries=0` and the timeout always present; `base_url`
  omitted when `None`;
- lifecycle, for both providers: `messages()` before opening, after closing and from
  another event loop raises `ConfigurationError`; a second open raises; the SDK client is
  closed on exit;
- `AnthropicProvider`: no credentials (key removed, the empty config directory of the
  test safety net) raises `ModelAuthenticationError` on open; a bad `ANTHROPIC_PROFILE`
  raises `ModelAuthenticationError`; the identity id mapping;
- `BedrockProvider`: the preflight with a fresh `boto3.Session` and no credentials raises
  `ModelAuthenticationError`; a bearer key skips the preflight; on runtime a bearer key
  with `aws_profile` raises `ConfigurationError`; the prefix and override mapping; `translate_provider_error` for a `BotoCoreError`, the
  exact SDK `RuntimeError`, and an unrelated `RuntimeError` (`None`). No test relies on
  the SDK's cached boto3 session.

**Integration tests**, against `FakeClaudeServer` inside the test safety net
(testing.md): each provider is opened against the matching surfaces (`anthropic`,
`bedrock_mantle`, `bedrock_runtime`) with `base_url=server.base_url_for(surface)`, sends
one `create`, and the journal shows the native model id on the wire and the expected
authorization scheme.
