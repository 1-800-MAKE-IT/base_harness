"""The skills catalogue: ``SKILL.md`` files loaded from a skills directory, and the skills index.

Contract
--------
A skill is ``<skills_directory>/<skill-name>/SKILL.md``: YAML frontmatter between
``---`` lines (``name`` and ``description``), then a Markdown body. An agent selects
skills by name; its system prompt lists them (the skills index), and the ``load_skill``
tool returns a skill's body on demand.

Public names:
- ``SKILL_FILE_NAME``: ``"SKILL.md"``.
- ``LOAD_SKILL_TOOL_NAME``: ``ToolName("load_skill")``, the one spelling of the tool's
  name; the index text and ``LoadSkillTool`` both use it.
- ``SkillMetadata(HarnessSettings)``: the frontmatter, ``{name, description}``. ``name``
  fully matches ``[a-z][a-z0-9-]{0,63}`` and must equal the skill's directory name;
  ``description`` is one non-empty line, shown in the skills index.
- ``Skill``: a frozen, slotted dataclass ``{name: SkillName, description: str, body: str}``.
- ``load_skill_catalogue(directory) -> Mapping[SkillName, Skill]``: goes through
  ``sorted(directory.iterdir())``, takes each subdirectory that contains ``SKILL.md``,
  ignores every other entry, and returns an ``ImmutableMapping`` keyed by ``SkillName``.
  For each file:
  - the text is ``path.read_text(encoding="utf-8-sig")``: a leading BOM (which
    PowerShell 5.1 writes) is dropped, and text mode already turns CRLF line endings
    into LF, so no code here normalises either;
  - it must start with a ``---`` line and contain a later, newline-terminated ``---``
    line (the frontmatter lies between them), otherwise ``SkillFormatError``;
  - the frontmatter is validated with ``validate_yaml_text(frontmatter, SkillMetadata)``;
  - ``metadata.name`` must equal the directory name, otherwise ``SkillFormatError``;
  - the body is the text after the closing line, stripped.
- ``skills_index_text(skills) -> str``: ``""`` for no skills, otherwise
  the line ``Skills you can load with the <LOAD_SKILL_TOOL_NAME> tool:`` followed by one
  ``- <name>: <description>`` line per skill, in the given order (no final newline).

Errors (load-and-crash, L3): a missing directory raises a raw ``FileNotFoundError`` and
``validate_yaml_text`` errors propagate raw, with a note that names the file;
``SkillFormatError`` has ``details={"path"}``.

This module does NOT select skills for an agent (``agents`` does) or serve skill bodies
to the model (``load_skill_tool.py`` does).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import Field

from base_harness.config import HarnessSettings, validate_yaml_text
from base_harness.errors import SkillFormatError
from base_harness.types import ImmutableMapping, SkillName, ToolName

SKILL_FILE_NAME: Final = "SKILL.md"
LOAD_SKILL_TOOL_NAME: Final = ToolName("load_skill")

# ---- Frontmatter and skill values ----


class SkillMetadata(HarnessSettings):
    """The YAML frontmatter of a ``SKILL.md`` file."""

    name: str = Field(
        pattern=r"^[a-z][a-z0-9-]{0,63}$",
        description="Must equal the skill's directory name.",
    )
    description: str = Field(
        pattern=r"^\S.*$", description="One non-empty line, shown in the skills index."
    )


@dataclass(frozen=True, slots=True)
class Skill:
    """One loaded skill: its name, its one-line description and its Markdown body."""

    name: SkillName
    description: str
    body: str


# ---- Loading ----


def load_skill_catalogue(directory: Path) -> Mapping[SkillName, Skill]:
    """Load every skill in ``directory``, keyed by name, in sorted directory order."""
    skills: dict[SkillName, Skill] = {}

    for entry in sorted(directory.iterdir()):
        skill_file = entry / SKILL_FILE_NAME

        # Only a subdirectory holding SKILL.md is a skill; every other entry is ignored.
        if not skill_file.is_file():
            continue

        skill = _read_skill(skill_file)
        skills[skill.name] = skill

    return ImmutableMapping(skills)


def _read_skill(path: Path) -> Skill:
    """Read one ``SKILL.md`` file: frontmatter, name check, then the stripped body."""
    text = path.read_text(encoding="utf-8-sig")

    # ---- Split the frontmatter from the body ----
    has_opening_line = text.startswith("---\n")
    frontmatter, closing_line, remainder = text.removeprefix("---\n").partition("\n---\n")

    if not has_opening_line or not closing_line:
        raise SkillFormatError(
            f"{path} must start with YAML frontmatter between two '---' lines.",
            details={"path": str(path)},
        )

    # ---- Validate the frontmatter ----
    try:
        metadata = validate_yaml_text(frontmatter, SkillMetadata)
    except Exception as error:
        error.add_note(f"In the frontmatter of {path}")
        raise

    directory_name = path.parent.name

    if metadata.name != directory_name:
        raise SkillFormatError(
            f"The skill name '{metadata.name}' must equal its directory name '{directory_name}'.",
            details={"path": str(path)},
        )

    return Skill(
        name=SkillName(metadata.name),
        description=metadata.description,
        body=remainder.strip(),
    )


# ---- Skills index ----


def skills_index_text(skills: Sequence[Skill]) -> str:
    """Return the skills index for a system prompt, or ``""`` when there are no skills."""
    if not skills:
        return ""

    skill_lines = [f"- {skill.name}: {skill.description}" for skill in skills]

    return f"Skills you can load with the {LOAD_SKILL_TOOL_NAME} tool:\n" + "\n".join(skill_lines)
