"""Root prompts and prompts directories: which files and folders they are, their frontmatter.

Contract
--------
Public names:
- ``ROOT_PROMPT_SUFFIX = ".md.j2"`` and ``root_template_name(name) -> str``
  (``"<name>.md.j2"``): the template file of a root prompt.
- ``PROMPT_DIRECTORY_NAMES`` (``prompts``, ``prompt_templates``) and
  ``discover_prompt_directories(paths) -> tuple[str, ...]``: from ``/``-separated
  repository paths, the directories (sorted) that directly contain at least one
  ``*.md.j2`` file and are named ``prompts`` or ``prompt_templates``.
- ``list_root_prompt_names(list_files) -> tuple[PromptName, ...]``: from ``/``-separated
  file paths relative to a prompts directory, the stems of the ``*.md.j2`` files that sit
  directly in it (files in subfolders, such as ``fragments/``, are not root prompts),
  sorted and unique. Stems are not validated here; ``read_root_prompt_metadata`` does.
- ``read_root_prompt_metadata(name, read_source) -> PromptMetadata``: reads
  ``<name>.md.j2`` through ``read_source`` (a ``fingerprinting.TemplateSourceReader``)
  and returns its frontmatter, which must exist and whose ``name`` must equal the stem.
- ``validated_root_fingerprints(root_names, read_source) -> dict[PromptName, str]``:
  checks each root prompt's frontmatter (as above), then fingerprints it
  (``fingerprinting.compute_fingerprint``), so a malformed template is never recorded.
- ``in_prompt_directory(directory_description)``: a context manager that re-raises any
  ``PromptError`` raised inside as the same class, with ``(prompts directory: <d>)``
  appended to the message and ``prompts_directory`` added to the details, chained. Readers
  work with directory-relative names (fingerprints must not depend on where a directory
  lives), so callers that know the directory add it this way.

Errors: ``PromptNotFoundError`` when the root template does not exist;
``PromptFormatError`` when its frontmatter is missing, invalid, or names another prompt;
plus the fingerprinting errors.

This module does NOT render templates, read files or touch git.
"""

from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from base_harness.errors import PromptError, PromptFormatError, PromptNotFoundError
from base_harness.prompts.fingerprinting import TemplateSourceReader, compute_fingerprint
from base_harness.prompts.prompt_metadata import PromptMetadata
from base_harness.prompts.template_text import split_frontmatter
from base_harness.types import PromptName

ROOT_PROMPT_SUFFIX = ".md.j2"
PROMPT_DIRECTORY_NAMES = frozenset({"prompts", "prompt_templates"})


# ---- Root prompt files and prompts directories ----


def root_template_name(name: PromptName) -> str:
    """Return the template file name of the root prompt ``name``: ``<name>.md.j2``."""
    return f"{name}{ROOT_PROMPT_SUFFIX}"


def discover_prompt_directories(paths: Iterable[str]) -> tuple[str, ...]:
    """Return the sorted prompts directories that directly contain a ``*.md.j2`` file."""
    directories: set[str] = set()

    for path in paths:
        directory, _separator, file_name = path.rpartition("/")
        directory_name = directory.rpartition("/")[2]

        if file_name.endswith(ROOT_PROMPT_SUFFIX) and directory_name in PROMPT_DIRECTORY_NAMES:
            directories.add(directory)

    return tuple(sorted(directories))


def list_root_prompt_names(list_files: Iterable[str]) -> tuple[PromptName, ...]:
    """Return the sorted stems of the ``*.md.j2`` files directly in the prompts directory."""
    root_names: set[PromptName] = set()

    for file_path in list_files:
        if "/" in file_path or not file_path.endswith(ROOT_PROMPT_SUFFIX):
            continue

        root_names.add(PromptName(file_path.removesuffix(ROOT_PROMPT_SUFFIX)))

    return tuple(sorted(root_names))


# ---- Root prompt metadata ----


def read_root_prompt_metadata(
    name: PromptName, read_source: TemplateSourceReader
) -> PromptMetadata:
    """Return the frontmatter of the root prompt ``name``.

    Raises:
        PromptNotFoundError: ``<name>.md.j2`` does not exist.
        PromptFormatError: The frontmatter is missing, invalid, or names another prompt.
    """
    template_name = root_template_name(name)
    source = read_source(template_name)

    if source is None:
        raise PromptNotFoundError(
            f"Root prompt template {template_name} does not exist.",
            details={"template": template_name},
        )

    metadata, _body = split_frontmatter(source, source_description=template_name)

    if metadata is None:
        raise PromptFormatError(
            f"Root prompt template {template_name} has no frontmatter.",
            hint=(
                "Start the file with a '---' block holding `name` (the file stem), "
                "`description` and, optionally, `inputs`."
            ),
            details={"template": template_name},
        )

    if metadata.name != name:
        raise PromptFormatError(
            f"Root prompt template {template_name} declares a different name in its frontmatter.",
            hint=f"Set `name: {name}` in the frontmatter, or rename the file to match it.",
            details={"template": template_name, "declared_name": metadata.name},
        )

    return metadata


def validated_root_fingerprints(
    root_names: Iterable[PromptName], read_source: TemplateSourceReader
) -> dict[PromptName, str]:
    """Check each root prompt's frontmatter, then fingerprint it."""
    fingerprints: dict[PromptName, str] = {}

    for name in root_names:
        read_root_prompt_metadata(name, read_source)
        fingerprints[name] = compute_fingerprint(root_template_name(name), read_source)

    return fingerprints


# ---- Error context ----


@contextmanager
def in_prompt_directory(directory_description: str) -> Iterator[None]:
    """Re-raise prompt errors raised inside with the prompts directory named."""
    try:
        yield
    except PromptError as error:
        raise type(error)(
            f"{error.message} (prompts directory: {directory_description})",
            hint=error.hint,
            details={**error.details, "prompts_directory": directory_description},
        ) from error
