"""Unit tests for ``base_harness.config.updated_settings``.

Contract under test
-------------------
- A mapping change under a field holding a nested model changes that model field by
  field, at any depth; every other change replaces the value wholesale: scalars, lists,
  model instances and mappings (so a ``FrozenMapping`` field can shrink or be emptied).
- Unchanged fields keep their current attribute values, never a serializer's view:
  ``exclude=True`` fields, secrets, lossy custom serializers and the extras of
  ``extra="allow"`` models all survive.
- The result is a new instance of the model's own class; the original is unchanged.
- Validation runs again: field and model validators fire on the changed data, and
  unknown keys are rejected. Failures raise ``ConfigurationValidationError`` naming the
  field path and the source ``update of <ModelName>``.
"""

import pytest
from pydantic import (
    ConfigDict,
    Field,
    SecretStr,
    field_serializer,
    field_validator,
    model_validator,
)

from base_harness.config import FrozenMapping, HarnessSettings, ImmutableMapping, updated_settings
from base_harness.errors import ConfigurationValidationError


class CachingSettings(HarnessSettings):
    enabled: bool = True
    time_to_live: str = "5m"

    @field_validator("time_to_live")
    @classmethod
    def check_time_to_live(cls, value: str) -> str:
        if value not in {"5m", "1h"}:
            raise ValueError("time_to_live must be 5m or 1h")
        return value


class ModelSettings(HarnessSettings):
    region: str = "eu-west-1"
    caching: CachingSettings = CachingSettings()


class AgentSettings(HarnessSettings):
    max_model_calls: int = 10
    model: ModelSettings = ModelSettings()
    tools: tuple[str, ...] = ("calculator",)
    limits: FrozenMapping[str, int] = ImmutableMapping({"calls": 3, "tokens": 100})
    internal_note: str = Field(default="default", exclude=True)
    api_token: SecretStr = SecretStr("token-value")
    label: str = "agent"

    @field_serializer("label")
    def shout_label(self, label: str) -> str:
        return label.upper()

    @model_validator(mode="after")
    def check_limits(self) -> "AgentSettings":
        if self.limits.get("calls", 0) > self.max_model_calls:
            raise ValueError("limits.calls must not exceed max_model_calls")
        return self


class SpecialAgentSettings(AgentSettings):
    flavour: str = "special"


class OpenSettings(HarnessSettings):
    model_config = ConfigDict(frozen=True, extra="allow")

    known: int = 1


# ---- Nested models merge, everything else replaces ----


def test_nested_models_change_field_by_field_and_original_is_unchanged() -> None:
    # Non-default nested values prove that the unnamed fields are kept, not reset.
    original_model = ModelSettings(region="us-east-1", caching=CachingSettings(enabled=False))
    original = AgentSettings(model=original_model)

    updated = updated_settings(original, {"model": {"caching": {"time_to_live": "1h"}}})

    assert updated.model == ModelSettings(
        region="us-east-1", caching=CachingSettings(enabled=False, time_to_live="1h")
    )
    assert original == AgentSettings(model=original_model)


def test_mappings_replace_wholesale_so_keys_can_be_removed() -> None:
    shrunk = updated_settings(AgentSettings(), {"limits": {"calls": 5}})
    emptied = updated_settings(AgentSettings(), {"limits": {}})

    assert shrunk.limits == {"calls": 5}
    assert type(shrunk.limits) is ImmutableMapping
    assert emptied.limits == {}


def test_model_instance_replaces_the_nested_model() -> None:
    replacement = ModelSettings(region="us-east-1")

    updated = updated_settings(AgentSettings(), {"model": replacement})

    assert updated.model == replacement


def test_sequences_and_scalars_replace() -> None:
    updated = updated_settings(AgentSettings(), {"tools": ["files"], "max_model_calls": 20})

    assert updated.tools == ("files",)
    assert updated.max_model_calls == 20


# ---- Unchanged values come from attributes, not a dump ----


def test_excluded_secret_and_serialized_fields_survive() -> None:
    original = AgentSettings(
        internal_note="custom", api_token=SecretStr("real-token"), label="quiet"
    )

    updated = updated_settings(original, {"max_model_calls": 20})

    assert updated.internal_note == "custom"
    assert updated.api_token.get_secret_value() == "real-token"
    assert updated.label == "quiet"


def test_extras_of_open_models_survive() -> None:
    original = OpenSettings.model_validate({"known": 1, "extra_value": "kept"})

    updated = updated_settings(original, {"known": 2})

    assert updated.known == 2
    assert updated.model_extra == {"extra_value": "kept"}


def test_result_keeps_the_model_class() -> None:
    updated = updated_settings(SpecialAgentSettings(), {"flavour": "changed"})

    assert type(updated) is SpecialAgentSettings
    assert updated.flavour == "changed"


# ---- Validation runs again ----


def test_field_validator_fires_on_update() -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        updated_settings(AgentSettings(), {"model": {"caching": {"time_to_live": "2d"}}})

    assert caught.value.message.splitlines() == [
        "Configuration in update of AgentSettings is invalid:",
        "- model.caching.time_to_live: Value error, time_to_live must be 5m or 1h",
    ]


def test_model_validator_fires_on_update() -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        updated_settings(AgentSettings(), {"max_model_calls": 2})

    assert "- <root>: Value error, limits.calls must not exceed max_model_calls" in (
        caught.value.message
    )


@pytest.mark.parametrize(
    ("changes", "expected_path"),
    [({"surprise": 1}, "surprise"), ({"model": {"caching": {"ttl": "1h"}}}, "model.caching.ttl")],
)
def test_unknown_keys_are_rejected(changes: dict[str, object], expected_path: str) -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        updated_settings(AgentSettings(), changes)

    assert caught.value.details["field_paths"] == expected_path
