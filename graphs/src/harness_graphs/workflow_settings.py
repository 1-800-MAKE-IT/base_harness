"""``WorkflowSettings``: the workflow's one config document, and the packaged directories.

Contract
--------
Public names:
- ``WorkflowSettings(HarnessSettings)``: the runtime settings and one settings object per
  agent. The agent types are chosen in code (``composition.py``), so the settings are flat.
- ``load_workflow_settings() -> WorkflowSettings``: the packaged
  ``configs/sales_analysis.yaml``; a wrong config raises the raw error.
- ``graphs_prompt_directory()`` and ``graphs_skills_directory()``: the packaged
  ``prompts/`` and ``skills/`` directories.

The provider is not here: it is a separate file named on the command line, so the same
workflow runs on the Anthropic API or on Bedrock.
"""

import importlib.resources
from pathlib import Path

from pydantic import Field

from base_harness.agents import AgentSettings, GateSettings
from base_harness.composition import RuntimeSettings
from base_harness.config import HarnessSettings, load_packaged_settings

# ---- Settings ----


class WorkflowSettings(HarnessSettings):
    """The runtime and every agent of the sales analysis workflow."""

    runtime: RuntimeSettings = Field(
        description="Observability, logging, checkpointer and run budget."
    )
    planner: AgentSettings = Field(description="Stage 1: the planning ReactAgent.")
    analyst: AgentSettings = Field(description="Stage 2: the supervisor.")
    sql_analyst: AgentSettings = Field(description="The supervisor's ReactAgent subagent.")
    reporter: AgentSettings = Field(description="Stage 3: the gated reporter.")
    reporter_gate: GateSettings = Field(description="The reporter's single verifier call.")


def load_workflow_settings() -> WorkflowSettings:
    """Load the packaged workflow config."""
    return load_packaged_settings("harness_graphs.configs", "sales_analysis.yaml", WorkflowSettings)


# ---- Packaged directories ----


def graphs_prompt_directory() -> Path:
    """Return this package's prompts directory."""
    return Path(str(importlib.resources.files("harness_graphs") / "prompts"))


def graphs_skills_directory() -> Path:
    """Return this package's skills directory."""
    return Path(str(importlib.resources.files("harness_graphs") / "skills"))
