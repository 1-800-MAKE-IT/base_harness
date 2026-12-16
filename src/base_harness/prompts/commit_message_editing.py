"""Adding ``Prompt-Version`` trailers to a commit message text, idempotently.

Contract
--------
Public name:
- ``message_with_trailers(message_text, trailers) -> str``: returns ``message_text`` with
  every trailer that is not already a line of it appended, in the given order:
  - nothing missing: the text is returned unchanged (running twice changes nothing);
  - when the message already ends in a trailer paragraph (not its first paragraph, every
    line ``Key: value``, such as ``Co-Authored-By: ...``), the trailers join that
    paragraph, so git and hosting services still read one trailer block;
  - otherwise they form a new paragraph, after a blank line;
  - a scissors line (``# ------------------------ >8 ------------------------``, written
    by ``git commit -v``) stays last with everything below it, because git discards
    that part of the message.

``versioning_cli`` uses it for ``prepare-commit-msg``. This module is pure text: it does
NOT read files, call git or decide which trailers exist.
"""

import re
from collections.abc import Sequence

_SCISSORS_SUFFIX = " ------------------------ >8 ------------------------"
_TRAILER_LINE = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*: \S.*")


# ---- Public entry point ----


def message_with_trailers(message_text: str, trailers: Sequence[str]) -> str:
    """Return ``message_text`` with the missing ``trailers`` appended (see the contract)."""
    present_lines = set(message_text.splitlines())
    missing_trailers = [trailer for trailer in trailers if trailer not in present_lines]

    if not missing_trailers:
        return message_text

    message_part, scissors_part = _split_at_scissors(message_text)
    trimmed_message = message_part.rstrip("\n")
    trailer_block = "\n".join(missing_trailers) + "\n"

    if _ends_with_trailer_paragraph(trimmed_message):
        separator = "\n"
    elif trimmed_message:
        separator = "\n\n"
    else:
        separator = ""

    return trimmed_message + separator + trailer_block + scissors_part


# ---- Message structure ----


def _split_at_scissors(message_text: str) -> tuple[str, str]:
    """Split the text before the first scissors line; the second part starts at that line."""
    lines = message_text.splitlines(keepends=True)

    for line_index, line in enumerate(lines):
        if line.rstrip("\r\n").endswith(_SCISSORS_SUFFIX):
            return ("".join(lines[:line_index]), "".join(lines[line_index:]))

    return (message_text, "")


def _ends_with_trailer_paragraph(trimmed_message: str) -> bool:
    """Return True when the last paragraph (not the first) holds only trailer lines."""
    paragraphs = trimmed_message.split("\n\n")

    if len(paragraphs) < 2:
        return False

    last_paragraph_lines = paragraphs[-1].strip("\n").split("\n")

    return all(_TRAILER_LINE.fullmatch(line) is not None for line in last_paragraph_lines)
