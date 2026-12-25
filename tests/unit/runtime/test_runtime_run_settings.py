"""Unit tests for ``RunSettings.overrides_for``.

Contract under test
-------------------
- ``overrides_for(agent_name)`` starts from ``default_overrides``, and each non-``None``
  field of the agent's own entry wins, field by field.
- A name without an entry gets ``default_overrides`` unchanged.

Validation of the individual fields is Pydantic's own and is not retested here.
"""

from base_harness.runtime import AgentRuntimeOverrides, RunSettings
from base_harness.types import AgentName, EffortLevel

SETTINGS = RunSettings(
    agent_overrides={"analyst": AgentRuntimeOverrides(effort=EffortLevel.HIGH)},
    default_overrides=AgentRuntimeOverrides(
        model_identifier="claude-opus-5-5", effort=EffortLevel.LOW, max_model_calls=5
    ),
)


def test_agent_entry_wins_field_by_field_over_the_defaults() -> None:
    assert SETTINGS.overrides_for(AgentName("analyst")) == AgentRuntimeOverrides(
        model_identifier="claude-opus-5-5", effort=EffortLevel.HIGH, max_model_calls=5
    )


def test_unknown_name_gets_the_defaults() -> None:
    assert SETTINGS.overrides_for(AgentName("reporter")) == SETTINGS.default_overrides
