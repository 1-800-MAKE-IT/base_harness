"""``build_model_provider``: the one place that turns provider settings into a provider.

Contract
--------
Public name:
- ``build_model_provider(settings: ProviderSettings) -> ModelProvider``: a ``match`` on
  the settings' ``kind`` (through its settings class, so the type checker proves every
  kind is handled):
  - ``AnthropicProviderSettings`` gives ``AnthropicProvider``;
  - ``BedrockProviderSettings`` gives ``BedrockProvider``.
  The provider builds its SDK client in its constructor. The caller uses it with
  ``async with``, which closes the client at the end of the block (typically a
  composition root).

Invariants:
- Building a provider sends no request.
- There is no default provider: the settings always name their ``kind``.

This module does NOT load settings (the config loaders do).
"""

from typing import assert_never

from base_harness.providers.anthropic_provider import AnthropicProvider
from base_harness.providers.bedrock_provider import BedrockProvider
from base_harness.providers.model_provider import ModelProvider
from base_harness.providers.provider_settings import (
    AnthropicProviderSettings,
    BedrockProviderSettings,
    ProviderSettings,
)


def build_model_provider(settings: ProviderSettings) -> ModelProvider:
    """Return the provider for ``settings``; use it with ``async with``.

    Args:
        settings: Validated provider settings (Anthropic API or Amazon Bedrock).

    Returns:
        An ``AnthropicProvider`` or ``BedrockProvider``.
    """
    match settings:
        case AnthropicProviderSettings():
            return AnthropicProvider(settings)

        case BedrockProviderSettings():
            return BedrockProvider(settings)

        case _:
            assert_never(settings)
