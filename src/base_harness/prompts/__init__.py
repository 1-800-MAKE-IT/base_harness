"""Jinja prompt templates with frontmatter, fingerprints and committed version manifests.

Contract
--------
Layer 3: imports only ``base_harness.errors``, ``base_harness.types``,
``base_harness.config`` and ``jinja2`` (plus the read-only ``git`` command line in the
versioning tools). This package re-exports, from its modules:
- ``prompt_metadata.py``: ``PromptMetadata``, ``PromptNameField``, ``is_valid_prompt_name``
  and ``JINJA_BOUND_NAMES``.
- ``template_text.py``: ``normalise_template_bytes`` and ``split_frontmatter`` (also the
  frontmatter parsing that ``skills`` builds on).
- ``template_sources.py``: ``canonical_template_name``, ``template_file_path`` and
  ``read_directory_template``.
- ``fingerprinting.py``: ``TemplateSourceReader``, ``collect_template_sources``,
  ``fingerprint_template_sources`` and ``compute_fingerprint``.
- ``template_loader.py``: ``FrontmatterStrippingLoader`` and ``render_template_sources``.
- ``rendered_prompt.py``: ``RenderedPrompt`` and ``version_label_for``.
- ``version_manifest.py``: ``MANIFEST_FILE_NAME``, ``PromptVersionEntry``,
  ``PromptVersionManifest``, ``read_manifest``, ``parse_manifest_text``,
  ``parse_manifest_bytes``, ``serialise_manifest`` and ``write_manifest``.
- ``version_planning.py``: ``plan_manifest``, ``stale_names``, ``ManifestPlan`` and
  ``PromptVersionChange``.
- ``root_prompts.py``: ``list_root_prompt_names``, ``read_root_prompt_metadata``,
  ``root_template_name`` and ``discover_prompt_directories``.
- ``prompt_library.py``: ``PromptLibrary`` and ``default_prompt_directory``.
- ``versioning_operations.py``: ``record_working_tree``, ``check_working_tree``,
  ``check_index`` and ``StalePrompts``.

Not re-exported: ``git_repository`` (the typed, read-only git wrapper),
``prompt_directory`` (one directory on disk, internal) and ``versioning_cli`` (the
``base-harness-prompts`` console script, ``main``).

Every error is a ``PromptError`` subclass from ``base_harness.errors``. Nothing here
holds module-level mutable state.
"""

from base_harness.prompts.fingerprinting import (
    TemplateSourceReader,
    collect_template_sources,
    compute_fingerprint,
    fingerprint_template_sources,
)
from base_harness.prompts.prompt_library import PromptLibrary, default_prompt_directory
from base_harness.prompts.prompt_metadata import (
    JINJA_BOUND_NAMES,
    PromptMetadata,
    PromptNameField,
    is_valid_prompt_name,
)
from base_harness.prompts.rendered_prompt import RenderedPrompt, version_label_for
from base_harness.prompts.root_prompts import (
    discover_prompt_directories,
    list_root_prompt_names,
    read_root_prompt_metadata,
    root_template_name,
)
from base_harness.prompts.template_loader import (
    FrontmatterStrippingLoader,
    render_template_sources,
)
from base_harness.prompts.template_sources import (
    canonical_template_name,
    read_directory_template,
    template_file_path,
)
from base_harness.prompts.template_text import normalise_template_bytes, split_frontmatter
from base_harness.prompts.version_manifest import (
    MANIFEST_FILE_NAME,
    PromptVersionEntry,
    PromptVersionManifest,
    parse_manifest_bytes,
    parse_manifest_text,
    read_manifest,
    serialise_manifest,
    write_manifest,
)
from base_harness.prompts.version_planning import (
    ManifestPlan,
    PromptVersionChange,
    plan_manifest,
    stale_names,
)
from base_harness.prompts.versioning_operations import (
    StalePrompts,
    check_index,
    check_working_tree,
    record_working_tree,
)

__all__ = [
    "JINJA_BOUND_NAMES",
    "MANIFEST_FILE_NAME",
    "FrontmatterStrippingLoader",
    "ManifestPlan",
    "PromptLibrary",
    "PromptMetadata",
    "PromptNameField",
    "PromptVersionChange",
    "PromptVersionEntry",
    "PromptVersionManifest",
    "RenderedPrompt",
    "StalePrompts",
    "TemplateSourceReader",
    "canonical_template_name",
    "check_index",
    "check_working_tree",
    "collect_template_sources",
    "compute_fingerprint",
    "default_prompt_directory",
    "discover_prompt_directories",
    "fingerprint_template_sources",
    "is_valid_prompt_name",
    "list_root_prompt_names",
    "normalise_template_bytes",
    "parse_manifest_bytes",
    "parse_manifest_text",
    "plan_manifest",
    "read_directory_template",
    "read_manifest",
    "read_root_prompt_metadata",
    "record_working_tree",
    "render_template_sources",
    "root_template_name",
    "serialise_manifest",
    "split_frontmatter",
    "stale_names",
    "template_file_path",
    "version_label_for",
    "write_manifest",
]
