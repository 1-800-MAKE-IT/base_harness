"""``PromptDirectory``: one prompts directory on disk, with its sources and its manifest.

Contract
--------
Public name (internal to ``base_harness.prompts``; ``PromptLibrary`` holds one per search
directory and ``versioning_operations`` uses one per recorded directory):
- ``PromptDirectory(directory)``: raises ``PromptNotFoundError`` when ``directory`` is
  not an existing directory.
  - ``directory: Path``.
  - ``manifest``: the directory's ``prompt_versions.json``, read on first use and then
    kept for the object's lifetime (``PromptManifestError`` when invalid; empty when
    absent).
  - ``read_source(template_name) -> str | None``: the working-tree
    ``TemplateSourceReader`` of this directory (``template_sources``), so includes
    resolve inside this directory only: exactly the files its fingerprint covers.
  - ``root_names() -> tuple[PromptName, ...]``: the root prompts directly in it.
  - ``holds_root(name) -> bool``: whether ``<name>.md.j2`` exists directly in it.

This module does NOT render, fingerprint or touch git.
"""

import functools
from pathlib import Path

from base_harness.errors import PromptNotFoundError
from base_harness.prompts.root_prompts import list_root_prompt_names, root_template_name
from base_harness.prompts.template_sources import read_directory_template, template_file_path
from base_harness.prompts.version_manifest import (
    MANIFEST_FILE_NAME,
    PromptVersionManifest,
    read_manifest,
)
from base_harness.types import PromptName


class PromptDirectory:
    """One prompts directory: its template sources and its lazily read manifest."""

    def __init__(self, directory: Path) -> None:
        if not directory.is_dir():
            raise PromptNotFoundError(
                f"Prompt directory {directory} does not exist or is not a directory.",
                hint="Check the configured prompt directory paths.",
                details={"directory": str(directory)},
            )

        self.directory = directory

    @functools.cached_property
    def manifest(self) -> PromptVersionManifest:
        """The directory's version manifest, read on first use."""
        return read_manifest(self.directory / MANIFEST_FILE_NAME)

    def read_source(self, template_name: str) -> str | None:
        """Return the normalised source of ``template_name`` in this directory, or ``None``."""
        return read_directory_template(self.directory, template_name)

    def root_names(self) -> tuple[PromptName, ...]:
        """Return the root prompt names directly in this directory."""
        return list_root_prompt_names(
            entry.name for entry in self.directory.iterdir() if entry.is_file()
        )

    def holds_root(self, name: PromptName) -> bool:
        """Return whether the root prompt ``name`` exists directly in this directory."""
        return template_file_path(self.directory, root_template_name(name)).is_file()
