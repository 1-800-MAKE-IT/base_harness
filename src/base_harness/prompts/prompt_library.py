"""``PromptLibrary``: render prompt templates from ordered directories, with version labels.

Contract
--------
Public names:
- ``TEMPLATE_SUFFIX: Final = ".md.j2"``: a root template is ``<name>.md.j2`` directly in
  a prompts directory; fragments live in ``<directory>/fragments/``.
- ``PromptLibrary(directories)``: builds one Jinja environment,
  ``Environment(loader=FileSystemLoader([...]), undefined=StrictUndefined,
  autoescape=False, keep_trailing_newline=True)``. Directories are searched in the order
  given: the application's first, the library's default directory last. Each
  directory's manifest is read once, keyed by its resolved path.
  - ``render(name, variables) -> RenderedPrompt``:
    1. gets ``<name>.md.j2``; ``jinja2.TemplateNotFound`` becomes
       ``PromptNotFoundError`` (details ``name`` and ``directories``);
    2. renders it with ``**variables``; any ``jinja2.TemplateError`` (an
       ``UndefinedError`` under ``StrictUndefined`` included) becomes
       ``PromptRenderError`` (details ``name``), with the cause chained;
    3. labels it with ``version_label(name)``.
  - ``version_label(name) -> str``: ``version_label_for`` the template's fingerprint and
    the entry for ``name`` in the manifest of the directory holding it (``None`` without
    one). It needs no variables, and raises ``PromptNotFoundError`` as ``render`` does.
- ``default_prompt_directory() -> Path``: the packaged ``base_harness/prompt_templates``
  directory, through ``importlib.resources.files``.

This module does NOT write manifests or run git (``versioning`` does).
"""

from collections.abc import Mapping, Sequence
from importlib import resources
from pathlib import Path
from typing import Final, cast

import jinja2

from base_harness.errors import PromptNotFoundError, PromptRenderError
from base_harness.prompts.fingerprinting import template_fingerprint
from base_harness.prompts.rendered_prompt import RenderedPrompt, version_label_for
from base_harness.prompts.version_manifest import PromptVersionManifest, read_manifest
from base_harness.types import PromptName

TEMPLATE_SUFFIX: Final = ".md.j2"

_DEFAULT_TEMPLATES_PACKAGE = "base_harness.prompt_templates"


# ---- Library ----


class PromptLibrary:
    """Renders prompt templates from ordered directories, each with its version label."""

    def __init__(self, directories: Sequence[Path]) -> None:
        self._directories = tuple(directories)

        self._environment = jinja2.Environment(
            loader=jinja2.FileSystemLoader([str(directory) for directory in directories]),
            undefined=jinja2.StrictUndefined,
            autoescape=False,
            keep_trailing_newline=True,
        )

        self._manifests: dict[Path, PromptVersionManifest] = {
            Path(directory).resolve(): read_manifest(directory) for directory in directories
        }

    def render(self, name: PromptName, variables: Mapping[str, object]) -> RenderedPrompt:
        """Render the root template ``name`` and label it with its version.

        Raises:
            PromptNotFoundError: No directory holds ``<name>.md.j2``.
            PromptRenderError: Rendering failed, or the template has a dynamic include.
        """
        template = self._template(name)

        try:
            text = template.render(**variables)
        except jinja2.TemplateError as error:
            # UndefinedError (a missing variable) is a TemplateError too.
            raise PromptRenderError(
                f"Rendering the prompt {name} failed: {error}",
                details={"name": name},
            ) from error

        return RenderedPrompt(name=name, text=text, version_label=self.version_label(name))

    def version_label(self, name: PromptName) -> str:
        """Return the version label of the root template ``name`` without rendering it."""
        template = self._template(name)
        fingerprint = template_fingerprint(self._environment, f"{name}{TEMPLATE_SUFFIX}")

        # FileSystemLoader always sets the filename and normalises it, so resolve both sides.
        template_directory = Path(cast(str, template.filename)).resolve().parent
        entry = self._manifests[template_directory].prompts.get(name)

        return version_label_for(name, entry, fingerprint)

    def _template(self, name: PromptName) -> jinja2.Template:
        """Return the root template ``name`` from the first directory that holds it."""
        template_name = f"{name}{TEMPLATE_SUFFIX}"

        try:
            return self._environment.get_template(template_name)
        except jinja2.TemplateNotFound as error:
            raise PromptNotFoundError(
                f"No prompt directory holds the template {template_name}.",
                details={
                    "name": name,
                    "directories": ", ".join(str(directory) for directory in self._directories),
                },
            ) from error


# ---- Packaged templates ----


def default_prompt_directory() -> Path:
    """Return the library's packaged prompt directory, ``base_harness/prompt_templates``."""
    # A regular package on the file system: files() returns a pathlib.Path.
    return cast(Path, resources.files(_DEFAULT_TEMPLATES_PACKAGE))
