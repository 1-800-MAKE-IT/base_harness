"""Rendering a template snapshot with Jinja: the snapshot loader and the pinned environment.

Contract
--------
Public names:
- ``FrontmatterStrippingLoader(jinja2.BaseLoader)``: ``__init__(sources: Mapping[str,
  str])`` over a snapshot (``fingerprinting.collect_template_sources``: canonical name to
  normalised source). ``get_source`` canonicalises the requested name
  (``template_sources.canonical_template_name``), looks it up in the snapshot (a missing
  or invalid name raises ``TemplateNotFound``), strips the frontmatter
  (``split_frontmatter``) and returns ``(body, name, None)``: a snapshot never changes,
  so it is always up to date. Subclassing Jinja's ``BaseLoader`` is the one sanctioned
  third-party inheritance.
- ``render_template_sources(sources, template_name, variables) -> str``: renders
  ``template_name`` from the snapshot in a fresh ``jinja2.Environment(loader=
  FrontmatterStrippingLoader(sources), undefined=StrictUndefined, autoescape=False,
  keep_trailing_newline=True, trim_blocks=True, lstrip_blocks=True, auto_reload=False)``.
  ``auto_reload`` is pinned off because the loader never reads files: every render
  compiles from the snapshot it was given, so no cached template can outlive an edit.
  Every Jinja error (``UndefinedError`` under ``StrictUndefined``, ``TemplateNotFound``,
  a syntax error) becomes ``PromptRenderError``, chained.

This module does NOT read files, compute fingerprints or check render variables.
"""

from collections.abc import Callable, Mapping

import jinja2

from base_harness.errors import PromptRenderError
from base_harness.prompts.template_sources import canonical_template_name
from base_harness.prompts.template_text import split_frontmatter

# ---- Snapshot loader ----


class FrontmatterStrippingLoader(jinja2.BaseLoader):
    """A Jinja loader over a template snapshot that hands Jinja each body without frontmatter."""

    def __init__(self, sources: Mapping[str, str]) -> None:
        self._sources = sources

    def get_source(
        self,
        environment: jinja2.Environment,  # noqa: ARG002  (Jinja's BaseLoader signature)
        template: str,
    ) -> tuple[str, str | None, Callable[[], bool] | None]:
        """Return the frontmatter-free body of ``template`` from the snapshot."""
        canonical_name = canonical_template_name(template)

        if canonical_name is None or canonical_name not in self._sources:
            raise jinja2.TemplateNotFound(template)

        _metadata, body = split_frontmatter(
            self._sources[canonical_name], source_description=canonical_name
        )

        return (body, canonical_name, None)


# ---- Rendering ----


def render_template_sources(
    sources: Mapping[str, str], template_name: str, variables: Mapping[str, object]
) -> str:
    """Render ``template_name`` from the snapshot; Jinja errors become ``PromptRenderError``."""
    environment = jinja2.Environment(
        loader=FrontmatterStrippingLoader(sources),
        undefined=jinja2.StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
        trim_blocks=True,
        lstrip_blocks=True,
        auto_reload=False,
    )

    try:
        return environment.get_template(template_name).render(dict(variables))
    except jinja2.TemplateError as error:
        raise PromptRenderError(
            f"Rendering template {template_name} failed: {error}",
            details={"template": template_name, "jinja_error": type(error).__name__},
        ) from error
