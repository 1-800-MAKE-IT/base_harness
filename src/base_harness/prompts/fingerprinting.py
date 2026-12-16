"""Prompt fingerprints: one sha256 over a template and everything it includes, transitively.

Contract
--------
Public names:
- ``TemplateSourceReader``: ``Callable[[str], str | None]``. Given a ``/``-separated
  template name relative to one prompts directory, it returns the template's normalised
  source (frontmatter kept), or ``None`` when the template does not exist. It abstracts
  the working tree (``template_loader.read_directory_template``) versus the git index.
- ``compute_fingerprint(root_template_name, read_source) -> str``: the sha256 hex digest
  of the root template plus every template it includes, extends or imports, transitively.
  - Names are canonicalised with ``jinja2.loaders.split_template_path`` (``./a`` is
    ``a``) before ``read_source`` sees them, so a reader only gets clean relative names.
  - References are found in each template's body (frontmatter stripped) with
    ``jinja2.Environment().parse`` and ``jinja2.meta.find_referenced_templates``.
  - Inputs are ordered by template name and each is framed as its UTF-8 name, a NUL
    byte, its UTF-8 source and a NUL byte, so the result depends only on the names and
    normalised sources, never on traversal order.
  - The full normalised source is hashed, frontmatter included: changing a description
    or the declared inputs changes the fingerprint.

Errors:
- ``PromptNotFoundError``: the root or an included template does not exist (or its name
  escapes the directory); details ``template`` and, for an include, ``included_by``.
- ``PromptFormatError``: an include cycle (``"include cycle: a -> b -> a"``), a dynamic
  include whose name is not a literal string, a Jinja syntax error, or invalid
  frontmatter in any template of the tree.

This module does NOT read files or git itself; the reader does.
"""

import hashlib
from collections.abc import Callable

import jinja2
import jinja2.meta
from jinja2.loaders import split_template_path

from base_harness.errors import PromptFormatError, PromptNotFoundError
from base_harness.prompts.template_text import split_frontmatter

type TemplateSourceReader = Callable[[str], str | None]


# ---- Public entry point ----


def compute_fingerprint(root_template_name: str, read_source: TemplateSourceReader) -> str:
    """Return the sha256 hex digest of the root template and all its includes.

    Raises:
        PromptNotFoundError: The root or an included template does not exist.
        PromptFormatError: An include cycle, a dynamic include, a syntax error or
            invalid frontmatter.
    """
    collected_sources: dict[str, str] = {}
    root_name = _canonical_name(root_template_name, included_by=None)

    _collect_sources(root_name, read_source, (), collected_sources, jinja2.Environment())

    digest = hashlib.sha256()

    for template_name in sorted(collected_sources):
        digest.update(template_name.encode("utf-8") + b"\0")
        digest.update(collected_sources[template_name].encode("utf-8") + b"\0")

    return digest.hexdigest()


# ---- Traversal ----


def _collect_sources(
    template_name: str,
    read_source: TemplateSourceReader,
    include_path: tuple[str, ...],
    collected_sources: dict[str, str],
    parsing_environment: jinja2.Environment,
) -> None:
    """Depth-first: read ``template_name`` and, recursively, every template it references."""
    if template_name in include_path:
        cycle = (*include_path[include_path.index(template_name) :], template_name)
        raise PromptFormatError(
            "include cycle: " + " -> ".join(cycle),
            hint="Break the cycle so that no template includes itself, directly or not.",
            details={"template": template_name},
        )

    if template_name in collected_sources:
        return

    source = read_source(template_name)
    included_by = include_path[-1] if include_path else None

    if source is None:
        raise _not_found(template_name, included_by)

    collected_sources[template_name] = source
    nested_path = (*include_path, template_name)

    for referenced_name in _referenced_names(template_name, source, parsing_environment):
        _collect_sources(
            referenced_name, read_source, nested_path, collected_sources, parsing_environment
        )


def _referenced_names(
    template_name: str, source: str, parsing_environment: jinja2.Environment
) -> list[str]:
    """Return the canonical names of the templates that ``source`` references."""
    _metadata, body = split_frontmatter(source, source_description=template_name)

    try:
        syntax_tree = parsing_environment.parse(body)
    except jinja2.TemplateSyntaxError as error:
        raise PromptFormatError(
            f"Template {template_name} has a Jinja syntax error at body line "
            f"{error.lineno}: {error.message}",
            hint="Fix the Jinja syntax at the reported line of the template body.",
            details={"template": template_name},
        ) from error

    referenced_names: list[str] = []

    for referenced_name in jinja2.meta.find_referenced_templates(syntax_tree):
        if referenced_name is None:
            raise PromptFormatError(
                f"Template {template_name} includes a template whose name is not a literal "
                "string, so its fingerprint cannot be computed.",
                hint=(
                    "Include templates by literal name, for example "
                    '{% include "fragments/x.md.j2" %}.'
                ),
                details={"template": template_name},
            )

        referenced_names.append(_canonical_name(referenced_name, included_by=template_name))

    return referenced_names


# ---- Names and errors ----


def _canonical_name(template_name: str, *, included_by: str | None) -> str:
    """Return ``template_name`` as clean ``/``-joined segments; reject escaping names."""
    try:
        pieces = split_template_path(template_name)
    except jinja2.TemplateNotFound:
        pieces = []

    if not pieces:
        raise _not_found(template_name, included_by)

    return "/".join(pieces)


def _not_found(template_name: str, included_by: str | None) -> PromptNotFoundError:
    """Build the error for a template that does not exist in the prompts directory."""
    if included_by is None:
        return PromptNotFoundError(
            f"Template {template_name} does not exist in the prompts directory.",
            details={"template": template_name},
        )

    return PromptNotFoundError(
        f"Template {included_by} includes {template_name}, which does not exist in the "
        "same prompts directory.",
        hint="Includes resolve inside the including template's own prompts directory.",
        details={"template": template_name, "included_by": included_by},
    )
