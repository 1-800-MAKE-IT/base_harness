"""``PromptDirectory``: one prompt search directory with its own Jinja environment and manifest.

Contract
--------
Public name (internal to ``base_harness.prompts``; ``PromptLibrary`` holds one per search
directory):
- ``PromptDirectory(directory)``: raises ``PromptNotFoundError`` when ``directory`` is
  not an existing directory.
  - ``directory: Path``.
  - ``environment``: ``jinja2.Environment(loader=FrontmatterStrippingLoader([directory]),
    undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True,
    trim_blocks=True, lstrip_blocks=True)``. The loader sees this directory only, so
    includes resolve inside the root template's own directory: exactly the files its
    fingerprint and the versioning hook cover.
  - ``manifest``: the directory's ``prompt_versions.json``, read on first use and then
    kept (``PromptManifestError`` when invalid; empty when absent).
  - ``read_source(template_name) -> str | None``: the working-tree
    ``TemplateSourceReader`` of this directory.
  - ``root_names() -> tuple[PromptName, ...]``: the root prompts directly in it.
  - ``holds_root(name) -> bool``: whether ``<name>.md.j2`` exists directly in it.
  - ``render_template(template_name, variables) -> str``: renders with the environment;
    every Jinja error (``UndefinedError`` under ``StrictUndefined``, ``TemplateNotFound``,
    a syntax error) becomes ``PromptRenderError``, chained.

This module does NOT check render variables against inputs or compute fingerprints
(``prompt_library`` does both).
"""

import functools
from collections.abc import Mapping
from pathlib import Path

import jinja2

from base_harness.errors import PromptNotFoundError, PromptRenderError
from base_harness.prompts.root_prompts import list_root_prompt_names, root_template_name
from base_harness.prompts.template_loader import (
    FrontmatterStrippingLoader,
    read_directory_template,
)
from base_harness.prompts.version_manifest import (
    MANIFEST_FILE_NAME,
    PromptVersionManifest,
    read_manifest,
)
from base_harness.types import PromptName


class PromptDirectory:
    """One prompt search directory: its own Jinja environment and its lazily read manifest."""

    def __init__(self, directory: Path) -> None:
        if not directory.is_dir():
            raise PromptNotFoundError(
                f"Prompt directory {directory} does not exist or is not a directory.",
                hint="Check the configured prompt directory paths.",
                details={"directory": str(directory)},
            )

        self.directory = directory
        self.environment = jinja2.Environment(
            loader=FrontmatterStrippingLoader((directory,)),
            undefined=jinja2.StrictUndefined,
            autoescape=False,
            keep_trailing_newline=True,
            trim_blocks=True,
            lstrip_blocks=True,
        )

    # ---- Manifest and sources ----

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
        return (self.directory / root_template_name(name)).is_file()

    # ---- Rendering ----

    def render_template(self, template_name: str, variables: Mapping[str, object]) -> str:
        """Render one template of this directory; Jinja errors become ``PromptRenderError``."""
        try:
            return self.environment.get_template(template_name).render(dict(variables))
        except jinja2.TemplateError as error:
            raise PromptRenderError(
                f"Rendering template {template_name} failed: {error}",
                details={"template": template_name, "jinja_error": type(error).__name__},
            ) from error
