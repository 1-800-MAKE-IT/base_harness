"""``EvalSuiteSettings``: one eval suite file, with its golden dataset, judge and threshold.

Contract
--------
Public names:
- ``GoldenCase(HarnessSettings)``: a stable ``case_id``, the ``question`` given to the
  workflow and the ``expected_facts`` a correct report must state.
- ``EvalSuiteSettings(HarnessSettings)``: the ``cases``, the ``judge`` agent's settings and
  the ``pass_threshold`` (the lowest passing score, default 4).

Inputs and outputs: a suite is one YAML file named on the command line and loaded with
``base_harness.config.load_settings``; a wrong file raises the raw error. The dataset is
inline, because one file is one model.

This module does NOT run or judge anything (``runner.py`` and ``judge.py`` do).
"""

from pydantic import Field

from base_harness.agents import AgentSettings
from base_harness.config import HarnessSettings


class GoldenCase(HarnessSettings):
    """One question and the facts its report must state."""

    case_id: str = Field(pattern=r"^[a-z0-9_]{1,64}$", description="Stable case id.")
    question: str = Field(min_length=1, description="The question given to the workflow.")
    expected_facts: tuple[str, ...] = Field(
        min_length=1, description="Facts a correct report must state."
    )


class EvalSuiteSettings(HarnessSettings):
    """The golden dataset, the judge and the pass mark."""

    cases: tuple[GoldenCase, ...] = Field(min_length=1, description="The golden dataset, inline.")
    judge: AgentSettings = Field(description="The judge agent.")
    pass_threshold: int = Field(default=4, ge=1, le=5, description="Lowest passing score.")
