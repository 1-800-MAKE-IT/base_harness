"""``AgentResult``: what one agent invocation returns, its validated output first.

Contract
--------
Public name:
- ``AgentResult[OutputT: BaseModel]``: a frozen, slotted dataclass with
  - ``agent_name: AgentName``: the agent that produced it;
  - ``output: OutputT``: the output validated by the agent's ``output_model``;
  - ``output_json: dict[str, object]``: the same output as plain JSON (what a workflow
    stores and a delegation returns);
  - ``usage: TokenUsage``: this invocation's own model calls only (per-run totals are in
    ``MetricsRegistry``);
  - ``model_call_count: int``: this invocation's model calls (the gate's call excluded);
  - ``prompt_version_labels: tuple[str, ...]``: the versions of the agent's system prompt
    and, for a gated agent, of its gate's two prompts;
  - ``git_commit: str | None``: the application's commit, ``None`` when unknown.

Invariants: an immutable value with no behaviour.

This module does NOT run agents (``agent_loop.py`` builds results).
"""

from dataclasses import dataclass

from pydantic import BaseModel

from base_harness.types import AgentName, TokenUsage

# ---- Result ----


@dataclass(frozen=True, slots=True)
class AgentResult[OutputT: BaseModel]:
    """The validated output of one agent invocation, with what it used and what made it."""

    agent_name: AgentName
    output: OutputT
    output_json: dict[str, object]
    usage: TokenUsage
    model_call_count: int
    prompt_version_labels: tuple[str, ...]
    git_commit: str | None
