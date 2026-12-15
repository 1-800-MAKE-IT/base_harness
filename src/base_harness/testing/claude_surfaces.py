"""The three wire surfaces through which the real SDK reaches Claude, told apart by path.

Contract
--------
- ``Surface``: ``"anthropic"`` (the Anthropic API, ``AsyncAnthropic``),
  ``"bedrock_mantle"`` (Bedrock's Messages-compatible endpoint,
  ``AsyncAnthropicBedrockMantle``) or ``"bedrock_runtime"`` (Bedrock's InvokeModel API,
  ``AsyncAnthropicBedrock``).
- ``SURFACES``: every surface, in that order (for parametrised tests).
- ``base_path_for(surface) -> str``: the path a client's base URL ends with on that
  surface: ``""`` for ``anthropic`` and ``bedrock_runtime``, ``"/anthropic"`` for
  ``bedrock_mantle`` (the real Mantle base URL is
  ``https://bedrock-mantle.{region}.api.aws/anthropic``).
- ``split_runtime_path(path) -> RuntimePath | None``: splits
  ``/model/{model}/{operation}`` into the URL-decoded model id and the operation;
  ``None`` when the path has another shape.

Errors
------
- ``InvalidSimulationError`` from ``base_path_for`` for an unknown surface name.

Invariants
----------
- A request's surface depends on its path only, never on its authentication: the
  Anthropic API and Mantle share the ``/v1/messages`` suffix and both accept
  ``Authorization: Bearer``.

This module does no routing decisions and no HTTP (see ``request_routing``).
"""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal
from urllib.parse import unquote

from base_harness.testing.testing_errors import InvalidSimulationError

type Surface = Literal["anthropic", "bedrock_mantle", "bedrock_runtime"]

SURFACES: tuple[Surface, ...] = ("anthropic", "bedrock_mantle", "bedrock_runtime")

MESSAGES_PATH = "/v1/messages"
COUNT_TOKENS_PATH = "/v1/messages/count_tokens"
MANTLE_BASE_PATH = "/anthropic"
RUNTIME_PATH_PREFIX = "/model/"
RUNTIME_INVOKE_OPERATION = "invoke"
RUNTIME_STREAM_OPERATION = "invoke-with-response-stream"

BASE_PATH_BY_SURFACE = MappingProxyType(
    {
        "anthropic": "",
        "bedrock_mantle": MANTLE_BASE_PATH,
        "bedrock_runtime": "",
    }
)


# ---- Base paths -------------------------------------------------------------------------


def base_path_for(surface: Surface) -> str:
    """The path a client's base URL ends with on ``surface``."""
    base_path = BASE_PATH_BY_SURFACE.get(surface)
    if base_path is None:
        raise InvalidSimulationError(
            f"Unknown surface {surface!r}; expected one of {', '.join(SURFACES)}."
        )

    return base_path


# ---- bedrock-runtime paths ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RuntimePath:
    """The parts of a ``/model/{model}/{operation}`` path."""

    model_identifier: str
    operation: str


def split_runtime_path(path: str) -> RuntimePath | None:
    """Split a bedrock-runtime path; ``None`` when ``path`` has another shape.

    Args:
        path: The request path without query string.

    Returns:
        The URL-decoded model id and the operation, or ``None``.
    """
    if not path.startswith(RUNTIME_PATH_PREFIX):
        return None

    encoded_model, separator, operation = path.removeprefix(RUNTIME_PATH_PREFIX).partition("/")
    if not encoded_model or not separator:
        return None

    return RuntimePath(model_identifier=unquote(encoded_model), operation=operation)
