"""Reading templates from prompt directories: the Jinja loader and the plain source reader.

Contract
--------
Public names:
- ``read_directory_template(directory, template_name) -> str | None``: the normalised
  source (``template_text.normalise_template_bytes``, frontmatter kept) of the template
  ``template_name`` (a ``/``-separated path relative to ``directory``), or ``None`` when
  no such file exists. A name that would escape the directory (``..``, a backslash)
  counts as absent. This is the working-tree ``read_source`` of ``fingerprinting`` and
  ``root_prompts``.
- ``FrontmatterStrippingLoader(jinja2.BaseLoader)``: ``__init__(search_directories:
  Sequence[Path])``. ``get_source(environment, template)``:
  1. resolves the name with ``jinja2.loaders.split_template_path`` (which raises
     ``TemplateNotFound`` for a path escape);
  2. picks the first search directory holding that file (``TemplateNotFound`` when
     none does);
  3. normalises the text and strips the frontmatter (``split_frontmatter``, so invalid
     frontmatter raises ``PromptFormatError``);
  4. returns ``(body, filename, uptodate)``, where ``uptodate()`` is True while the
     file's modification time is unchanged (False once it changed or was deleted).
  Subclassing Jinja's ``BaseLoader`` is the one sanctioned third-party inheritance.

Errors: ``PromptFormatError`` (encoding or frontmatter), ``PromptError`` when an existing
file cannot be read, and Jinja's ``TemplateNotFound`` from the loader (``PromptLibrary``
turns Jinja errors into ``PromptRenderError``).

This module does NOT render, fingerprint or read the git index.
"""

from collections.abc import Callable, Sequence
from pathlib import Path

import jinja2
from jinja2.loaders import split_template_path

from base_harness.errors import PromptError
from base_harness.prompts.template_text import normalise_template_bytes, split_frontmatter

# ---- Plain source reading ----


def read_directory_template(directory: Path, template_name: str) -> str | None:
    """Return the normalised source of ``template_name`` in ``directory``, or ``None``."""
    template_path = _resolved_template_path(directory, template_name)

    if template_path is None:
        return None

    return _read_normalised(template_path)


def _resolved_template_path(directory: Path, template_name: str) -> Path | None:
    """Return the file path of ``template_name`` in ``directory`` when the file exists."""
    try:
        pieces = split_template_path(template_name)
    except jinja2.TemplateNotFound:
        return None

    if not pieces:
        return None

    template_path = directory.joinpath(*pieces)

    return template_path if template_path.is_file() else None


def _read_normalised(template_path: Path) -> str:
    """Read and normalise one template file."""
    try:
        raw = template_path.read_bytes()
    except OSError as error:
        raise PromptError(
            f"Cannot read template {template_path}: {error}",
            hint="Check that the template is a readable file.",
            details={"source": str(template_path)},
        ) from error

    return normalise_template_bytes(raw, source_description=str(template_path))


# ---- Jinja loader ----


class FrontmatterStrippingLoader(jinja2.BaseLoader):
    """A Jinja loader over ordered directories that hands Jinja the body without frontmatter."""

    def __init__(self, search_directories: Sequence[Path]) -> None:
        self._search_directories = tuple(search_directories)

    def get_source(
        self,
        environment: jinja2.Environment,  # noqa: ARG002  (Jinja's BaseLoader signature)
        template: str,
    ) -> tuple[str, str | None, Callable[[], bool] | None]:
        """Return the frontmatter-free body, the file name and an mtime-based ``uptodate``."""
        # Raises TemplateNotFound for "..", backslashes and similar escapes.
        split_template_path(template)

        for directory in self._search_directories:
            template_path = _resolved_template_path(directory, template)

            if template_path is None:
                continue

            modification_time = template_path.stat().st_mtime_ns
            text = _read_normalised(template_path)
            _metadata, body = split_frontmatter(text, source_description=str(template_path))

            return (body, str(template_path), _uptodate_check(template_path, modification_time))

        raise jinja2.TemplateNotFound(template)


def _uptodate_check(template_path: Path, modification_time: int) -> Callable[[], bool]:
    """Build Jinja's ``uptodate`` callable: True while the file's mtime is unchanged."""

    def is_uptodate() -> bool:
        try:
            return template_path.stat().st_mtime_ns == modification_time
        except OSError:
            return False

    return is_uptodate
