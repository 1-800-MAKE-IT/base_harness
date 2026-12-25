"""Unit tests for ``ToolRegistry`` and ``bind_tools``.

Contract under test
-------------------
- A registry rejects a repeated name with ``DuplicateToolError``.
- ``get`` of an unknown name raises ``ToolNotRegisteredError``, with the sorted
  registered names in its ``registered_tool_names`` detail.
- A YAML ``configuration`` is validated into the tool's configuration model.
- A configuration provided by the composition root is used as is, and a binding that
  also has a YAML configuration raises ``ConfigurationError``.
- A YAML configuration that does not match the model raises the raw
  ``pydantic.ValidationError`` (L3).

The configuration a bound tool received is observed through its output: the test tool
greets with its configured greeting.
"""

import dataclasses

import pytest
from langchain_core.runnables import RunnableConfig
from pydantic import Field, ValidationError

from base_harness.config import HarnessDataModel, HarnessSettings, validate_yaml_text
from base_harness.errors import ConfigurationError, DuplicateToolError, ToolNotRegisteredError
from base_harness.tools import (
    ToolBindingSettings,
    ToolDefinition,
    ToolOutcome,
    ToolRegistry,
    bind_tools,
)
from base_harness.types import ToolName

GREET = ToolName("greet")


# ---- Test tool ----


class GreetingArguments(HarnessDataModel):
    name: str = Field(description="Who to greet.")


class GreetingConfiguration(HarnessSettings):
    greeting: str = Field(default="Hello", description="The greeting word.")


def greet(arguments: GreetingArguments, configuration: GreetingConfiguration) -> str:
    return f"{configuration.greeting}, {arguments.name}!"


GREET_TOOL = ToolDefinition(
    name=GREET,
    description="Greet someone.",
    arguments_model=GreetingArguments,
    configuration_model=GreetingConfiguration,
    function=greet,
)
REGISTRY = ToolRegistry([GREET_TOOL])


# ---- Registry ----


def test_duplicate_registration_raises() -> None:
    with pytest.raises(DuplicateToolError, match=r"Tool 'greet' is registered twice\."):
        ToolRegistry([GREET_TOOL, GREET_TOOL])


def test_unknown_name_raises_tool_not_registered() -> None:
    farewell_tool = dataclasses.replace(GREET_TOOL, name=ToolName("farewell"))
    registry = ToolRegistry([GREET_TOOL, farewell_tool])

    with pytest.raises(
        ToolNotRegisteredError, match=r"Tool 'missing' is not registered\."
    ) as raised:
        registry.get("missing")

    assert raised.value.details == {"registered_tool_names": "farewell, greet"}


# ---- Binding ----


async def test_yaml_configuration_validates_into_the_tools_model() -> None:
    binding = validate_yaml_text(
        "name: greet\nconfiguration:\n  greeting: Hi\n", ToolBindingSettings
    )

    [bound_tool] = bind_tools([binding], REGISTRY, provided_configurations={})

    outcome = await bound_tool.invoke({"name": "Ada"}, RunnableConfig())
    assert outcome == ToolOutcome("Hi, Ada!", is_error=False)


async def test_provided_configuration_is_used_and_a_double_configuration_raises() -> None:
    provided = {GREET: GreetingConfiguration(greeting="Hey")}

    [bound_tool] = bind_tools(
        [ToolBindingSettings(name=GREET)], REGISTRY, provided_configurations=provided
    )

    outcome = await bound_tool.invoke({"name": "Ada"}, RunnableConfig())
    assert outcome == ToolOutcome("Hey, Ada!", is_error=False)

    configured_twice = ToolBindingSettings(name=GREET, configuration={"greeting": "Hi"})
    with pytest.raises(ConfigurationError, match=r"Tool 'greet' is configured twice\."):
        bind_tools([configured_twice], REGISTRY, provided_configurations=provided)


def test_bad_yaml_configuration_raises_validation_error() -> None:
    binding = validate_yaml_text(
        "name: greet\nconfiguration:\n  greeting: 5\n", ToolBindingSettings
    )

    with pytest.raises(ValidationError, match="greeting"):
        bind_tools([binding], REGISTRY, provided_configurations={})
