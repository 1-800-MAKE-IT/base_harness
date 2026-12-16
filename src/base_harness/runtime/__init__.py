"""Runtime: run settings, the run budget settings, ``RunContext`` and the RunnableConfig cascade.

Contract
--------
This package re-exports, from its modules:
- ``run_budget_settings.py``: ``RunBudgetSettings``.
- ``run_settings.py``: ``AgentRuntimeOverrides``, ``RunSettings``,
  ``OverrideTargetField`` and ``gate_override_target``.
- ``run_context.py``: ``RunContext`` and ``read_run_context``.
- ``runnable_config_keys.py``: ``THREAD_IDENTIFIER_KEY``, ``RUN_SETTINGS_KEY``,
  ``RUN_IDENTIFIER_KEY``, ``AGENT_PATH_KEY`` and ``INVOCATION_PATH_KEY``.
- ``runnable_config_builder.py``: ``build_root_runnable_config``,
  ``derive_child_runnable_config`` and ``assert_same_thread``.
- ``settings_cascade.py``: ``apply_agent_overrides`` and ``effective_max_model_calls``.

Invariants (enforced by these modules):
- ``thread_id`` is identical for every agent in a run, at any depth.
- No code mutates a ``RunnableConfig``: children get fresh dicts.
- Everything placed in ``configurable`` is immutable and holds no secret.

Layering: layer 2. It imports ``errors``, ``types``, ``config``, ``langchain_core``'s
``RunnableConfig`` type and, from ``observability``, ``EventScope`` only.

This package does NOT invoke graphs or enforce the run budget (``models`` does).
"""

from base_harness.runtime.run_budget_settings import RunBudgetSettings
from base_harness.runtime.run_context import RunContext, read_run_context
from base_harness.runtime.run_settings import (
    AgentRuntimeOverrides,
    OverrideTargetField,
    RunSettings,
    gate_override_target,
)
from base_harness.runtime.runnable_config_builder import (
    assert_same_thread,
    build_root_runnable_config,
    derive_child_runnable_config,
)
from base_harness.runtime.runnable_config_keys import (
    AGENT_PATH_KEY,
    INVOCATION_PATH_KEY,
    RUN_IDENTIFIER_KEY,
    RUN_SETTINGS_KEY,
    THREAD_IDENTIFIER_KEY,
)
from base_harness.runtime.settings_cascade import (
    apply_agent_overrides,
    effective_max_model_calls,
)

__all__ = [
    "AGENT_PATH_KEY",
    "INVOCATION_PATH_KEY",
    "RUN_IDENTIFIER_KEY",
    "RUN_SETTINGS_KEY",
    "THREAD_IDENTIFIER_KEY",
    "AgentRuntimeOverrides",
    "OverrideTargetField",
    "RunBudgetSettings",
    "RunContext",
    "RunSettings",
    "apply_agent_overrides",
    "assert_same_thread",
    "build_root_runnable_config",
    "derive_child_runnable_config",
    "effective_max_model_calls",
    "gate_override_target",
    "read_run_context",
]
