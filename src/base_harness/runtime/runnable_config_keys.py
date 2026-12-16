"""The keys under which a run's values live in ``RunnableConfig["configurable"]``.

Contract
--------
Public names (``Final[str]`` constants):
- ``THREAD_IDENTIFIER_KEY = "thread_id"``: LangGraph's own key; checkpoints are keyed by
  it, and it is constant for every agent in a run.
- ``RUN_SETTINGS_KEY = "base_harness_run_settings"``: the frozen ``RunSettings``. An
  object, so LangGraph never copies it into checkpoint metadata.
- ``RUN_IDENTIFIER_KEY = "base_harness_run_identifier"``: the run identifier, a string.
  LangGraph copies string values of ``configurable`` into checkpoint metadata, so it is
  persisted; it is not a secret.
- ``AGENT_PATH_KEY = "base_harness_agent_path"`` and ``INVOCATION_PATH_KEY =
  "base_harness_invocation_path"``: tuples (one entry per nested agent invocation),
  which LangGraph does not persist.

Invariants:
- Every value stored under these keys is immutable, because LangGraph gives each task
  only a shallow copy of ``configurable``.
- No secret is ever stored in ``configurable``: string, int, float and bool values are
  written to every checkpoint's metadata.

This module does NOT build or read configs (``runnable_config_builder.py`` and
``run_context.py`` do).
"""

from typing import Final

THREAD_IDENTIFIER_KEY: Final = "thread_id"
RUN_SETTINGS_KEY: Final = "base_harness_run_settings"
RUN_IDENTIFIER_KEY: Final = "base_harness_run_identifier"
AGENT_PATH_KEY: Final = "base_harness_agent_path"
INVOCATION_PATH_KEY: Final = "base_harness_invocation_path"
