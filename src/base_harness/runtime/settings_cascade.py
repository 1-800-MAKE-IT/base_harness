"""Applies run-time overrides to an agent's model settings and model-call cap.

Contract
--------
Public names:
- ``apply_agent_overrides[ModelSettingsT: BaseModel](model_settings, overrides) ->
  ModelSettingsT``: passes the non-``None`` ``model_identifier`` and ``effort`` of
  ``overrides`` to ``config.updated_settings``, so the result is re-validated (every
  field and model validator runs again; ``model_copy(update=...)`` is never used).
  With neither override set it returns ``model_settings`` itself, unchanged.
  It relies only on those two field names, so it does not import ``models``.
- ``effective_max_model_calls(configured: int, overrides) -> int``: the override's
  ``max_model_calls`` when set, otherwise ``configured``.

Inputs: ``overrides`` comes from ``RunSettings.overrides_for(target)``, read from the
run's ``RunnableConfig`` on every model call, so overrides cascade to every depth.

Errors: ``ConfigurationValidationError`` (from ``updated_settings``) when the model
settings lack one of the two fields or reject the overridden values.

Invariants: inputs are never changed; the functions are pure.

This module does NOT read configs (``run_context.py``) and does NOT decide which target
an agent or gate uses (``agents`` does, with ``gate_override_target``).
"""

from pydantic import BaseModel

from base_harness.config import updated_settings
from base_harness.runtime.run_settings import AgentRuntimeOverrides


def apply_agent_overrides[ModelSettingsT: BaseModel](
    model_settings: ModelSettingsT,
    overrides: AgentRuntimeOverrides,
) -> ModelSettingsT:
    """Return ``model_settings`` with the overridden model id and effort, re-validated.

    Raises:
        ConfigurationValidationError: The overridden settings are invalid.
    """
    changes: dict[str, object] = {}

    if overrides.model_identifier is not None:
        changes["model_identifier"] = overrides.model_identifier

    if overrides.effort is not None:
        changes["effort"] = overrides.effort

    if not changes:
        return model_settings

    return updated_settings(model_settings, changes)


def effective_max_model_calls(configured: int, overrides: AgentRuntimeOverrides) -> int:
    """Return the overridden model-call cap, or ``configured`` when there is none."""
    if overrides.max_model_calls is None:
        return configured

    return overrides.max_model_calls
