"""Run-scoped overrides: per-agent (and per-gate) model, effort and call-cap overrides.

Contract
--------
Public names:
- ``OverrideTargetField = Annotated[str, AfterValidator(...)]``: an override target must
  fully match ``[a-z][a-z0-9_]{0,63}`` optionally followed by the literal ``.gate``: an
  agent name, or ``"<agent name>.gate"`` for that agent's gate verifier. Anything else
  raises ``ValueError`` (rule stated, value never echoed).
- ``gate_override_target(agent_name: AgentName) -> str``: ``f"{agent_name}.gate"``.
- ``AgentRuntimeOverrides(HarnessSettings)``: ``model_identifier`` (a neutral id checked
  by ``ModelIdentifierField``, so ``anthropic.claude-opus-5-5`` fails), ``effort``
  (``EffortLevel``) and ``max_model_calls`` (at least 1; ignored for gate targets).
  Each defaults to ``None``, meaning "no override": the agent's configured value applies.
- ``RunSettings(HarnessSettings)``: ``agent_overrides`` (a ``FrozenMapping`` from override
  target to ``AgentRuntimeOverrides``, default empty), ``default_overrides`` (applied to
  every target first; default no overrides), ``run_label`` (``None`` means unlabelled)
  and ``tags`` (default ``()``). It holds no budget: the run budget is runtime
  configuration (``RunBudgetSettings``).
  - ``overrides_for(target: str) -> AgentRuntimeOverrides``: ``default_overrides``
    combined field by field with the target's entry, whose fields win when not ``None``.
    A target without an entry gets ``default_overrides`` unchanged.

Invariants: frozen, hashable, deep-copyable and JSON round-trippable (it travels in
``RunnableConfig["configurable"]``, which LangGraph copies only shallowly).

Errors: invalid data fails validation through ``base_harness.config``.

This module does NOT apply overrides to model settings (``settings_cascade.py`` does).
"""

import re
from typing import Annotated

from pydantic import AfterValidator, Field

from base_harness.config import (
    FrozenMapping,
    HarnessSettings,
    ImmutableMapping,
    updated_settings,
)
from base_harness.types import AgentName, EffortLevel, ModelIdentifierField

# ---- Override targets ----

_OVERRIDE_TARGET_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,63}(\.gate)?")


def _check_override_target(value: str) -> str:
    """Return ``value`` when it is an agent name or ``<agent name>.gate``."""
    if _OVERRIDE_TARGET_PATTERN.fullmatch(value) is None:
        raise ValueError(
            "Invalid override target: it must be an agent name (a lowercase letter, then "
            "up to 63 lowercase letters, digits or underscores), optionally followed by "
            "'.gate' for that agent's gate verifier."
        )

    return value


OverrideTargetField = Annotated[str, AfterValidator(_check_override_target)]


def gate_override_target(agent_name: AgentName) -> str:
    """Return the override target of ``agent_name``'s gate verifier."""
    return f"{agent_name}.gate"


# ---- Overrides ----


class AgentRuntimeOverrides(HarnessSettings):
    """Run-time overrides for one target; ``None`` on a field means no override."""

    model_identifier: ModelIdentifierField | None = Field(
        default=None,
        description="Neutral model id to use instead of the configured one; None: no override.",
    )
    effort: EffortLevel | None = Field(
        default=None,
        description="Effort to use instead of the configured one; None means no override.",
    )
    max_model_calls: int | None = Field(
        default=None,
        ge=1,
        description="Model-call cap for the agent's loop (ignored for gates); None: no override.",
    )


class RunSettings(HarnessSettings):
    """Run-scoped overrides, carried in ``RunnableConfig`` to every agent of the run."""

    agent_overrides: FrozenMapping[OverrideTargetField, AgentRuntimeOverrides] = Field(
        default=ImmutableMapping(),
        description="Overrides per target (agent name or '<agent>.gate'); empty: none.",
    )
    default_overrides: AgentRuntimeOverrides = Field(
        default=AgentRuntimeOverrides(),
        description="Overrides applied to every target before its own entry; default: none.",
    )
    run_label: str | None = Field(
        default=None,
        description="A human-readable label for the run; None means unlabelled.",
    )
    tags: tuple[str, ...] = Field(default=(), description="Free-form tags for the run.")

    def overrides_for(self, target: str) -> AgentRuntimeOverrides:
        """Return ``default_overrides`` with the target's non-``None`` fields on top."""
        target_overrides = self.agent_overrides.get(target)

        if target_overrides is None:
            return self.default_overrides

        changes = {
            field_name: getattr(target_overrides, field_name)
            for field_name in type(target_overrides).model_fields
            if getattr(target_overrides, field_name) is not None
        }

        return updated_settings(self.default_overrides, changes)
