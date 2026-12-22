"""Strict validation of tool arguments, with readable feedback the model can act on.

Contract
--------
This is the one self-healing rule for tool arguments and for ``emit_output``: invalid
arguments go back to the model as feedback text instead of ending the run.

Public name (generic over a PEP 695 type parameter ``ModelT`` bound to ``BaseModel``):
- ``validate_tool_arguments(arguments, model) -> ModelT | str``:
  - validates with ``model.model_validate_json(json.dumps(dict(arguments)),
    strict=True)`` and returns the validated model;
  - on ``pydantic.ValidationError`` it returns the feedback text instead:
    ``"The arguments are invalid:"``, then one ``"- <loc>: <msg>"`` line per error,
    then ``"Fix them and call the tool again."``, joined by newlines. ``<loc>`` is the
    error's location joined with dots (``rows.0.name``), or ``(root)`` when the location
    is empty.

Inputs: ``arguments`` is the tool call's input mapping, as the model sent it.
``dict()`` is needed because ``ToolCall.arguments`` is a shallow ``ImmutableMapping``,
which ``json.dumps`` rejects; its nested values are plain JSON.

Invariants:
- Strict JSON mode, as for settings: nothing is coerced (``"3"`` is not an int).
- The feedback holds each error's location and Pydantic's message, nothing else.

This module does NOT run tools or build tool results; ``agent_tool.py`` turns the
feedback into an error outcome.
"""

import json
from collections.abc import Mapping

from pydantic import BaseModel, ValidationError

# ---- Validation ----


def validate_tool_arguments[ModelT: BaseModel](
    arguments: Mapping[str, object],
    model: type[ModelT],
) -> ModelT | str:
    """Return ``arguments`` validated into ``model``, or the feedback text when invalid."""
    try:
        return model.model_validate_json(json.dumps(dict(arguments)), strict=True)
    except ValidationError as error:
        return _feedback_text(error)


# ---- Feedback ----


def _feedback_text(error: ValidationError) -> str:
    """The header, one ``- <loc>: <msg>`` line per error, then the footer."""
    error_lines: list[str] = []

    for error_details in error.errors():
        location = ".".join(str(part) for part in error_details["loc"])

        error_lines.append(f"- {location or '(root)'}: {error_details['msg']}")

    return "\n".join(
        ["The arguments are invalid:", *error_lines, "Fix them and call the tool again."]
    )
