"""The Messages API parameters of one request: caching, thinking, effort and structured output.

Contract
--------
Public name:
- ``build_request_parameters(request: ModelRequest, *, native_model_identifier: str)
  -> dict[str, object]`` is pure. It returns:
  - ``model``: the native (wire) model id; ``max_tokens``: ``settings.max_tokens``;
  - ``system``: ``[{"type": "text", "text": request.system_prompt}]``, plus
    ``"cache_control": {"type": "ephemeral", "ttl": <time_to_live>}`` on that block when
    caching is enabled (the breakpoint covers the tools and the system prompt);
  - ``messages``: ``copy.deepcopy(list(request.messages))``, so the graph state is never
    touched;
  - ``tools`` and ``tool_choice: {"type": "auto"}``, only when ``request.tools`` is not
    empty (tool choice is never forced);
  - ``thinking: {"type": "adaptive"}`` when ``settings.thinking == "adaptive"``;
  - ``output_config``, holding ``"effort": settings.effort.value`` when effort is set and
    ``"format": {"type": "json_schema", "schema": dict(request.output_schema)}`` when
    ``output_schema`` is set; omitted when neither is set;
  - ``cache_control: {"type": "ephemeral", "ttl": <time_to_live>}`` at the top level when
    caching is enabled (automatic caching of the conversation tail).
  That makes at most 2 cache markers.

Inputs and outputs: ``ClaudeModelClient.call`` passes the result to the provider's
``messages.stream(**parameters)``.

Errors: none; invalid settings were rejected when they were validated.

This module does NOT call the API, read the run budget or translate errors.
"""

import copy

from base_harness.models.model_request import ModelRequest

# ---- Parameters ----


def build_request_parameters(
    request: ModelRequest, *, native_model_identifier: str
) -> dict[str, object]:
    """Return the Messages API parameters of ``request`` for ``native_model_identifier``."""
    settings = request.settings
    caching = settings.prompt_caching

    # ---- System prompt, with its cache breakpoint ----
    system_block: dict[str, object] = {"type": "text", "text": request.system_prompt}

    if caching.enabled:
        system_block["cache_control"] = {"type": "ephemeral", "ttl": caching.time_to_live}

    # ---- Model, output cap, system prompt and a copy of the messages ----
    parameters: dict[str, object] = {
        "model": native_model_identifier,
        "max_tokens": settings.max_tokens,
        "system": [system_block],
        "messages": copy.deepcopy(list(request.messages)),
    }

    # ---- Tools, never forced ----
    if request.tools:
        parameters["tools"] = list(request.tools)
        parameters["tool_choice"] = {"type": "auto"}

    # ---- Thinking ----
    if settings.thinking == "adaptive":
        parameters["thinking"] = {"type": "adaptive"}

    # ---- Output config: effort and structured output ----
    output_config: dict[str, object] = {}

    if settings.effort is not None:
        output_config["effort"] = settings.effort.value

    if request.output_schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": dict(request.output_schema)}

    if output_config:
        parameters["output_config"] = output_config

    # ---- Automatic caching of the conversation tail ----
    if caching.enabled:
        parameters["cache_control"] = {"type": "ephemeral", "ttl": caching.time_to_live}

    return parameters
