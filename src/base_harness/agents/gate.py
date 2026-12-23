"""The gate: the verdict model of the single verifier call, and the gate value an agent holds.

Contract
--------
Public names:
- ``GateVerdict(HarnessDataModel)``: the verifier's structured output (L10).
  - ``approved: bool``: true only if the output fully completes the task;
  - ``feedback: str``: concrete fixes when not approved; may be empty when approved.
  Its ``model_json_schema()`` is the request's ``output_config.format`` schema.
- ``Gate``: a frozen, slotted dataclass ``{settings: GateSettings, system_prompt:
  RenderedPrompt, prompt_version_labels: tuple[str, ...]}``. ``GatedReactAgent`` builds it,
  rendering ``system_prompt`` once with the reviewed agent's ``agent_name`` and
  ``description``. The labels are those of the system and the review prompt.

Invariants: the verifier is one single model call, not an agent: no tools, no loop and
no retry; run overrides never apply to it.

This module does NOT call the verifier (``gate_node.py`` does).
"""

from dataclasses import dataclass

from pydantic import Field

from base_harness.agents.agent_settings import GateSettings
from base_harness.config import HarnessDataModel
from base_harness.prompts import RenderedPrompt

# ---- Verdict ----


class GateVerdict(HarnessDataModel):
    """The verifier's verdict on a candidate output."""

    approved: bool = Field(description="True only if the output fully completes the task.")
    feedback: str = Field(
        description="Concrete fixes when not approved; may be empty when approved."
    )


# ---- Gate ----


@dataclass(frozen=True, slots=True)
class Gate:
    """A gated agent's verifier: its settings, rendered system prompt and prompt versions."""

    settings: GateSettings
    system_prompt: RenderedPrompt
    prompt_version_labels: tuple[str, ...]
