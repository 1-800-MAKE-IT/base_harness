"""``PromptLibrary``: find, describe and render prompt templates with their version identity.

Contract
--------
Public names:
- ``PromptLibrary(search_directories)``: fails fast with ``PromptNotFoundError`` for an
  empty sequence or a path that is not a directory. The first directory holding
  ``<name>.md.j2`` wins, so applications put their own directory before
  ``default_prompt_directory()``. Each directory is a ``PromptDirectory``: includes
  resolve inside the root template's own directory only, and each manifest is read
  lazily, once per library.
  - ``metadata(name) -> PromptMetadata``: ``PromptNotFoundError`` (listing the available
    names and the searched directories) when no directory holds the prompt.
  - ``list_prompts() -> tuple[PromptMetadata, ...]``: every root prompt, sorted by name,
    first directory winning.
  - ``render(name, variables, *, optional_variables=frozenset()) -> RenderedPrompt``:
    1. takes **one snapshot** of the template tree from the root's directory
       (``collect_template_sources``): cycles, dynamic or invalid include names, syntax
       errors and bad frontmatter raise ``PromptFormatError``, missing includes
       ``PromptNotFoundError``;
    2. reads the root's frontmatter from that snapshot and checks the variables:
       ``PromptRenderError`` when a declared input is missing or a supplied variable is
       neither declared nor in ``optional_variables``;
    3. renders that snapshot (``render_template_sources``; Jinja errors, such as an
       undefined variable under ``StrictUndefined``, become ``PromptRenderError``) and
       fingerprints that same snapshot, so the text and the label always describe the
       same bytes, whatever happens to the files meanwhile;
    4. attaches the entry of the directory's manifest (``RenderedPrompt.create``).
  Errors raised for a known directory name it (``root_prompts.in_prompt_directory``).
- ``default_prompt_directory() -> Path``: ``base_harness/prompt_templates`` through
  ``importlib.resources.files``; ``PromptNotFoundError`` if the package is not on the
  file system (for example imported from a zip archive).

This module does NOT write manifests or touch git (``versioning_operations`` does).
"""

from collections.abc import Mapping, Sequence, Set
from importlib import resources
from pathlib import Path

from base_harness.errors import PromptNotFoundError, PromptRenderError
from base_harness.prompts.fingerprinting import (
    collect_template_sources,
    fingerprint_template_sources,
)
from base_harness.prompts.prompt_directory import PromptDirectory
from base_harness.prompts.prompt_metadata import PromptMetadata, is_valid_prompt_name
from base_harness.prompts.rendered_prompt import RenderedPrompt
from base_harness.prompts.root_prompts import (
    in_prompt_directory,
    read_root_prompt_metadata,
    root_template_name,
)
from base_harness.prompts.template_loader import render_template_sources
from base_harness.types import PromptName

_DEFAULT_TEMPLATES_PACKAGE = "base_harness.prompt_templates"


# ---- Library ----


class PromptLibrary:
    """Renders prompt templates from ordered directories, with version labels."""

    def __init__(self, search_directories: Sequence[Path]) -> None:
        if not search_directories:
            raise PromptNotFoundError(
                "A prompt library needs at least one search directory.",
                hint="Pass the application's prompt directories, then default_prompt_directory().",
            )

        self._directories = tuple(PromptDirectory(directory) for directory in search_directories)

    def metadata(self, name: str) -> PromptMetadata:
        """Return the frontmatter of the prompt ``name`` from the first directory holding it."""
        prompt_directory = self._directory_of(name)

        with in_prompt_directory(str(prompt_directory.directory)):
            return read_root_prompt_metadata(PromptName(name), prompt_directory.read_source)

    def list_prompts(self) -> tuple[PromptMetadata, ...]:
        """Return the metadata of every root prompt, sorted by name, first directory winning."""
        return tuple(self.metadata(name) for name in self._available_names())

    def render(
        self,
        name: str,
        variables: Mapping[str, object],
        *,
        optional_variables: Set[str] = frozenset(),
    ) -> RenderedPrompt:
        """Render the prompt ``name`` with exactly its declared inputs (plus optional ones)."""
        prompt_directory = self._directory_of(name)
        prompt_name = PromptName(name)
        template_name = root_template_name(prompt_name)

        with in_prompt_directory(str(prompt_directory.directory)):
            sources = collect_template_sources(template_name, prompt_directory.read_source)

            metadata = read_root_prompt_metadata(prompt_name, sources.get)
            _check_variables(metadata, variables, optional_variables)

            text = render_template_sources(sources, template_name, variables)

        return RenderedPrompt.create(
            prompt_name,
            text,
            fingerprint=fingerprint_template_sources(sources),
            recorded_entry=prompt_directory.manifest.prompts.get(prompt_name),
        )

    # ---- Lookup ----

    def _directory_of(self, name: str) -> PromptDirectory:
        """Return the first directory holding the root prompt ``name``."""
        if is_valid_prompt_name(name):
            for prompt_directory in self._directories:
                if prompt_directory.holds_root(PromptName(name)):
                    return prompt_directory

        searched = ", ".join(str(entry.directory) for entry in self._directories)
        available = ", ".join(self._available_names()) or "(none)"

        raise PromptNotFoundError(
            f"No prompt named {name!r}. Available prompts: {available}.",
            details={"prompt": name, "searched_directories": searched},
        )

    def _available_names(self) -> tuple[PromptName, ...]:
        """Return the root prompt names of every directory, sorted and unique."""
        names = {name for entry in self._directories for name in entry.root_names()}

        return tuple(sorted(names))


# ---- Variable rules ----


def _check_variables(
    metadata: PromptMetadata,
    variables: Mapping[str, object],
    optional_variables: Set[str],
) -> None:
    """Require every declared input; reject variables neither declared nor optional."""
    declared = frozenset(metadata.inputs)
    supplied = frozenset(variables)
    declared_description = ", ".join(metadata.inputs) or "(none)"

    missing = sorted(declared - supplied)
    if missing:
        raise PromptRenderError(
            f"Prompt {metadata.name} is missing declared inputs: {', '.join(missing)}.",
            details={"prompt": metadata.name, "declared_inputs": declared_description},
        )

    undeclared = sorted(supplied - declared - optional_variables)
    if undeclared:
        raise PromptRenderError(
            f"Prompt {metadata.name} received undeclared variables: {', '.join(undeclared)}.",
            hint="Declare them in the template's `inputs`, or pass them as optional_variables.",
            details={"prompt": metadata.name, "declared_inputs": declared_description},
        )


# ---- Packaged templates ----


def default_prompt_directory() -> Path:
    """Return the library's packaged prompt template directory."""
    package_directory = resources.files(_DEFAULT_TEMPLATES_PACKAGE)

    if not isinstance(package_directory, Path):
        raise PromptNotFoundError(
            f"The package {_DEFAULT_TEMPLATES_PACKAGE} is not on the file system.",
            hint="Install base-harness as an unpacked wheel (pip and uv do by default).",
        )

    return package_directory
