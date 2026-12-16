"""The packaged provider presets, and the one way the CLIs choose their provider settings.

Contract
--------
Public names:
- ``ProviderPresetName = Literal["anthropic", "bedrock"]``.
- ``provider_preset_text(name) -> str``: the packaged preset ``presets/<name>.yaml``,
  read unchanged with ``config.read_packaged_configuration`` (the CLIs'
  ``export-config --provider NAME`` writes it to a file).
- ``load_provider_preset(name) -> ProviderSettings``: parses that text with
  ``config.parse_yaml_mapping``, validates it as a ``ProviderSettingsDocument`` with
  ``config.validate_settings`` (source description from
  ``config.describe_packaged_resource``) and returns its ``provider``.
- ``select_provider_settings(*, preset, config_path) -> ProviderSettings``: the named
  preset, or the document at ``config_path`` (``config.load_settings``); ``None`` means
  "not chosen". Exactly one must be given; otherwise it raises ``ConfigurationError``
  whose hint names ``--provider`` and ``--provider-config``. The CLIs use it.

The presets write only the required keys, so every other field keeps its model default,
including an empty price table: the library ships no price it cannot verify.

Errors: only ``ConfigurationError`` subclasses, from the config pipeline or the
selection rule above.

This module does NOT open providers (``build_model_provider`` builds them unopened).
"""

from pathlib import Path
from typing import Literal

from base_harness.config import (
    describe_packaged_resource,
    load_settings,
    parse_yaml_mapping,
    read_packaged_configuration,
    validate_settings,
)
from base_harness.errors import ConfigurationError
from base_harness.providers.provider_settings import ProviderSettings, ProviderSettingsDocument

# A classic alias, so ``typing.get_args(ProviderPresetName)`` lists the names (CLI choices).
ProviderPresetName = Literal["anthropic", "bedrock"]

PRESETS_PACKAGE = "base_harness.providers"
_SELECTION_HINT = (
    "Pass exactly one of --provider anthropic|bedrock (a packaged preset) or "
    "--provider-config PATH (a provider config file)."
)


# ---- Packaged presets ----


def _preset_resource_path(name: ProviderPresetName) -> str:
    """The resource path of a preset inside ``base_harness.providers``."""
    return f"presets/{name}.yaml"


def provider_preset_text(name: ProviderPresetName) -> str:
    """Return the packaged preset's YAML text, unchanged."""
    return read_packaged_configuration(PRESETS_PACKAGE, _preset_resource_path(name))


def load_provider_preset(name: ProviderPresetName) -> ProviderSettings:
    """Parse and validate the packaged preset; return its provider settings."""
    source_description = describe_packaged_resource(PRESETS_PACKAGE, _preset_resource_path(name))

    data = parse_yaml_mapping(provider_preset_text(name), source_description=source_description)
    document = validate_settings(
        data, ProviderSettingsDocument, source_description=source_description
    )

    return document.provider


# ---- CLI selection ----


def select_provider_settings(
    *,
    preset: ProviderPresetName | None,
    config_path: Path | None,
) -> ProviderSettings:
    """Return the chosen provider settings: a packaged preset or a config file, never both.

    Args:
        preset: A packaged preset name, or ``None`` when not chosen.
        config_path: A provider config file, or ``None`` when not chosen.

    Raises:
        ConfigurationError: Neither or both were given.
    """
    if preset is not None and config_path is not None:
        raise ConfigurationError(
            "Both a provider preset and a provider config file were given; choose one.",
            hint=_SELECTION_HINT,
        )

    if preset is not None:
        return load_provider_preset(preset)

    if config_path is not None:
        return load_settings(config_path, ProviderSettingsDocument).provider

    raise ConfigurationError("No model provider was chosen.", hint=_SELECTION_HINT)
