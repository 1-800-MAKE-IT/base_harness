"""Errors raised by the Jinja prompt library and its version manifest.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code`` and
``default_hint``):
- ``PromptError``: the base of this area (code ``prompt.error``).
- ``PromptNotFoundError``: no prompt directory holds a template with the requested name.
- ``PromptRenderError``: a variable is missing, or an include is dynamic.
- ``PromptManifestError``: a ``prompt_versions.json`` manifest is invalid.

The raisers live in ``base_harness.prompts``; they add the template name, the searched
directories and similar facts to ``details``.

This module does NOT load, render or fingerprint templates.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class PromptError(HarnessError):
    """A prompt template could not be used."""

    error_code = ErrorCode.PROMPT_ERROR
    default_hint = "Check the prompt directories and the prompt name."


# ---- Finding templates ----


class PromptNotFoundError(PromptError):
    """No prompt directory holds a template with the requested name."""

    error_code = ErrorCode.PROMPT_NOT_FOUND
    default_hint = (
        "Check the prompt name and the directories searched; templates are named <name>.md.j2."
    )


# ---- Rendering and versioning ----


class PromptRenderError(PromptError):
    """A prompt cannot be rendered: a variable is missing, or an include is dynamic."""

    error_code = ErrorCode.PROMPT_RENDER_FAILED
    default_hint = "Pass every variable the template uses, and keep its includes static."


class PromptManifestError(PromptError):
    """A ``prompt_versions.json`` manifest is invalid."""

    error_code = ErrorCode.PROMPT_MANIFEST_INVALID
    default_hint = (
        "Restore the manifest from git, then run `base-harness-prompts record <directory>`."
    )
