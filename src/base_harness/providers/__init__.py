"""Model providers: where Claude is served, how to reach it, and what it costs there.

Contract
--------
The library reaches Claude through exactly one injected ``ModelProvider``: the Anthropic
API (``AnthropicProvider``, ``AsyncAnthropic``) or Amazon Bedrock (``BedrockProvider``,
``AsyncAnthropicBedrockMantle`` or ``AsyncAnthropicBedrock``). The caller builds one
with ``build_model_provider`` and uses it with ``async with``. The SDK client is built
in the provider's constructor, with the settings' timeouts and ``max_retries`` (the SDK
does the retries), and is closed when the block ends.

This package re-exports, from its modules:
- ``provider_settings.py``: ``TimeoutSettings``, ``AnthropicProviderSettings``,
  ``BedrockProviderSettings``, ``ProviderSettings`` and ``ProviderSettingsDocument``;
- ``model_pricing.py``: ``ModelPrice`` and ``PriceTable``;
- ``model_provider.py``: ``ModelProvider``;
- ``anthropic_provider.py``: ``AnthropicProvider``;
- ``bedrock_provider.py``: ``BedrockProvider``;
- ``provider_factory.py``: ``build_model_provider``.
The internal module ``bedrock_errors.py`` is not re-exported.

Layer 2: this package imports only ``errors``, ``types`` and ``config`` from the
library, plus ``anthropic``, ``botocore`` and ``pydantic``. It is the only package that
constructs SDK clients or imports ``boto3``/``botocore``. Credentials come only from the
SDK and AWS credential chains; no settings field holds one. It holds no request logic:
``models`` builds requests, converts responses and enforces the run budget.
"""

from base_harness.providers.anthropic_provider import AnthropicProvider
from base_harness.providers.bedrock_provider import BedrockProvider
from base_harness.providers.model_pricing import ModelPrice, PriceTable
from base_harness.providers.model_provider import ModelProvider
from base_harness.providers.provider_factory import build_model_provider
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
    "ModelPrice",
    "ModelProvider",
    "PriceTable",
    "ProviderSettings",
    "ProviderSettingsDocument",
    "TimeoutSettings",
    "build_model_provider",
]
