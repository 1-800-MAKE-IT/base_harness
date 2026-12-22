"""The ``load_skill`` tool: returns the full body of one of the agent's selected skills.

Contract
--------
Progressive disclosure: the system prompt lists only each selected skill's name and
description (the skills index); the model calls ``load_skill`` to read a skill's full
instructions when it needs them.

Public names:
- ``LoadSkillArguments(HarnessDataModel)``: ``{skill_name: str}``, the tool's input.
- ``LoadSkillTool(skills)``: an ``AgentTool`` (``tools.AgentTool``) over the agent's
  selected skills only, in the given order.
  - ``name`` is ``LOAD_SKILL_TOOL_NAME`` (``skill_catalogue.py``), the spelling the
    skills index uses.
  - ``tool_parameter`` is ``tool_parameter_for(...)`` with the description "Load the
    full instructions of one skill from the skills list in your system prompt." and the
    input schema of ``LoadSkillArguments``, built once in ``__init__``.
  - ``invoke(arguments, config) -> ToolOutcome``:
    1. ``validate_tool_arguments(arguments, LoadSkillArguments)``; feedback text
       (invalid arguments) gives ``ToolOutcome(<feedback>, is_error=True)``;
    2. an unknown name gives ``ToolOutcome("Unknown skill '<name>'. Available:
       <names>.", is_error=True)``, where ``<names>`` is the skills' names joined by
       ``", "`` in the given order;
    3. otherwise it gives ``ToolOutcome(<the skill's body>, is_error=False)``.

Invariants:
- The tool holds its skills and never changes them; the ``config`` argument of
  ``invoke`` is part of the protocol and is not used here.

This module does NOT read ``SKILL.md`` files (``skill_catalogue.py`` does) or select the
agent's skills (``agents`` does).
"""

from collections.abc import Mapping, Sequence

from anthropic.types import ToolParam
from langchain_core.runnables import RunnableConfig

from base_harness.config import HarnessDataModel
from base_harness.skills.skill_catalogue import LOAD_SKILL_TOOL_NAME, Skill
from base_harness.tools import ToolOutcome, tool_parameter_for, validate_tool_arguments
from base_harness.types import ToolName

# ---- Arguments ----


class LoadSkillArguments(HarnessDataModel):
    """The input of the ``load_skill`` tool."""

    skill_name: str


# ---- Tool ----


class LoadSkillTool:
    """The ``load_skill`` tool over the agent's selected skills (an ``AgentTool``)."""

    def __init__(self, skills: Sequence[Skill]) -> None:
        self._skills = tuple(skills)
        self._tool_parameter = tool_parameter_for(
            self.name,
            "Load the full instructions of one skill from the skills list in your system prompt.",
            LoadSkillArguments,
        )

    @property
    def name(self) -> ToolName:
        """The tool's name, ``load_skill``."""
        return LOAD_SKILL_TOOL_NAME

    @property
    def tool_parameter(self) -> ToolParam:
        """The tool's entry in the API's ``tools`` list."""
        return self._tool_parameter

    async def invoke(
        self,
        arguments: Mapping[str, object],
        config: RunnableConfig,  # noqa: ARG002
    ) -> ToolOutcome:
        """Return the named skill's body, or feedback for invalid arguments or an unknown name."""
        # ---- 1. Arguments: invalid ones go back to the model as feedback ----
        validated_arguments = validate_tool_arguments(arguments, LoadSkillArguments)

        if isinstance(validated_arguments, str):
            return ToolOutcome(validated_arguments, is_error=True)

        # ---- 2 and 3. The named skill's body, or the list of available skills ----
        requested_name = validated_arguments.skill_name

        for skill in self._skills:
            if skill.name == requested_name:
                return ToolOutcome(content=skill.body, is_error=False)

        available_names = ", ".join(skill.name for skill in self._skills)

        return ToolOutcome(
            content=f"Unknown skill '{requested_name}'. Available: {available_names}.",
            is_error=True,
        )
