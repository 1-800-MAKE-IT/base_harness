"""Shared custom types: identifiers, token usage, conversation messages and tool calls.

Contract
--------
This package re-exports, from its modules:
- ``identifiers.py``: the ``NewType`` identifiers (``ThreadId``, ``AgentName``,
  ``ToolName``, ``ToolCallIdentifier``, ``ModelIdentifier``, ``PromptName``,
  ``SkillName``, ``RunIdentifier``, ``InvocationIdentifier``), ``new_thread_id``,
  ``new_run_identifier``, ``new_invocation_identifier``, ``validate_agent_name``,
  ``validate_tool_name``, ``validate_model_identifier`` and the Pydantic field aliases
  ``AgentNameField``, ``ToolNameField`` and ``ModelIdentifierField``.
- ``usage.py``: ``TokenUsage``, ``TokenUsageDict`` and the reducer
  ``add_token_usage_dicts``.
- ``messages.py``: ``ConversationMessage``, ``ContentBlockParameter`` and the message
  helpers ``user_text_message``, ``tool_result_block``, ``user_tool_results_message``
  and ``text_of_message``.
- ``tool_calls.py``: ``ToolCall`` and ``tool_calls_in_message``.
- ``enumerations.py``: ``EffortLevel`` and ``TraceVerbosity`` (their only definition).
- ``immutable_mapping.py``: ``ImmutableMapping`` (read-only, hashable, deepcopy- and
  pickle-safe; it imports nothing from ``base_harness``).

This package imports only the standard library, ``pydantic``, ``anthropic.types`` and
``base_harness.errors``. It holds no state and does no I/O.
"""

from base_harness.types.enumerations import EffortLevel, TraceVerbosity
from base_harness.types.identifiers import (
    AgentName,
    AgentNameField,
    InvocationIdentifier,
    ModelIdentifier,
    ModelIdentifierField,
    PromptName,
    RunIdentifier,
    SkillName,
    ThreadId,
    ToolCallIdentifier,
    ToolName,
    ToolNameField,
    new_invocation_identifier,
    new_run_identifier,
    new_thread_id,
    validate_agent_name,
    validate_model_identifier,
    validate_tool_name,
)
from base_harness.types.immutable_mapping import ImmutableMapping
from base_harness.types.messages import (
    ContentBlockParameter,
    ConversationMessage,
    text_of_message,
    tool_result_block,
    user_text_message,
    user_tool_results_message,
)
from base_harness.types.tool_calls import ToolCall, tool_calls_in_message
from base_harness.types.usage import TokenUsage, TokenUsageDict, add_token_usage_dicts

__all__ = [
    "AgentName",
    "AgentNameField",
    "ContentBlockParameter",
    "ConversationMessage",
    "EffortLevel",
    "ImmutableMapping",
    "InvocationIdentifier",
    "ModelIdentifier",
    "ModelIdentifierField",
    "PromptName",
    "RunIdentifier",
    "SkillName",
    "ThreadId",
    "TokenUsage",
    "TokenUsageDict",
    "ToolCall",
    "ToolCallIdentifier",
    "ToolName",
    "ToolNameField",
    "TraceVerbosity",
    "add_token_usage_dicts",
    "new_invocation_identifier",
    "new_run_identifier",
    "new_thread_id",
    "text_of_message",
    "tool_calls_in_message",
    "tool_result_block",
    "user_text_message",
    "user_tool_results_message",
    "validate_agent_name",
    "validate_model_identifier",
    "validate_tool_name",
]
