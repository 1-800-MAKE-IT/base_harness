"""The central error catalogue: every error the library raises is defined here.

Contract
--------
This package re-exports, from its modules:
- ``HarnessError`` and ``ErrorRecord`` (``base_error.py``): the base class with
  ``error_code``, ``message``, ``hint``, read-only ``details``, ``render()`` and
  ``to_record()``.
- ``ErrorCode`` (``error_codes.py``): one stable dotted code per concrete class.
- One base class per area with its concrete subclasses: configuration, prompt, skill,
  tool, structured output, model, agent and checkpoint errors.
- ``ERROR_CATALOGUE``, ``ErrorCatalogueEntry`` and ``describe_error_catalogue``
  (``error_catalogue.py``): the explicit code-to-class map and its description.

Rules for users of this package:
- Raise only these classes (or a member package's own ``HarnessError`` subclasses, with
  their own code enum), always with a readable message and, where useful, a specific
  ``hint`` and ``details``.
- Catch an area base (for example ``ModelError``) to handle a whole area.

This package imports only the standard library. It does NOT translate third-party
exceptions; ``models`` and ``agents`` do that at their boundaries.
"""

from base_harness.errors.agent_errors import (
    AgentConfigurationError,
    AgentError,
    AgentIterationLimitError,
    DelegationError,
    GateError,
    RunContextError,
    ThreadIdMutationError,
)
from base_harness.errors.base_error import ErrorRecord, HarnessError
from base_harness.errors.checkpoint_errors import CheckpointError, CheckpointerUnavailableError
from base_harness.errors.configuration_errors import (
    ConfigurationError,
    ConfigurationFileNotFoundError,
    ConfigurationParseError,
    ConfigurationValidationError,
    EnvironmentVariableMissingError,
)
from base_harness.errors.error_catalogue import (
    ERROR_CATALOGUE,
    ErrorCatalogueEntry,
    describe_error_catalogue,
)
from base_harness.errors.error_codes import ErrorCode
from base_harness.errors.model_errors import (
    ModelAuthenticationError,
    ModelBudgetExceededError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelError,
    ModelNotFoundError,
    ModelOutputTruncatedError,
    ModelOverloadedError,
    ModelRateLimitError,
    ModelRefusalError,
    ModelRequestInvalidError,
    ModelResponseInvalidError,
)
from base_harness.errors.prompt_errors import (
    PromptError,
    PromptFormatError,
    PromptManifestError,
    PromptNotFoundError,
    PromptRenderError,
)
from base_harness.errors.skill_errors import (
    DuplicateSkillError,
    SkillError,
    SkillFormatError,
    SkillNotFoundError,
)
from base_harness.errors.structured_output_errors import (
    OutputModelError,
    StructuredOutputAttemptsExhaustedError,
    StructuredOutputError,
)
from base_harness.errors.tool_errors import (
    DuplicateToolError,
    ToolConfigurationError,
    ToolDefinitionError,
    ToolError,
    ToolExecutionError,
    ToolFailureLimitExceededError,
    ToolNotRegisteredError,
    ToolTimeoutError,
)

__all__ = [
    "ERROR_CATALOGUE",
    "AgentConfigurationError",
    "AgentError",
    "AgentIterationLimitError",
    "CheckpointError",
    "CheckpointerUnavailableError",
    "ConfigurationError",
    "ConfigurationFileNotFoundError",
    "ConfigurationParseError",
    "ConfigurationValidationError",
    "DelegationError",
    "DuplicateSkillError",
    "DuplicateToolError",
    "EnvironmentVariableMissingError",
    "ErrorCatalogueEntry",
    "ErrorCode",
    "ErrorRecord",
    "GateError",
    "HarnessError",
    "ModelAuthenticationError",
    "ModelBudgetExceededError",
    "ModelConnectionError",
    "ModelContextWindowExceededError",
    "ModelError",
    "ModelNotFoundError",
    "ModelOutputTruncatedError",
    "ModelOverloadedError",
    "ModelRateLimitError",
    "ModelRefusalError",
    "ModelRequestInvalidError",
    "ModelResponseInvalidError",
    "OutputModelError",
    "PromptError",
    "PromptFormatError",
    "PromptManifestError",
    "PromptNotFoundError",
    "PromptRenderError",
    "RunContextError",
    "SkillError",
    "SkillFormatError",
    "SkillNotFoundError",
    "StructuredOutputAttemptsExhaustedError",
    "StructuredOutputError",
    "ThreadIdMutationError",
    "ToolConfigurationError",
    "ToolDefinitionError",
    "ToolError",
    "ToolExecutionError",
    "ToolFailureLimitExceededError",
    "ToolNotRegisteredError",
    "ToolTimeoutError",
    "describe_error_catalogue",
]
