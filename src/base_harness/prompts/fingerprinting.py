"""Template snapshots and fingerprints: a root template plus everything it includes, read once.

Contract
--------
Public names:
- ``TemplateSourceReader``: ``Callable[[str], str | None]``. Given a canonical template
  name relative to one prompts directory, it returns the template's normalised source
  (frontmatter kept), or ``None`` when the template does not exist. It abstracts the
  working tree (``template_sources.read_directory_template``) versus the git index.
- ``collect_template_sources(root_template_name, read_source) -> ImmutableMapping[str,
  str]``: the **snapshot** of a template tree: canonical name to normalised source for
  the root and every template it includes, extends or imports, transitively. Each
  template is read exactly once. References are found in each body (frontmatter
  stripped) with ``jinja2.Environment().parse`` and
  ``jinja2.meta.find_referenced_templates``; names are canonicalised with
  ``template_sources.canonical_template_name`` before the reader sees them.
- ``fingerprint_template_sources(sources) -> str``: the sha256 hex digest of a snapshot.
  Templates are ordered by name, and each is framed as its UTF-8 name, a NUL byte, its
  UTF-8 source and a NUL byte, so the digest depends only on names and normalised
  sources. Frontmatter is included: a changed description or input list changes it.
- ``compute_fingerprint(root_template_name, read_source) -> str``: the two steps above.

``PromptLibrary`` renders from the same snapshot it fingerprints, so a rendered text and
its version label always describe the same bytes.

Errors:
- ``PromptNotFoundError``: the root or an included template does not exist; details
  ``template`` and, for an include, ``included_by``.
- ``PromptFormatError``: an include cycle (``"include cycle: a -> b -> a"``), a dynamic
  include (a name that is not a literal string), an include name that is absolute, holds
  a drive or ``:``, or escapes the directory, a Jinja syntax error, or invalid
  frontmatter in any template of the tree.

This module does NOT read files or git itself; the reader does.
"""

import hashlib
from collections.abc import Callable, Mapping

import jinja2
import jinja2.meta

from base_harness.errors import PromptFormatError, PromptNotFoundError
from base_harness.prompts.template_sources import canonical_template_name
from base_harness.prompts.template_text import split_frontmatter
from base_harness.types import ImmutableMapping

type TemplateSourceReader = Callable[[str], str | None]


# ---- Public entry points ----


def collect_template_sources(
    root_template_name: str, read_source: TemplateSourceReader
) -> ImmutableMapping[str, str]:
    """Return the snapshot of the root template's tree: canonical name to source.

    Raises:
        PromptNotFoundError: The root or an included template does not exist.
        PromptFormatError: A cycle, a dynamic or invalid include name, a syntax error or
            invalid frontmatter.
    """
    collected_sources: dict[str, str] = {}
    root_name = _canonical_name(root_template_name, included_by=None)

    _collect(root_name, read_source, (), collected_sources, jinja2.Environment())

    return ImmutableMapping(collected_sources)


def fingerprint_template_sources(sources: Mapping[str, str]) -> str:
    """Return the sha256 hex digest of a snapshot, framed by sorted name."""
    digest = hashlib.sha256()

    for template_name in sorted(sources):
        digest.update(template_name.encode("utf-8") + b"\0")
        digest.update(sources[template_name].encode("utf-8") + b"\0")

    return digest.hexdigest()


def compute_fingerprint(root_template_name: str, read_source: TemplateSourceReader) -> str:
    """Return the fingerprint of the root template's tree (collect, then digest)."""
    return fingerprint_template_sources(collect_template_sources(root_template_name, read_source))


# ---- Traversal ----


def _collect(
    template_name: str,
    read_source: TemplateSourceReader,
    include_path: tuple[str, ...],
    collected_sources: dict[str, str],
    parsing_environment: jinja2.Environment,
) -> None:
    """Depth-first: read ``template_name`` once and, recursively, what it references."""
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

    if source is None:
        raise _not_found(template_name, include_path[-1] if include_path else None)

    collected_sources[template_name] = source
    nested_path = (*include_path, template_name)

    for referenced_name in _referenced_names(template_name, source, parsing_environment):
        _collect(referenced_name, read_source, nested_path, collected_sources, parsing_environment)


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
    """Return the canonical name; reject names that cannot name a file inside."""
    canonical_name = canonical_template_name(template_name)

    if canonical_name is None:
        raise PromptFormatError(
            f"Template name {template_name!r} is not a relative path inside the prompts directory.",
            hint="Name templates by '/'-separated relative paths, without '..', drives or ':'.",
            details={"template": template_name, "included_by": included_by or "(root)"},
        )

    return canonical_name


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
