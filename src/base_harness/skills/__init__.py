"""Skills: Claude-Code-style ``SKILL.md`` instructions, listed in the prompt and loaded on demand.

Contract
--------
The brief's rule: a skill is ``<skills_directory>/<skill-name>/SKILL.md``, YAML
frontmatter (``name``, ``description``) then a Markdown body. An agent selects skills by
name in its YAML; its system prompt lists the selected skills (the skills index), and the
``load_skill`` tool returns a skill's full body on demand, so long instructions stay out
of the prompt until needed. Loading is load-and-crash (L3): a malformed file raises.

This package re-exports exactly, from its modules:
- ``skill_catalogue.py``: ``SKILL_FILE_NAME``, ``SkillMetadata``, ``Skill``,
  ``load_skill_catalogue`` and ``skills_index_text``.
- ``load_skill_tool.py``: ``LoadSkillArguments`` and ``LoadSkillTool``.

Layering: layer 4. It imports ``tools``, ``config``, ``errors`` and ``types``, plus
``pydantic`` and, for the ``AgentTool`` signature, ``anthropic.types`` (``ToolParam``)
and ``langchain_core`` (``RunnableConfig``).

This package does NOT select an agent's skills or render the system prompt (``agents``
does both).
"""

from base_harness.skills.load_skill_tool import LoadSkillArguments, LoadSkillTool
from base_harness.skills.skill_catalogue import (
    SKILL_FILE_NAME,
    Skill,
    SkillMetadata,
    load_skill_catalogue,
    skills_index_text,
)

__all__ = [
    "SKILL_FILE_NAME",
    "LoadSkillArguments",
    "LoadSkillTool",
    "Skill",
    "SkillMetadata",
    "load_skill_catalogue",
    "skills_index_text",
]
