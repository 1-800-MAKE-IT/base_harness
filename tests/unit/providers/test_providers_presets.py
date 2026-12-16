"""Unit tests for the packaged provider presets and ``select_provider_settings``.

Contract under test (``providers/provider_presets.py``):
- ``provider_preset_text`` returns the packaged ``presets/<name>.yaml`` unchanged;
- ``load_provider_preset`` gives validated settings of the matching kind that price
  nothing (the presets ship empty price tables); the Bedrock preset writes the region
  and the ``anthropic.`` prefix;
- ``select_provider_settings`` returns the named preset or the document at
  ``config_path``; neither or both raise ``ConfigurationError`` whose hint names
  ``--provider`` and ``--provider-config``.
"""

from pathlib import Path

import pytest

import base_harness.providers
from base_harness.errors import ConfigurationError
from base_harness.providers import (
    AnthropicProviderSettings,
    BedrockProviderSettings,
    ProviderPresetName,
    load_provider_preset,
    provider_preset_text,
    select_provider_settings,
)

PRESETS_DIRECTORY = Path(base_harness.providers.__file__).parent / "presets"


# ---- Packaged presets ----


@pytest.mark.parametrize("name", ["anthropic", "bedrock"])
def test_preset_text_is_the_packaged_file_unchanged(name: ProviderPresetName) -> None:
    packaged_bytes = (PRESETS_DIRECTORY / f"{name}.yaml").read_bytes()

    assert provider_preset_text(name) == packaged_bytes.decode("utf-8")


@pytest.mark.parametrize(
    ("name", "settings_type"),
    [("anthropic", AnthropicProviderSettings), ("bedrock", BedrockProviderSettings)],
)
def test_each_preset_loads_validates_and_prices_nothing(
    name: ProviderPresetName, settings_type: type[object]
) -> None:
    settings = load_provider_preset(name)

    assert type(settings) is settings_type
    assert settings.model_prices == ()


def test_the_bedrock_preset_writes_region_and_prefix() -> None:
    settings = load_provider_preset("bedrock")

    assert isinstance(settings, BedrockProviderSettings)
    assert (settings.aws_region, settings.model_identifier_prefix) == ("us-east-1", "anthropic.")


# ---- CLI selection ----


def test_select_returns_the_named_preset() -> None:
    assert select_provider_settings(preset="bedrock", config_path=None) == load_provider_preset(
        "bedrock"
    )


def test_select_loads_the_config_file(tmp_path: Path) -> None:
    config_path = tmp_path / "provider.yaml"
    config_path.write_text(
        "provider:\n  kind: anthropic\n  base_url: http://127.0.0.1:1\n", encoding="utf-8"
    )

    settings = select_provider_settings(preset=None, config_path=config_path)

    assert settings == AnthropicProviderSettings(kind="anthropic", base_url="http://127.0.0.1:1")


@pytest.mark.parametrize(
    ("preset", "config_path"),
    [(None, None), ("anthropic", Path("provider.yaml"))],
    ids=["neither", "both"],
)
def test_select_requires_exactly_one_choice(
    preset: ProviderPresetName | None, config_path: Path | None
) -> None:
    with pytest.raises(ConfigurationError) as raised:
        select_provider_settings(preset=preset, config_path=config_path)

    assert raised.value.hint is not None
    assert "--provider " in raised.value.hint
    assert "--provider-config" in raised.value.hint
