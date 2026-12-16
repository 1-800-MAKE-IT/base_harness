"""``build_model_provider``: the one place that turns provider settings into a provider.

Contract
--------
Public name:
- ``build_model_provider(settings: ProviderSettings) -> ModelProvider``: a ``match`` on
  the settings' ``kind`` (through its settings class, so the type checker proves every
  kind is handled) that returns an **unopened** provider:
  - ``AnthropicProviderSettings`` gives ``AnthropicProvider``;
  - ``BedrockProviderSettings`` gives ``BedrockProvider``.
  The caller opens it with ``async with`` and owns it for the duration of that block
  (typically a composition root, which passes it to ``HarnessRuntime.open``).

Invariants:
- Nothing is opened, constructed on the network or checked for credentials here:
  construction and the credential preflight happen in the provider's ``__aenter__``.
- There is no default provider: the settings always name their ``kind``.

This module does NOT load settings (``provider_presets.select_provider_settings`` and
the config loaders do).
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
    """Return the unopened provider for ``settings``; open it with ``async with``.

    Args:
        settings: Validated provider settings (Anthropic API or Amazon Bedrock).

    Returns:
        An unopened ``AnthropicProvider`` or ``BedrockProvider``.
    """
    match settings:
        case AnthropicProviderSettings():
            return AnthropicProvider(settings)

        case BedrockProviderSettings():
            return BedrockProvider(settings)

        case _:
            assert_never(settings)
