"""Model providers: where Claude is served, how to reach it, and what it costs there.

Contract
--------
The library reaches Claude through exactly one injected ``ModelProvider``: the Anthropic
API (``AnthropicProvider``, ``AsyncAnthropic``) or Amazon Bedrock (``BedrockProvider``,
``AsyncAnthropicBedrockMantle`` or ``AsyncAnthropicBedrock``). The caller builds one
with ``build_model_provider``, opens it with ``async with`` and passes it on; the SDK
client exists only inside that block, built with ``max_retries=0``.

This package re-exports, from its modules:
- ``provider_settings.py``: ``TimeoutSettings``, ``AnthropicProviderSettings``,
  ``BedrockProviderSettings``, ``ProviderSettings`` and ``ProviderSettingsDocument``;
- ``model_pricing.py``: ``CacheTimeToLive``, ``ModelPrice`` and ``PriceTable``;
- ``model_provider.py``: ``ModelProvider``;
- ``client_construction_options.py``: ``client_construction_options`` and
  ``ClientConstructionOptions``;
- ``anthropic_provider.py``: ``AnthropicProvider``;
- ``bedrock_provider.py``: ``BedrockProvider``;
- ``provider_factory.py``: ``build_model_provider``;
- ``provider_presets.py``: ``ProviderPresetName``, ``provider_preset_text``,
  ``load_provider_preset`` and ``select_provider_settings``.
Internal modules (``client_lifecycle.py``, ``bedrock_credentials.py``) are not
re-exported.

Layer 2: this package imports only ``errors``, ``types`` and ``config`` from the
library, plus ``anthropic`` and ``boto3``/``botocore``. It is the only package that
constructs SDK clients or imports ``boto3``/``botocore``. It holds no request logic:
``models`` builds requests, retries, converts responses and enforces the run budget.
"""

from base_harness.providers.anthropic_provider import AnthropicProvider
from base_harness.providers.bedrock_provider import BedrockProvider
from base_harness.providers.client_construction_options import (
    ClientConstructionOptions,
    client_construction_options,
)
from base_harness.providers.model_pricing import CacheTimeToLive, ModelPrice, PriceTable
from base_harness.providers.model_provider import ModelProvider
from base_harness.providers.provider_factory import build_model_provider
from base_harness.providers.provider_presets import (
    ProviderPresetName,
    load_provider_preset,
    provider_preset_text,
    select_provider_settings,
)
from base_harness.providers.provider_settings import (
    AnthropicProviderSettings,
    BedrockProviderSettings,
    ProviderSettings,
    ProviderSettingsDocument,
    TimeoutSettings,
)

__all__ = [
    "AnthropicProvider",
    "AnthropicProviderSettings",
    "BedrockProvider",
    "BedrockProviderSettings",
    "CacheTimeToLive",
    "ClientConstructionOptions",
    "ModelPrice",
    "ModelProvider",
    "PriceTable",
    "ProviderPresetName",
    "ProviderSettings",
    "ProviderSettingsDocument",
    "TimeoutSettings",
    "build_model_provider",
    "client_construction_options",
    "load_provider_preset",
    "provider_preset_text",
    "select_provider_settings",
]
