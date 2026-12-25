"""The Pydantic output of every agent in the sales analysis workflow.

Contract
--------
Every model is a strict, frozen ``HarnessDataModel``; its JSON schema is the agent's
``emit_output`` tool, so the field descriptions are read by the model:
- ``AnalysisPlan``: stage 1, one to five data questions;
- ``SqlFindings``: the ``sql_analyst`` subagent's answer and the queries behind it;
- ``Finding`` and ``Analysis``: stage 2, one finding per data question;
- ``Report``: stage 3, the final report.

This module does NOT choose which agent uses which model (``composition.py`` does).
"""

from pydantic import Field

from base_harness.config import HarnessDataModel


class AnalysisPlan(HarnessDataModel):
    """Stage 1: what to look up in the data."""

    questions: tuple[str, ...] = Field(
        min_length=1, max_length=5, description="Data questions that answer the user's question."
    )


class SqlFindings(HarnessDataModel):
    """The answer to one data question, with the SQL that produced it."""

    answer: str
    queries: tuple[str, ...]


class Finding(HarnessDataModel):
    """One data question and its answer."""

    question: str
    answer: str


class Analysis(HarnessDataModel):
    """Stage 2: the findings the report is written from."""

    findings: tuple[Finding, ...] = Field(min_length=1)


class Report(HarnessDataModel):
    """Stage 3: the reviewed report."""

    title: str
    summary: str
    key_points: tuple[str, ...] = Field(min_length=1)
