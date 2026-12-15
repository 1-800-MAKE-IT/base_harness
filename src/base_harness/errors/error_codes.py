"""The stable error codes of the library: one ``ErrorCode`` member per concrete error class.

Contract
--------
Public names:
- ``ErrorCode(StrEnum)``: one member per concrete error class in ``base_harness.errors``.

Value rules (checked by the unit tests):
- Every value is dotted and lowercase: ``<area>.<condition>``, for example
  ``configuration.file_not_found``. The area names the module that defines the class
  (``configuration_errors.py`` -> ``configuration``).
- Every member name is its value upper-cased with ``.`` replaced by ``_``.
- The base class of each area uses ``<area>.error``, except ``ConfigurationError``,
  whose code is ``configuration.invalid``.

Invariants:
- Values are stable public identifiers that appear in logs, events and metrics. Never
  reuse or rename a value; add a new member instead.

This module does NOT map codes to classes (``error_catalogue.py`` does) and defines no
exception classes.
"""

from enum import StrEnum


class ErrorCode(StrEnum):
    """Stable, dotted identifiers for every concrete error class in the library."""

    # ---- Configuration ----
    CONFIGURATION_INVALID = "configuration.invalid"
    CONFIGURATION_FILE_NOT_FOUND = "configuration.file_not_found"
    CONFIGURATION_PARSE_FAILED = "configuration.parse_failed"
    CONFIGURATION_VALIDATION_FAILED = "configuration.validation_failed"
    CONFIGURATION_ENVIRONMENT_VARIABLE_MISSING = "configuration.environment_variable_missing"

    # ---- Prompts ----
    PROMPT_ERROR = "prompt.error"
    PROMPT_NOT_FOUND = "prompt.not_found"
    PROMPT_FORMAT_INVALID = "prompt.format_invalid"
    PROMPT_RENDER_FAILED = "prompt.render_failed"
    PROMPT_MANIFEST_INVALID = "prompt.manifest_invalid"

    # ---- Skills ----
    SKILL_ERROR = "skill.error"
    SKILL_NOT_FOUND = "skill.not_found"
    SKILL_FORMAT_INVALID = "skill.format_invalid"
    SKILL_DUPLICATE = "skill.duplicate"

    # ---- Tools ----
    TOOL_ERROR = "tool.error"
    TOOL_NOT_REGISTERED = "tool.not_registered"
    TOOL_DUPLICATE = "tool.duplicate"
    TOOL_DEFINITION_INVALID = "tool.definition_invalid"
    TOOL_CONFIGURATION_INVALID = "tool.configuration_invalid"
    TOOL_EXECUTION_FAILED = "tool.execution_failed"
    TOOL_TIMEOUT = "tool.timeout"
    TOOL_FAILURE_LIMIT_EXCEEDED = "tool.failure_limit_exceeded"

    # ---- Structured output ----
    STRUCTURED_OUTPUT_ERROR = "structured_output.error"
    STRUCTURED_OUTPUT_ATTEMPTS_EXHAUSTED = "structured_output.attempts_exhausted"
    STRUCTURED_OUTPUT_OUTPUT_MODEL_INVALID = "structured_output.output_model_invalid"

    # ---- Models ----
    MODEL_ERROR = "model.error"
    MODEL_AUTHENTICATION_FAILED = "model.authentication_failed"
    MODEL_NOT_FOUND = "model.not_found"
    MODEL_REQUEST_INVALID = "model.request_invalid"
    MODEL_RATE_LIMITED = "model.rate_limited"
    MODEL_OVERLOADED = "model.overloaded"
    MODEL_CONNECTION_FAILED = "model.connection_failed"
    MODEL_REFUSED = "model.refused"
    MODEL_OUTPUT_TRUNCATED = "model.output_truncated"
    MODEL_RESPONSE_INVALID = "model.response_invalid"
    MODEL_BUDGET_EXCEEDED = "model.budget_exceeded"
    MODEL_CONTEXT_WINDOW_EXCEEDED = "model.context_window_exceeded"

    # ---- Agents ----
    AGENT_ERROR = "agent.error"
    AGENT_ITERATION_LIMIT_EXCEEDED = "agent.iteration_limit_exceeded"
    AGENT_CONFIGURATION_INVALID = "agent.configuration_invalid"
    AGENT_GATE_FAILED = "agent.gate_failed"
    AGENT_DELEGATION_FAILED = "agent.delegation_failed"
    AGENT_THREAD_ID_MUTATION = "agent.thread_id_mutation"
    AGENT_RUN_CONTEXT_INVALID = "agent.run_context_invalid"

    # ---- Checkpointing ----
    CHECKPOINT_ERROR = "checkpoint.error"
    CHECKPOINT_CHECKPOINTER_UNAVAILABLE = "checkpoint.checkpointer_unavailable"
