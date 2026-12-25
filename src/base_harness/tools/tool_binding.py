"""Binding tools to an agent: names from the agent's YAML, each with its configuration object.

Contract
--------
Public names:
- ``ToolBindingSettings(HarnessSettings)``: one entry of an agent's ``tools`` list:
  ``name`` (required, a registered tool name) and ``configuration`` (the tool's
  configuration as plain YAML data, or ``None``: provided by the composition root, or
  ``NoConfiguration``).
- ``bind_tools(bindings, registry, *, provided_configurations) -> tuple[BoundTool, ...]``:
  for each binding, in order:
  - ``definition = registry.get(binding.name)`` (``ToolNotRegisteredError`` for an
    unknown name);
  - a configuration in ``provided_configurations`` (run-time values such as a database
    path, built by the composition root) is used as is. The YAML ``configuration`` must
    then be ``None``, otherwise ``ConfigurationError("Tool '<name>' is configured
    twice.")``; and the object must be an instance of the definition's
    ``configuration_model``, otherwise ``ConfigurationError("The configuration provided
    for tool '<name>' is not a <model name>.")``;
  - otherwise a ``None`` configuration is ``validate_settings({}, configuration_model)``,
    which works for ``NoConfiguration`` and for all-default models;
  - otherwise the YAML configuration is ``validate_settings(configuration,
    configuration_model)``; its ``pydantic.ValidationError`` propagates raw (L3);
  - a repeated tool name raises ``DuplicateToolError("Tool '<name>' is bound twice.")``.
  The bound tools come back in binding order.

Every error here is a setup error raised while the agent is built, never during a run.

This module does NOT register tools (``tool_registry.py``) or run them
(``agent_tool.py``).
"""

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field, JsonValue

from base_harness.config import HarnessSettings, validate_settings
from base_harness.errors import ConfigurationError, DuplicateToolError
from base_harness.tools.agent_tool import BoundTool
from base_harness.tools.tool_registry import ToolRegistry
from base_harness.types import ToolName, ToolNameField

# ---- Settings ----


class ToolBindingSettings(HarnessSettings):
    """One entry of an agent's tools list: a registered tool name and its configuration."""

    name: ToolNameField = Field(description="A registered tool name.")
    configuration: dict[str, JsonValue] | None = Field(
        default=None,
        description=(
            "The tool's configuration; None: provided by the composition root, or NoConfiguration."
        ),
    )


# ---- Binding ----


def bind_tools(
    bindings: Sequence[ToolBindingSettings],
    registry: ToolRegistry,
    *,
    provided_configurations: Mapping[ToolName, BaseModel],
) -> tuple[BoundTool, ...]:
    """Bind each named tool to its configuration object, in binding order (see the contract).

    Raises:
        ToolNotRegisteredError: A binding names a tool that is not registered.
        ConfigurationError: A tool is configured twice, or a provided configuration has
            the wrong model.
        pydantic.ValidationError: A YAML configuration does not match the tool's model.
        DuplicateToolError: A tool name is bound twice.
    """
    bound_tools: list[BoundTool] = []
    bound_names: set[str] = set()

    for binding in bindings:
        name = binding.name
        definition = registry.get(name)
        configuration_model = definition.configuration_model

        # ---- The configuration: provided, all defaults, or from the YAML ----
        if name in provided_configurations:
            if binding.configuration is not None:
                raise ConfigurationError(f"Tool '{name}' is configured twice.")

            configuration = provided_configurations[ToolName(name)]

            if not isinstance(configuration, configuration_model):
                raise ConfigurationError(
                    f"The configuration provided for tool '{name}' is not a "
                    f"{configuration_model.__name__}."
                )

        elif binding.configuration is None:
            configuration = validate_settings({}, configuration_model)

        else:
            configuration = validate_settings(binding.configuration, configuration_model)

        # ---- One binding per name ----
        if name in bound_names:
            raise DuplicateToolError(f"Tool '{name}' is bound twice.")

        bound_names.add(name)
        bound_tools.append(BoundTool(definition, configuration))

    return tuple(bound_tools)
