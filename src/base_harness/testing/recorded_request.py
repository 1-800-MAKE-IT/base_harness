"""An immutable record of one HTTP request that reached the fake Claude server.

Contract
--------
- ``RecordedRequest``: frozen dataclass with ``method``, ``path`` (no query string),
  ``header_names`` (lowercased), ``authorization`` (the credential-free
  ``ParsedAuthorization`` of the first ``Authorization`` header, or ``None``), ``body``
  (the parsed JSON object, deep-frozen) and ``surface`` (see ``claude_surfaces``).
  Helpers:
  - ``authorization_scheme``: ``"AWS4-HMAC-SHA256"``, ``"Bearer"``, ``"x-api-key"``,
    ``"unrecognised"`` or ``None`` (no credentials);
  - ``model_identifier``: the body ``model``, or the URL-decoded path segment on
    ``bedrock_runtime``; ``None`` when absent;
  - ``is_streaming``: on ``bedrock_runtime``, whether the path ends with
    ``/invoke-with-response-stream``; elsewhere whether the body has
    ``"stream": true``;
  - ``system_text()``: the top-level ``system`` prompt as plain text (text blocks are
    joined with newlines); ``""`` when absent;
  - ``tool_names()``: the ``name`` of every tool definition, in request order;
  - ``messages()``: the ``messages`` list as a tuple of read-only mappings.
- ``build_recorded_request(...)``: builds a record from raw header pairs, parsing
  their credentials with ``authorization_parsing.parse_authentication`` (the parser the
  authentication check also uses).

Invariants
----------
- No header value is stored: of ``Authorization`` only the scheme name and the public
  SigV4 scope fields are kept, and an ``x-api-key`` only as its scheme, so no credential
  can leak through the journal.
- ``body`` is deep-frozen on construction (mappings become ``MappingProxyType``, lists
  become tuples, see ``frozen_json``) and ``header_names`` are lowercased, whoever
  builds the record.

This module does no HTTP parsing and no validation of the Messages API schema.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from base_harness.testing.authorization_parsing import (
    AuthorizationScheme,
    ParsedAuthorization,
    parse_authentication,
)
from base_harness.testing.claude_surfaces import (
    RUNTIME_STREAM_OPERATION,
    Surface,
    split_runtime_path,
)
from base_harness.testing.frozen_json import freeze_json_object

# ---- The record -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RecordedRequest:
    """One request as seen by the fake server; never holds credential values."""

    method: str
    path: str
    header_names: frozenset[str]
    authorization: ParsedAuthorization | None
    body: Mapping[str, object]
    surface: Surface

    def __post_init__(self) -> None:
        lowered_names = frozenset(name.lower() for name in self.header_names)
        object.__setattr__(self, "header_names", lowered_names)
        object.__setattr__(self, "body", freeze_json_object(self.body))

    @property
    def authorization_scheme(self) -> AuthorizationScheme | None:
        """The scheme of the first ``Authorization`` header, or ``None`` when absent."""
        return self.authorization.scheme if self.authorization is not None else None

    @property
    def model_identifier(self) -> str | None:
        """The model id from the body, or from the path on bedrock-runtime."""
        if self.surface == "bedrock_runtime":
            runtime_path = split_runtime_path(self.path)
            return runtime_path.model_identifier if runtime_path is not None else None

        model = self.body.get("model")
        if isinstance(model, str):
            return model

        return None

    @property
    def is_streaming(self) -> bool:
        """Whether the client asked for a streamed reply."""
        if self.surface == "bedrock_runtime":
            runtime_path = split_runtime_path(self.path)
            return runtime_path is not None and runtime_path.operation == RUNTIME_STREAM_OPERATION

        return self.body.get("stream") is True

    def system_text(self) -> str:
        """The top-level system prompt as plain text."""
        system = self.body.get("system")
        if isinstance(system, str):
            return system

        if not isinstance(system, tuple):
            return ""

        texts = [block.get("text") for block in system if isinstance(block, Mapping)]

        return "\n".join(text for text in texts if isinstance(text, str))

    def tool_names(self) -> tuple[str, ...]:
        """The names of the tool definitions sent with the request, in order."""
        tools = self.body.get("tools")
        if not isinstance(tools, tuple):
            return ()

        names = [tool.get("name") for tool in tools if isinstance(tool, Mapping)]

        return tuple(name for name in names if isinstance(name, str))

    def messages(self) -> tuple[Mapping[str, object], ...]:
        """The conversation messages sent with the request."""
        messages = self.body.get("messages")
        if not isinstance(messages, tuple):
            return ()

        return tuple(message for message in messages if isinstance(message, Mapping))


# ---- Construction from raw headers ----------------------------------------------------


def build_recorded_request(
    *,
    method: str,
    path: str,
    headers: Iterable[tuple[str, str]],
    body: Mapping[str, object],
    surface: Surface,
) -> RecordedRequest:
    """Build a record from raw header pairs, keeping no credential material.

    Args:
        method: The HTTP method, for example ``"POST"``.
        path: The request path without the query string.
        headers: The raw ``(name, value)`` header pairs.
        body: The parsed JSON request body.
        surface: Which surface the path belongs to.

    Returns:
        The immutable record.
    """
    header_pairs = tuple(headers)

    return RecordedRequest(
        method=method,
        path=path,
        header_names=frozenset(name for name, _value in header_pairs),
        authorization=parse_authentication(header_pairs),
        body=body,
        surface=surface,
    )
