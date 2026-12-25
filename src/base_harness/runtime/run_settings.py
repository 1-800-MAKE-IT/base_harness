"""Run-scoped overrides: a per-agent model, effort and call cap, chosen for one run.

Contract
--------
Public names:
- ``AgentRuntimeOverrides(HarnessSettings)``: three optional fields, each ``None`` by
  default, where ``None`` means "use the agent's configured value":
  - ``model_identifier`` (a neutral id checked by ``ModelIdentifierField``);
  - ``effort`` (an ``EffortLevel``);
  - ``max_model_calls`` (at least 1).
- ``RunSettings(HarnessSettings)``: the overrides of one run.
  - ``agent_overrides``: a ``FrozenMapping`` from agent name to
    ``AgentRuntimeOverrides`` (default empty).
  - ``default_overrides``: applied to every agent before its own entry (default: no
    overrides).
  - ``run_label``: ``None`` means the run is unlabelled.
  - ``tags``: free-form run tags (default ``()``), shown on the root agent's trace line.
  - ``overrides_for(agent_name) -> AgentRuntimeOverrides``: ``default_overrides``, with
    each non-``None`` field of the agent's entry on top (``model_copy(update=...)`` with
    those fields). A name without an entry gets ``default_overrides`` unchanged.

Inputs and outputs: a composition root builds or loads one ``RunSettings`` per run and
passes it to ``build_root_runnable_config``; every agent of the run reads it back from
its ``RunContext``.

Errors: invalid data fails Pydantic validation (a model id that is not neutral, a call
cap below 1, an agent name that breaks the naming rule, an unknown key).

Invariants: frozen and hashable. ``model_copy`` is safe in ``overrides_for`` because
every value it copies was already validated on another ``AgentRuntimeOverrides``.

This module does NOT apply overrides to model settings (the agents do) and holds no run
budget (``RunBudgetSettings`` does). The gate verifier takes no run overrides: it uses
its own ``GateSettings.model``.
"""

from pydantic import Field

from base_harness.config import FrozenMapping, HarnessSettings, ImmutableMapping
from base_harness.types import AgentName, AgentNameField, EffortLevel, ModelIdentifierField

# ---- Overrides of one agent ----


class AgentRuntimeOverrides(HarnessSettings):
    """Run-time overrides for one agent; ``None`` on a field means no override."""

    model_identifier: ModelIdentifierField | None = Field(
        default=None,
        description="None: the agent's configured model.",
    )
    effort: EffortLevel | None = Field(
        default=None,
        description="None: the agent's configured effort.",
    )
    max_model_calls: int | None = Field(
        default=None,
        ge=1,
        description="None: the agent's configured cap.",
    )


# ---- Overrides of one run ----


class RunSettings(HarnessSettings):
    """Run-scoped overrides, carried in the ``RunContext`` to every agent of the run."""

    agent_overrides: FrozenMapping[AgentNameField, AgentRuntimeOverrides] = Field(
        default_factory=ImmutableMapping,
        description="Per-agent overrides, by agent name.",
    )
    default_overrides: AgentRuntimeOverrides = Field(
        default_factory=AgentRuntimeOverrides,
        description="Applied to every agent before its own entry.",
    )
    run_label: str | None = Field(
        default=None,
        description="None: the run is unlabelled.",
    )
    tags: tuple[str, ...] = Field(
        default=(),
        description="Free-form run tags, shown on the root agent's trace line.",
    )

    def overrides_for(self, agent_name: AgentName) -> AgentRuntimeOverrides:
        """Return ``default_overrides`` with the agent's non-``None`` fields on top."""
        agent_entry = self.agent_overrides.get(agent_name)

        if agent_entry is None:
            return self.default_overrides

        winning_fields = agent_entry.model_dump(exclude_none=True)

        return self.default_overrides.model_copy(update=winning_fields)
