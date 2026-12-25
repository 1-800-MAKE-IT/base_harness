"""Unit tests for ``ToolRegistry`` and ``bind_tools``.

Contract under test
-------------------
- A definition rejects an invalid tool name.
- A registry rejects a repeated name with ``DuplicateToolError``.
- ``get`` of an unknown name raises ``ToolNotRegisteredError``, with the sorted
  registered names in its ``registered_tool_names`` detail.
- A YAML ``configuration`` is validated into the tool's configuration model.
- A configuration provided by the composition root is used as is, and a tool with neither
  gets its model's defaults; the tools come back in binding order.
- A provided configuration of the wrong model, or one next to a YAML configuration, raises
  ``ConfigurationError``.
- A YAML configuration that does not match the model raises the raw
  ``pydantic.ValidationError`` (L3).

The configuration a bound tool received is observed through its output: the test tool
greets with its configured greeting.
"""

import dataclasses
import re

import pytest
from langchain_core.runnables import RunnableConfig
from pydantic import Field, JsonValue, ValidationError

from base_harness.config import HarnessDataModel, HarnessSettings, validate_yaml_text
from base_harness.errors import ConfigurationError, DuplicateToolError, ToolNotRegisteredError
from base_harness.tools import (
    NoConfiguration,
    ToolBindingSettings,
    ToolDefinition,
    ToolOutcome,
    ToolRegistry,
    bind_tools,
)
from base_harness.types import ToolName

GREET = ToolName("greet")
FAREWELL = ToolName("farewell")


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
REGISTRY = ToolRegistry([GREET_TOOL, dataclasses.replace(GREET_TOOL, name=FAREWELL)])


# ---- Registry ----


def test_duplicate_registration_raises() -> None:
    with pytest.raises(DuplicateToolError, match=r"Tool 'greet' is registered twice\."):
        ToolRegistry([GREET_TOOL, GREET_TOOL])


def test_a_definition_with_an_invalid_name_raises() -> None:
    with pytest.raises(ConfigurationError, match="Invalid tool name"):
        dataclasses.replace(GREET_TOOL, name=ToolName("Greet-Someone"))


def test_unknown_name_raises_tool_not_registered() -> None:
    with pytest.raises(
        ToolNotRegisteredError, match=r"Tool 'missing' is not registered\."
    ) as raised:
        REGISTRY.get("missing")

    assert raised.value.details == {"registered_tool_names": "farewell, greet"}


# ---- Binding ----


async def test_yaml_configuration_validates_into_the_tools_model() -> None:
    binding = validate_yaml_text(
        "name: greet\nconfiguration:\n  greeting: Hi\n", ToolBindingSettings
    )

    [bound_tool] = bind_tools([binding], REGISTRY, provided_configurations={})

    outcome = await bound_tool.invoke({"name": "Ada"}, RunnableConfig())
    assert outcome == ToolOutcome("Hi, Ada!", is_error=False)


async def test_provided_or_default_configuration_is_used_in_binding_order() -> None:
    bindings = [ToolBindingSettings(name=GREET), ToolBindingSettings(name=FAREWELL)]
    provided = {GREET: GreetingConfiguration(greeting="Hey")}

    bound_tools = bind_tools(bindings, REGISTRY, provided_configurations=provided)

    outcomes = [await tool.invoke({"name": "Ada"}, RunnableConfig()) for tool in bound_tools]
    assert [outcome.content for outcome in outcomes] == ["Hey, Ada!", "Hello, Ada!"]


@pytest.mark.parametrize(
    ("yaml_configuration", "provided", "message"),
    [
        ({"greeting": "Hi"}, GreetingConfiguration(), "Tool 'greet' is configured twice."),
        (None, NoConfiguration(), "for tool 'greet' is not a GreetingConfiguration."),
    ],
    ids=["configured_twice", "wrong_model"],
)
def test_an_unusable_provided_configuration_raises(
    yaml_configuration: dict[str, JsonValue] | None, provided: HarnessSettings, message: str
) -> None:
    binding = ToolBindingSettings(name=GREET, configuration=yaml_configuration)

    with pytest.raises(ConfigurationError, match=re.escape(message)):
        bind_tools([binding], REGISTRY, provided_configurations={GREET: provided})


def test_bad_yaml_configuration_raises_validation_error() -> None:
    binding = validate_yaml_text(
        "name: greet\nconfiguration:\n  greeting: 5\n", ToolBindingSettings
    )

    with pytest.raises(ValidationError, match="greeting"):
        bind_tools([binding], REGISTRY, provided_configurations={})
