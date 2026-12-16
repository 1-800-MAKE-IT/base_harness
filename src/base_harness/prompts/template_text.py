"""Template text normalisation and the frontmatter split, shared by loading and versioning.

Contract
--------
Public names:
- ``normalise_template_bytes(raw, *, source_description) -> str``: decode strict UTF-8,
  drop one leading byte order mark, and turn CRLF and lone CR into LF. The result is the
  "normalised source" that rendering, fingerprints and the git index all agree on, so a
  checkout with CRLF line endings fingerprints like its LF original.
- ``split_frontmatter(text, *, source_description) -> tuple[PromptMetadata | None, str]``:
  - frontmatter is a leading block: a first line holding only ``---``, the YAML, then
    a closing line holding only ``---``, ended by a newline like every other line;
  - text whose first line is not exactly ``---`` has no frontmatter: ``(None, text)``;
  - otherwise the YAML is parsed with ``config.parse_yaml_mapping`` and validated as
    ``PromptMetadata`` with ``config.validate_settings``; the result is
    ``(metadata, body)``, where the body is everything after the closing line.
  - ``text`` must already be normalised (LF only).

Errors (``PromptFormatError``, details ``source``):
- the bytes are not UTF-8;
- the frontmatter block is not terminated;
- the frontmatter YAML or its validation fails: the ``ConfigurationError`` is chained as
  the cause and its message (which never holds input values) is included.

This module does NOT read files or know about directories, git or Jinja.
"""

from base_harness.config import parse_yaml_mapping, validate_settings
from base_harness.errors import ConfigurationError, PromptFormatError
from base_harness.prompts.prompt_metadata import PromptMetadata

_BYTE_ORDER_MARK = "﻿"
_OPENING_DELIMITER = "---\n"
_CLOSING_DELIMITER = "\n---\n"

_UNTERMINATED_HINT = (
    "End the frontmatter with a line containing only '---', followed by a newline; "
    "start the file with '---' only when it has frontmatter."
)


# ---- Normalisation ----


def normalise_template_bytes(raw: bytes, *, source_description: str) -> str:
    """Decode UTF-8, drop a leading byte order mark and normalise line endings to LF.

    Raises:
        PromptFormatError: The bytes are not valid UTF-8.
    """
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise PromptFormatError(
            f"Template {source_description} is not valid UTF-8 text "
            f"(invalid byte at offset {error.start}).",
            hint="Save the template as UTF-8.",
            details={"source": source_description},
        ) from error

    text = text.removeprefix(_BYTE_ORDER_MARK)

    # CRLF first, so the CR of a CRLF pair does not become a second line break.
    return text.replace("\r\n", "\n").replace("\r", "\n")


# ---- Frontmatter ----


def split_frontmatter(text: str, *, source_description: str) -> tuple[PromptMetadata | None, str]:
    """Split normalised template text into its validated frontmatter and its body.

    Raises:
        PromptFormatError: The frontmatter is unterminated, is not valid YAML, or does
            not validate as ``PromptMetadata``.
    """
    if not text.startswith(_OPENING_DELIMITER):
        return (None, text)

    # Search from the opening line's own newline, so an empty block ("---\n---\n") closes.
    closing_index = text.find(_CLOSING_DELIMITER, len(_OPENING_DELIMITER) - 1)

    if closing_index == -1:
        raise PromptFormatError(
            f"Template {source_description} starts a frontmatter block that is never closed.",
            hint=_UNTERMINATED_HINT,
            details={"source": source_description},
        )

    yaml_text = text[len(_OPENING_DELIMITER) : closing_index + 1]
    body = text[closing_index + len(_CLOSING_DELIMITER) :]

    return (_validated_metadata(yaml_text, source_description), body)


def _validated_metadata(yaml_text: str, source_description: str) -> PromptMetadata:
    """Parse and validate the frontmatter YAML; re-raise config errors as format errors."""
    frontmatter_source = f"the frontmatter of {source_description}"

    try:
        data = parse_yaml_mapping(yaml_text, source_description=frontmatter_source)

        return validate_settings(data, PromptMetadata, source_description=frontmatter_source)
    except ConfigurationError as error:
        raise PromptFormatError(
            f"Template {source_description} has invalid frontmatter:\n{error.message}",
            hint=(
                "Frontmatter needs `name` and `description`, and may declare `inputs` as a "
                "list; quote values that look like numbers, booleans, null or dates."
            ),
            details={"source": source_description},
        ) from error
