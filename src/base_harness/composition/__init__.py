"""Composition: the reusable root that wires settings into a running harness.

Contract
--------
Re-exports, from its modules:
- ``RuntimeSettings`` (``runtime_settings.py``): what an application configures once per
  process: observability, logging, the checkpointer and the run budget.
- ``Harness`` and ``open_harness`` (``harness.py``): the opened resources and the async
  context manager that builds and closes them.

Layer 6, the top of the library: it imports the lower packages and nothing in
``base_harness`` imports it. Applications construct their own agents from
``Harness.agent_dependencies``; this package builds no agent and no workflow.
"""

from base_harness.composition.harness import Harness, open_harness
from base_harness.composition.runtime_settings import RuntimeSettings

__all__ = ["Harness", "RuntimeSettings", "open_harness"]
