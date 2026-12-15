"""Errors raised by the skills catalogue (``SKILL.md`` files) and the ``load_skill`` tool.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code`` and
``default_hint``):
- ``SkillError``: the base of this area (code ``skill.error``).
- ``SkillNotFoundError``: a requested skill does not exist in any skills directory.
- ``SkillFormatError``: a ``SKILL.md`` file is malformed (frontmatter or encoding).
- ``DuplicateSkillError``: two skills share one name.

The raisers live in ``base_harness.skills``; they add the skill name and the directories
searched to ``details``.

This module does NOT read or index skills.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class SkillError(HarnessError):
    """A skill could not be used."""

    error_code = ErrorCode.SKILL_ERROR
    default_hint = "Check the skills directories and the skill name."


# ---- Finding, reading and registering skills ----


class SkillNotFoundError(SkillError):
    """A requested skill does not exist in any skills directory."""

    error_code = ErrorCode.SKILL_NOT_FOUND
    default_hint = "Check the skill name; each skill lives in <skills_dir>/<skill-name>/SKILL.md."


class SkillFormatError(SkillError):
    """A ``SKILL.md`` file is malformed (frontmatter or encoding)."""

    error_code = ErrorCode.SKILL_FORMAT_INVALID
    default_hint = (
        "SKILL.md must be UTF-8 text with YAML frontmatter (name, description) "
        "followed by a Markdown body."
    )


class DuplicateSkillError(SkillError):
    """Two skills share one name."""

    error_code = ErrorCode.SKILL_DUPLICATE
    default_hint = "Give every skill a unique name across all skills directories."
