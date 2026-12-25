"""The error catalogue: an explicit, read-only map from every ``ErrorCode`` to its class.

Contract
--------
Public name:
- ``ERROR_CATALOGUE: Mapping[ErrorCode, type[HarnessError]]``: a ``MappingProxyType``
  written out by hand (no reflection), in ``ErrorCode`` order.

Invariants (checked by the unit tests):
- Every ``ErrorCode`` member maps to exactly one class, whose ``error_code`` equals it.
- Every concrete error class in ``base_harness.errors`` appears exactly once.

This module does NOT define error classes and holds no mutable state.
"""

from collections.abc import Mapping
from types import MappingProxyType

from base_harness.errors import (
    agent_errors,
    configuration_errors,
    model_errors,
    prompt_errors,
    skill_errors,
    tool_errors,
)
from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- The catalogue ----

ERROR_CATALOGUE: Mapping[ErrorCode, type[HarnessError]] = MappingProxyType(
    {
        # Configuration
        ErrorCode.CONFIGURATION_INVALID: configuration_errors.ConfigurationError,
        # Prompts
        ErrorCode.PROMPT_ERROR: prompt_errors.PromptError,
        ErrorCode.PROMPT_NOT_FOUND: prompt_errors.PromptNotFoundError,
        ErrorCode.PROMPT_RENDER_FAILED: prompt_errors.PromptRenderError,
        ErrorCode.PROMPT_MANIFEST_INVALID: prompt_errors.PromptManifestError,
        # Skills
        ErrorCode.SKILL_ERROR: skill_errors.SkillError,
        ErrorCode.SKILL_NOT_FOUND: skill_errors.SkillNotFoundError,
        ErrorCode.SKILL_FORMAT_INVALID: skill_errors.SkillFormatError,
        # Tools
        ErrorCode.TOOL_ERROR: tool_errors.ToolError,
        ErrorCode.TOOL_NOT_REGISTERED: tool_errors.ToolNotRegisteredError,
        ErrorCode.TOOL_DUPLICATE: tool_errors.DuplicateToolError,
        ErrorCode.TOOL_EXECUTION_FAILED: tool_errors.ToolExecutionError,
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
    }
)
