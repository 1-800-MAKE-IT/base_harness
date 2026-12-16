"""Unit tests for template text normalisation and the frontmatter split.

Contract under test
-------------------
- ``normalise_template_bytes`` drops a leading byte order mark and turns CRLF and lone CR
  into LF; bytes that are not UTF-8 raise ``PromptFormatError`` naming the source.
- ``split_frontmatter``:
  - text whose first line is not exactly ``---`` has no frontmatter and is returned
    whole;
  - a ``---`` block is validated as ``PromptMetadata`` and the body is everything after
    the closing line;
  - an unterminated block raises ``PromptFormatError`` with an actionable hint;
  - invalid YAML or invalid metadata raises ``PromptFormatError`` whose cause is the
    config pipeline's ``ConfigurationError`` (parse or validation), including an empty
    block.

Pure text: no files, no Jinja.
"""

import pytest

from base_harness.errors import (
    ConfigurationParseError,
    ConfigurationValidationError,
    PromptFormatError,
)
from base_harness.prompts import normalise_template_bytes, split_frontmatter


def test_normalisation_drops_the_byte_order_mark_and_unifies_line_endings() -> None:
    raw = "﻿one\r\ntwo\rthree\n".encode()

    assert normalise_template_bytes(raw, source_description="t") == "one\ntwo\nthree\n"


def test_bytes_that_are_not_utf8_raise_a_format_error_naming_the_source() -> None:
    with pytest.raises(PromptFormatError) as raised:
        normalise_template_bytes(b"caf\xe9", source_description="prompts/x.md.j2")

    assert raised.value.details["source"] == "prompts/x.md.j2"


@pytest.mark.parametrize("text", ["Plain body.\n", "--- \nname: x\n---\n", "----\n"])
def test_text_without_an_exact_opening_line_has_no_frontmatter(text: str) -> None:
    assert split_frontmatter(text, source_description="t") == (None, text)


def test_frontmatter_is_validated_and_the_body_follows_the_closing_line() -> None:
    text = "---\nname: greeting\ndescription: Greets.\ninputs: [user]\n---\nHello\n---\nmore\n"

    metadata, body = split_frontmatter(text, source_description="t")

    assert metadata is not None
    assert (metadata.name, metadata.inputs) == ("greeting", ("user",))
    assert body == "Hello\n---\nmore\n"


def test_an_unterminated_block_raises_with_a_hint() -> None:
    with pytest.raises(PromptFormatError) as raised:
        split_frontmatter("---\nname: x\ndescription: d\n", source_description="t")

    assert raised.value.hint is not None
    assert "'---'" in raised.value.hint


@pytest.mark.parametrize(
    ("text", "cause_type"),
    [
        ("---\nname: x\n---\nbody", ConfigurationValidationError),
        ("---\nname: x\nname: y\ndescription: d\n---\n", ConfigurationParseError),
        ("---\n---\nbody", ConfigurationParseError),
    ],
    ids=["missing-description", "duplicate-key", "empty-block"],
)
def test_invalid_frontmatter_raises_a_format_error_chaining_the_config_error(
    text: str, cause_type: type[Exception]
) -> None:
    with pytest.raises(PromptFormatError) as raised:
        split_frontmatter(text, source_description="prompts/x.md.j2")

    assert isinstance(raised.value.__cause__, cause_type)
    assert "prompts/x.md.j2" in raised.value.message
