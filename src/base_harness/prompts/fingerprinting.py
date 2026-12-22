"""``template_fingerprint``: the sha256 identity of a template and every template it includes.

Contract
--------
Public name:
- ``template_fingerprint(environment, template_name) -> str``: the sha256 hex digest of
  ``template_name`` and every template it references, transitively.
  1. Each source comes from ``environment.loader.get_source(environment, name)``: the
     loader that renders, so the digest covers exactly the files Jinja reads.
  2. References are found with ``jinja2.meta.find_referenced_templates`` over
     ``environment.parse(source)`` (``include``, ``import``, ``from`` and ``extends``)
     and followed with a visited set, so each template is read once and a cycle ends.
  3. The digest covers the sorted names, each added as ``name``, a NUL character, its
     source and a NUL character, encoded as UTF-8.

Errors:
- ``PromptRenderError("Dynamic includes cannot be versioned.")`` when a reference is not
  a literal name (``find_referenced_templates`` yields ``None``).
- Jinja's own errors (``TemplateNotFound``, ``TemplateSyntaxError``) are raised raw.

Invariants: the digest depends only on the template names and their sources, never on
the directory the files live in.

This module does NOT render templates or read manifests.
"""

import hashlib
from typing import cast

import jinja2
import jinja2.meta

from base_harness.errors import PromptRenderError

# ---- Fingerprint ----


def template_fingerprint(environment: jinja2.Environment, template_name: str) -> str:
    """Return the sha256 hex digest of ``template_name`` and everything it references.

    Raises:
        PromptRenderError: A reference is dynamic, so its file cannot be known.
    """
    # Every environment built in this package has a loader.
    loader = cast(jinja2.BaseLoader, environment.loader)

    # ---- Collect the tree; the collected names double as the visited set ----

    sources: dict[str, str] = {}
    pending_names = [template_name]

    while pending_names:
        name = pending_names.pop()

        if name in sources:
            continue

        source, _filename, _is_up_to_date = loader.get_source(environment, name)
        sources[name] = source

        for referenced_name in jinja2.meta.find_referenced_templates(environment.parse(source)):
            if referenced_name is None:
                raise PromptRenderError("Dynamic includes cannot be versioned.")

            pending_names.append(referenced_name)

    # ---- Digest over the sorted names ----

    digest = hashlib.sha256()

    for name in sorted(sources):
        digest.update((name + "\0" + sources[name] + "\0").encode("utf-8"))

    return digest.hexdigest()
