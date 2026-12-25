"""Unit tests for ``load_skill_catalogue`` and ``skills_index_text``.

Contract under test
-------------------
- Two skills load from real ``<name>/SKILL.md`` directories, in sorted order, each with
  its frontmatter name and description and its stripped body; the index text is the
  header line followed by one ``- <name>: <description>`` line per skill, and is empty
  without skills. Entries that are not skills are ignored.
- A ``SKILL.md`` without frontmatter between ``---`` lines (no opening line, or no
  closing line) raises ``SkillFormatError`` with its message, naming the file.
- A frontmatter name that differs from the directory name raises ``SkillFormatError``
  with its message, naming the file.
- Invalid frontmatter raises the raw ``ValidationError``, with a note naming the file.

Each test builds its skills directory in ``tmp_path``.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from base_harness.errors import SkillFormatError
from base_harness.skills import Skill, load_skill_catalogue, skills_index_text
from base_harness.types import SkillName

# ---- Helpers ----


def write_skill(skills_directory: Path, directory_name: str, text: str) -> Path:
    skill_directory = skills_directory / directory_name
    skill_directory.mkdir()

    skill_file = skill_directory / "SKILL.md"
    skill_file.write_text(text, encoding="utf-8", newline="")

    return skill_file


# ---- Tests ----


def test_two_skills_load_with_the_index_text(tmp_path: Path) -> None:
    write_skill(
        tmp_path,
        "sql-style",
        "---\nname: sql-style\ndescription: SQLite query style.\n---\n\nName the columns.\n",
    )
    write_skill(
        tmp_path,
        "charts",
        # A BOM and CRLF line endings, as Windows editors write them.
        "\ufeff---\r\nname: charts\r\ndescription: How to draw charts.\r\n---\r\nUse bars.\r\n",
    )
    (tmp_path / "README.md").write_text("Not a skill.", encoding="utf-8")
    (tmp_path / "drafts").mkdir()

    catalogue = load_skill_catalogue(tmp_path)

    assert list(catalogue.items()) == [
        (SkillName("charts"), Skill(SkillName("charts"), "How to draw charts.", "Use bars.")),
        (
            SkillName("sql-style"),
            Skill(SkillName("sql-style"), "SQLite query style.", "Name the columns."),
        ),
    ]
    assert skills_index_text(list(catalogue.values())) == (
        "Skills you can load with the load_skill tool:\n"
        "- charts: How to draw charts.\n"
        "- sql-style: SQLite query style."
    )
    assert skills_index_text([]) == ""


@pytest.mark.parametrize(
    "text",
    [
        "name: charts\ndescription: Charts.\n---\nUse bars.\n",
        "---\nname: charts\ndescription: Charts.\nUse bars.\n",
    ],
    ids=["no_opening_line", "no_closing_line"],
)
def test_malformed_frontmatter_raises_skill_format_error(tmp_path: Path, text: str) -> None:
    skill_file = write_skill(tmp_path, "charts", text)

    with pytest.raises(
        SkillFormatError, match="must start with YAML frontmatter between two '---' lines"
    ) as raised:
        load_skill_catalogue(tmp_path)

    assert raised.value.details == {"path": str(skill_file)}


def test_name_that_differs_from_the_directory_raises_skill_format_error(tmp_path: Path) -> None:
    skill_file = write_skill(
        tmp_path, "charts", "---\nname: graphs\ndescription: Charts.\n---\nUse bars.\n"
    )

    with pytest.raises(
        SkillFormatError, match="'graphs' must equal its directory name 'charts'"
    ) as raised:
        load_skill_catalogue(tmp_path)

    assert raised.value.details == {"path": str(skill_file)}


def test_a_description_over_two_lines_raises_and_names_the_file(tmp_path: Path) -> None:
    frontmatter = 'name: charts\ndescription: "Charts.\\n- fake: skill"'
    skill_file = write_skill(tmp_path, "charts", f"---\n{frontmatter}\n---\nUse bars.\n")

    with pytest.raises(ValidationError, match="description") as raised:
        load_skill_catalogue(tmp_path)

    assert raised.value.__notes__ == [f"In the frontmatter of {skill_file}"]
