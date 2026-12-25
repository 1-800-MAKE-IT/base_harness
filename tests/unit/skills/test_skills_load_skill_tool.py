"""Unit tests for ``LoadSkillTool.invoke``.

Contract under test
-------------------
- A known skill name gives ``ToolOutcome(<the skill's body>, is_error=False)``.
- An unknown name gives ``ToolOutcome("Unknown skill '<name>'. Available: <names>.",
  is_error=True)``, the names joined by ``", "`` in the order the skills were given.
- Arguments without a ``skill_name`` give the feedback outcome.

The tool takes ``Skill`` values (the agent's selected skills), so these tests build them
directly; reading ``SKILL.md`` files is covered by ``test_skills_catalogue.py``. The
arguments are an ``ImmutableMapping``, as ``ToolCall.arguments`` always is.
"""

from langchain_core.runnables import RunnableConfig

from base_harness.skills import LoadSkillTool, Skill
from base_harness.tools import ToolOutcome
from base_harness.types import ImmutableMapping, SkillName

# Given out of alphabetical order, so the error message shows the given order is kept.
SKILLS = (
    Skill(SkillName("sql-style"), "SQLite query style.", "Name the columns."),
    Skill(SkillName("charts"), "How to draw charts.", "Use bars."),
)


# ---- Tests ----


async def test_known_skill_returns_its_body() -> None:
    tool = LoadSkillTool(SKILLS)

    outcome = await tool.invoke(ImmutableMapping({"skill_name": "charts"}), RunnableConfig())

    assert outcome == ToolOutcome("Use bars.", is_error=False)


async def test_unknown_skill_gives_an_error_listing_the_available_skills() -> None:
    tool = LoadSkillTool(SKILLS)

    outcome = await tool.invoke(ImmutableMapping({"skill_name": "maps"}), RunnableConfig())

    assert outcome == ToolOutcome(
        "Unknown skill 'maps'. Available: sql-style, charts.", is_error=True
    )


async def test_missing_arguments_give_the_feedback_outcome() -> None:
    outcome = await LoadSkillTool(SKILLS).invoke(ImmutableMapping({}), RunnableConfig())

    assert outcome.is_error
    assert "- skill_name: Field required" in outcome.content
