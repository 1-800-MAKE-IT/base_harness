"""Template names and template files: the one safe way from a name to a file's source.

Contract
--------
Public names:
- ``canonical_template_name(template_name) -> str | None``: the name as clean
  ``/``-joined segments (``./a//b`` is ``a/b``), or ``None`` when it cannot name a file
  inside a prompts directory:
  - it escapes the directory (a ``..`` segment) or holds a backslash
    (``jinja2.loaders.split_template_path`` rejects both);
  - it is absolute (starts with ``/``);
  - a segment holds ``:`` (a Windows drive such as ``C:``, or an alternate data stream);
  - nothing is left after cleaning.
- ``template_file_path(directory, canonical_name) -> Path``: the file of a canonical name,
  joined with ``posixpath.join`` exactly as Jinja's own ``FileSystemLoader`` does, so no
  segment is ever read as a drive or a root.
- ``read_directory_template(directory, template_name) -> str | None``: the normalised
  source (``template_text.normalise_template_bytes``, frontmatter kept) of a template,
  or ``None`` when the name is not canonicalisable or no such file exists. It is the
  working-tree ``TemplateSourceReader`` (``fingerprinting``).

Errors: ``PromptFormatError`` when the file is not UTF-8, and ``PromptError`` when an
existing file cannot be read.

This module does NOT parse Jinja, follow includes or touch git.
"""

import posixpath
from pathlib import Path

import jinja2
from jinja2.loaders import split_template_path

from base_harness.errors import PromptError
from base_harness.prompts.template_text import normalise_template_bytes

# ---- Names ----


def canonical_template_name(template_name: str) -> str | None:
    """Return the clean relative name, or ``None`` when it cannot name a file inside."""
    if template_name.startswith("/"):
        return None

    try:
        segments = split_template_path(template_name)
    except jinja2.TemplateNotFound:
        return None

    if not segments or any(":" in segment for segment in segments):
        return None

    return "/".join(segments)


def template_file_path(directory: Path, canonical_name: str) -> Path:
    """Return the file of a canonical name inside ``directory`` (``posixpath`` join)."""
    return Path(posixpath.join(directory.as_posix(), canonical_name))


# ---- Reading ----


def read_directory_template(directory: Path, template_name: str) -> str | None:
    """Return the normalised source of ``template_name`` in ``directory``, or ``None``."""
    canonical_name = canonical_template_name(template_name)

    if canonical_name is None:
        return None

    template_path = template_file_path(directory, canonical_name)

    if not template_path.is_file():
        return None

    try:
        raw = template_path.read_bytes()
    except OSError as error:
        raise PromptError(
            f"Cannot read template {template_path}: {error}",
            hint="Check that the template is a readable file.",
            details={"source": str(template_path)},
        ) from error

    return normalise_template_bytes(raw, source_description=str(template_path))
