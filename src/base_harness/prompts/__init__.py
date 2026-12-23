"""Jinja prompt templates with fingerprints and git-tied version manifests.

Contract
--------
Layer 3: imports only ``base_harness.errors``, ``base_harness.types``,
``base_harness.config``, ``jinja2`` and the standard library (the versioning tools run
read-only ``git`` commands).

Templates are ``<name>.md.j2`` files directly in a prompts directory, with no
frontmatter; fragments live in ``<directory>/fragments/`` and are pulled in with
``{% include "fragments/<file>.md.j2" %}``. Each directory's ``prompt_versions.json``
maps every root template name to ``{version, fingerprint}``, and every rendered prompt
carries a version label such as ``react_agent_system@v3#abcdef123456`` (``+dirty`` when
the files differ from the manifest).

This package re-exports, from its modules:
- ``prompt_library.py``: ``PromptLibrary``, ``TEMPLATE_SUFFIX`` and
  ``default_prompt_directory``.
- ``rendered_prompt.py``: ``RenderedPrompt``.
- ``version_manifest.py``: ``PromptVersionEntry``, ``PromptVersionManifest``,
  ``MANIFEST_FILE_NAME`` and ``read_manifest``.
- ``fingerprinting.py``: ``template_fingerprint``.
- ``versioning.py``: ``record``, ``stale_prompts`` and ``git_commit_of``.

Not re-exported: ``versioning_cli`` (the ``base-harness-prompts`` console script,
``main``) and the modules' other helpers. Nothing here holds module-level mutable state.
"""

from base_harness.prompts.fingerprinting import template_fingerprint
from base_harness.prompts.prompt_library import (
    TEMPLATE_SUFFIX,
    PromptLibrary,
    default_prompt_directory,
)
from base_harness.prompts.rendered_prompt import RenderedPrompt
from base_harness.prompts.version_manifest import (
    MANIFEST_FILE_NAME,
    PromptVersionEntry,
    PromptVersionManifest,
    read_manifest,
)
from base_harness.prompts.versioning import git_commit_of, record, stale_prompts

__all__ = [
    "MANIFEST_FILE_NAME",
    "TEMPLATE_SUFFIX",
    "PromptLibrary",
    "PromptVersionEntry",
    "PromptVersionManifest",
    "RenderedPrompt",
    "default_prompt_directory",
    "git_commit_of",
    "read_manifest",
    "record",
    "stale_prompts",
    "template_fingerprint",
]
