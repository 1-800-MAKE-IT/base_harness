"""Errors raised by the Jinja prompt library and its version manifest.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code`` and
``default_hint``):
- ``PromptError``: the base of this area (code ``prompt.error``).
- ``PromptNotFoundError``: no prompt directory holds a template with the requested name.
- ``PromptFormatError``: a template file is malformed: bad frontmatter, text that is not
  UTF-8, or an include cycle.
- ``PromptRenderError``: rendering failed: missing or extra variables, or a Jinja error.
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


# ---- Finding and reading templates ----


class PromptNotFoundError(PromptError):
    """No prompt directory holds a template with the requested name."""

    error_code = ErrorCode.PROMPT_NOT_FOUND
    default_hint = (
        "Check the prompt name and the directories searched; templates are named <name>.md.j2."
    )


class PromptFormatError(PromptError):
    """A prompt template file is malformed (frontmatter, encoding or an include cycle)."""

    error_code = ErrorCode.PROMPT_FORMAT_INVALID
    default_hint = (
        "Templates must be UTF-8 text with YAML frontmatter (name, description, inputs) "
        "and must not include each other in a cycle."
    )


# ---- Rendering and versioning ----


class PromptRenderError(PromptError):
    """Rendering a prompt failed (missing or extra variables, or a Jinja error)."""

    error_code = ErrorCode.PROMPT_RENDER_FAILED
    default_hint = "Pass exactly the variables declared in the template's `inputs` frontmatter."


class PromptManifestError(PromptError):
    """A ``prompt_versions.json`` manifest is invalid."""

    error_code = ErrorCode.PROMPT_MANIFEST_INVALID
    default_hint = (
        "Fix the manifest JSON, or let the pre-commit hook "
        "(`base-harness-prompts pre-commit`) rewrite it."
    )
