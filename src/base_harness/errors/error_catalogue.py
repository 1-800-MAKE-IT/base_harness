"""The error catalogue: an explicit, read-only map from every ``ErrorCode`` to its class.

Contract
--------
Public names:
- ``ERROR_CATALOGUE: Mapping[ErrorCode, type[HarnessError]]``: a ``MappingProxyType``
  written out by hand (no reflection), in ``ErrorCode`` order.
- ``ErrorCatalogueEntry``: frozen dataclass ``{error_code, error_type_name,
  default_hint, recoverable_by_model, summary}`` describing one catalogue entry.
- ``describe_error_catalogue() -> tuple[ErrorCatalogueEntry, ...]``: one entry per
  code, in ``ErrorCode`` order. The summary is the first line of the class docstring
  (an empty string if the class has none).

Invariants (checked by the unit tests):
- Every ``ErrorCode`` member maps to exactly one class, whose ``error_code`` equals it.
- Every concrete error class in ``base_harness.errors`` appears exactly once.

This module does NOT define error classes and holds no mutable state.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from base_harness.errors import (
    agent_errors,
    checkpoint_errors,
    configuration_errors,
    model_errors,
    prompt_errors,
    skill_errors,
    structured_output_errors,
    tool_errors,
)
from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- The catalogue ----

ERROR_CATALOGUE: Mapping[ErrorCode, type[HarnessError]] = MappingProxyType(
    {
        # Configuration
        ErrorCode.CONFIGURATION_INVALID: configuration_errors.ConfigurationError,
        ErrorCode.CONFIGURATION_FILE_NOT_FOUND: configuration_errors.ConfigurationFileNotFoundError,
        ErrorCode.CONFIGURATION_PARSE_FAILED: configuration_errors.ConfigurationParseError,
        ErrorCode.CONFIGURATION_VALIDATION_FAILED: (
            configuration_errors.ConfigurationValidationError
        ),
        ErrorCode.CONFIGURATION_ENVIRONMENT_VARIABLE_MISSING: (
            configuration_errors.EnvironmentVariableMissingError
        ),
        # Prompts
        ErrorCode.PROMPT_ERROR: prompt_errors.PromptError,
        ErrorCode.PROMPT_NOT_FOUND: prompt_errors.PromptNotFoundError,
        ErrorCode.PROMPT_FORMAT_INVALID: prompt_errors.PromptFormatError,
        ErrorCode.PROMPT_RENDER_FAILED: prompt_errors.PromptRenderError,
        ErrorCode.PROMPT_MANIFEST_INVALID: prompt_errors.PromptManifestError,
        # Skills
        ErrorCode.SKILL_ERROR: skill_errors.SkillError,
        ErrorCode.SKILL_NOT_FOUND: skill_errors.SkillNotFoundError,
        ErrorCode.SKILL_FORMAT_INVALID: skill_errors.SkillFormatError,
        ErrorCode.SKILL_DUPLICATE: skill_errors.DuplicateSkillError,
        # Tools
        ErrorCode.TOOL_ERROR: tool_errors.ToolError,
        ErrorCode.TOOL_NOT_REGISTERED: tool_errors.ToolNotRegisteredError,
        ErrorCode.TOOL_DUPLICATE: tool_errors.DuplicateToolError,
        ErrorCode.TOOL_DEFINITION_INVALID: tool_errors.ToolDefinitionError,
        ErrorCode.TOOL_CONFIGURATION_INVALID: tool_errors.ToolConfigurationError,
        ErrorCode.TOOL_EXECUTION_FAILED: tool_errors.ToolExecutionError,
        ErrorCode.TOOL_TIMEOUT: tool_errors.ToolTimeoutError,
        ErrorCode.TOOL_FAILURE_LIMIT_EXCEEDED: tool_errors.ToolFailureLimitExceededError,
        # Structured output
        ErrorCode.STRUCTURED_OUTPUT_ERROR: structured_output_errors.StructuredOutputError,
        ErrorCode.STRUCTURED_OUTPUT_ATTEMPTS_EXHAUSTED: (
            structured_output_errors.StructuredOutputAttemptsExhaustedError
        ),
        ErrorCode.STRUCTURED_OUTPUT_OUTPUT_MODEL_INVALID: structured_output_errors.OutputModelError,
        # Models
        ErrorCode.MODEL_ERROR: model_errors.ModelError,
        ErrorCode.MODEL_AUTHENTICATION_FAILED: model_errors.ModelAuthenticationError,
        ErrorCode.MODEL_NOT_FOUND: model_errors.ModelNotFoundError,
        ErrorCode.MODEL_REQUEST_INVALID: model_errors.ModelRequestInvalidError,
        ErrorCode.MODEL_RATE_LIMITED: model_errors.ModelRateLimitError,
        ErrorCode.MODEL_OVERLOADED: model_errors.ModelOverloadedError,
        ErrorCode.MODEL_CONNECTION_FAILED: model_errors.ModelConnectionError,
        ErrorCode.MODEL_REFUSED: model_errors.ModelRefusalError,
        ErrorCode.MODEL_OUTPUT_TRUNCATED: model_errors.ModelOutputTruncatedError,
        ErrorCode.MODEL_RESPONSE_INVALID: model_errors.ModelResponseInvalidError,
        ErrorCode.MODEL_BUDGET_EXCEEDED: model_errors.ModelBudgetExceededError,
        ErrorCode.MODEL_CONTEXT_WINDOW_EXCEEDED: model_errors.ModelContextWindowExceededError,
        # Agents
        ErrorCode.AGENT_ERROR: agent_errors.AgentError,
        ErrorCode.AGENT_ITERATION_LIMIT_EXCEEDED: agent_errors.AgentIterationLimitError,
        ErrorCode.AGENT_CONFIGURATION_INVALID: agent_errors.AgentConfigurationError,
        ErrorCode.AGENT_GATE_FAILED: agent_errors.GateError,
        ErrorCode.AGENT_DELEGATION_FAILED: agent_errors.DelegationError,
        ErrorCode.AGENT_THREAD_ID_MUTATION: agent_errors.ThreadIdMutationError,
        ErrorCode.AGENT_RUN_CONTEXT_INVALID: agent_errors.RunContextError,
        # Checkpointing
        ErrorCode.CHECKPOINT_ERROR: checkpoint_errors.CheckpointError,
        ErrorCode.CHECKPOINT_CHECKPOINTER_UNAVAILABLE: (
            checkpoint_errors.CheckpointerUnavailableError
        ),
    }
)


# ---- Catalogue description ----


@dataclass(frozen=True, slots=True)
class ErrorCatalogueEntry:
    """One catalogue entry, described for documentation and diagnostics."""

    error_code: ErrorCode
    error_type_name: str
    default_hint: str | None
    recoverable_by_model: bool
    summary: str


def describe_error_catalogue() -> tuple[ErrorCatalogueEntry, ...]:
    """Describe every catalogue entry, in ``ErrorCode`` order.

    Returns:
        One ``ErrorCatalogueEntry`` per error code.
    """
    entries: list[ErrorCatalogueEntry] = []

    for error_code in ErrorCode:
        error_type = ERROR_CATALOGUE[error_code]

        entry = ErrorCatalogueEntry(
            error_code=error_code,
            error_type_name=error_type.__name__,
            default_hint=error_type.default_hint,
            recoverable_by_model=error_type.recoverable_by_model,
            summary=_first_docstring_line(error_type),
        )
        entries.append(entry)

    return tuple(entries)


def _first_docstring_line(error_type: type[HarnessError]) -> str:
    """Return the first line of the class's own docstring, or an empty string."""
    docstring = error_type.__doc__

    if docstring is None or docstring.strip() == "":
        return ""

    return docstring.strip().splitlines()[0]
