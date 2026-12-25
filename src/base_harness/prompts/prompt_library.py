"""``PromptLibrary``: render prompt templates from ordered directories, with version labels.

Contract
--------
Public names:
- ``TEMPLATE_SUFFIX: Final = ".md.j2"``: a root template is ``<name>.md.j2`` directly in
  a prompts directory; fragments live in ``<directory>/fragments/``.
- ``prompt_environment(directories) -> jinja2.Environment``: the one Jinja setup, for
  rendering and for versioning: files are read as UTF-8 (a leading BOM is dropped), a
  missing variable is an error (``StrictUndefined``), and nothing is escaped.
- ``PromptLibrary(directories)``: searches the directories in the order given (the
  application's first, the library's default directory last), for templates and for the
  fragments they include. Each directory's manifest is read once, keyed by its resolved
  path. A directory that does not exist raises ``ConfigurationError``.
  - ``render(name, variables) -> RenderedPrompt``:
    1. gets ``<name>.md.j2``; ``jinja2.TemplateNotFound`` becomes
       ``PromptNotFoundError`` (details ``name`` and ``directories``);
    2. renders it with ``variables``; a missing one (``jinja2.UndefinedError``) becomes
       ``PromptRenderError`` (details ``name``), with the cause chained;
    3. labels it with ``version_label(name)``.
  - ``version_label(name) -> str``: ``version_label_for`` the template's fingerprint and
    the entry for ``name`` in the manifest of the directory holding it (``None`` without
    one). It needs no variables, and raises ``PromptNotFoundError`` as ``render`` does.
  - A template that is not valid Jinja raises the raw ``TemplateSyntaxError``, which names
    the file and the line. Agents ask for the label when they are built, so a broken
    template never reaches a run.
- ``default_prompt_directory() -> Path``: the packaged ``base_harness/prompt_templates``
  directory, through ``importlib.resources.files``.

This module does NOT write manifests or run git (``versioning`` does).
"""

from collections.abc import Mapping, Sequence
from importlib import resources
from pathlib import Path
from typing import Final, cast

import jinja2

from base_harness.errors import ConfigurationError, PromptNotFoundError, PromptRenderError
from base_harness.prompts.fingerprinting import template_fingerprint
from base_harness.prompts.rendered_prompt import RenderedPrompt, version_label_for
from base_harness.prompts.version_manifest import PromptVersionManifest, read_manifest
from base_harness.types import PromptName

TEMPLATE_SUFFIX: Final = ".md.j2"

_DEFAULT_TEMPLATES_PACKAGE = "base_harness.prompt_templates"


# ---- Jinja ----


def prompt_environment(directories: Sequence[Path]) -> jinja2.Environment:
    """Return the Jinja environment that reads templates from ``directories``, in order."""
    return jinja2.Environment(
        loader=jinja2.FileSystemLoader(directories, encoding="utf-8-sig"),
        undefined=jinja2.StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )


# ---- Library ----


class PromptLibrary:
    """Renders prompt templates from ordered directories, each with its version label."""

    def __init__(self, directories: Sequence[Path]) -> None:
        for directory in directories:
            # Jinja would skip it, and a library template could silently take its place.
            if not directory.is_dir():
                raise ConfigurationError(f"The prompt directory {directory} does not exist.")

        self._directories = tuple(directories)
        self._environment = prompt_environment(directories)
        self._manifests: dict[Path, PromptVersionManifest] = {
            directory.resolve(): read_manifest(directory) for directory in directories
        }

    def render(self, name: PromptName, variables: Mapping[str, object]) -> RenderedPrompt:
        """Render the root template ``name`` and label it with its version.

        Raises:
            PromptNotFoundError: No directory holds ``<name>.md.j2``.
            PromptRenderError: A variable is missing, or the template has a dynamic include.
        """
        template = self._template(name)

        try:
            text = template.render(variables)
        except jinja2.UndefinedError as error:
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
