"""Unit tests for ``message_with_trailers`` (prepare-commit-msg text editing).

Contract under test
-------------------
- Missing trailers are appended after a blank line, in the given order.
- It is idempotent: trailers already present are skipped, and a message holding them all
  is returned unchanged.
- A final trailer paragraph (not the subject) is extended instead of followed by a new
  paragraph, so git still reads one trailer block.
- Trailers go above a ``git commit -v`` scissors line, which stays last with everything
  below it.

Pure text.
"""

import pytest

from base_harness.prompts.commit_message_editing import message_with_trailers

FIRST = "Prompt-Version: prompts/a v2 (aaaaaaaaaaaa)"
SECOND = "Prompt-Version: prompts/b v1 (bbbbbbbbbbbb)"
SCISSORS = "# ------------------------ >8 ------------------------\n"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Fix the planner\n", f"Fix the planner\n\n{FIRST}\n{SECOND}\n"),
        (
            "Fix\n\nBody text.\n\nCo-Authored-By: A <a@example.invalid>\n",
            f"Fix\n\nBody text.\n\nCo-Authored-By: A <a@example.invalid>\n{FIRST}\n{SECOND}\n",
        ),
        ("Fixes: the subject only\n", f"Fixes: the subject only\n\n{FIRST}\n{SECOND}\n"),
        (
            f"Fix\n\n{SCISSORS}diff --git a b\n",
            f"Fix\n\n{FIRST}\n{SECOND}\n{SCISSORS}diff --git a b\n",
        ),
    ],
    ids=["plain-message", "existing-trailer-block", "subject-like-trailer", "scissors"],
)
def test_missing_trailers_are_placed_where_git_reads_them(message: str, expected: str) -> None:
    assert message_with_trailers(message, [FIRST, SECOND]) == expected


def test_adding_trailers_is_idempotent_and_skips_present_ones() -> None:
    partially_tagged = f"Fix\n\n{FIRST}\n"

    once = message_with_trailers(partially_tagged, [FIRST, SECOND])

    assert once == f"Fix\n\n{FIRST}\n{SECOND}\n"
    assert message_with_trailers(once, [FIRST, SECOND]) == once
