"""Short, single-line previews of text and mappings for events and trace lines.

Contract
--------
Public names:
- ``preview_text(text: str, limit: int) -> str``: collapses every whitespace run
  (newlines and tabs included) into one space, strips both ends, and returns the result
  when it has at most ``limit`` characters. A longer result is cut to ``limit - 1``
  characters (trailing whitespace dropped) followed by ``"…"``, so a preview never
  exceeds ``limit`` characters.
- ``preview_mapping(mapping: Mapping[str, object], limit: int) -> str``: the mapping as
  single-line JSON with sorted keys and non-ASCII characters kept (the
  ``{"query": "SELECT ..."}`` form shown in the trace format), then shortened with
  ``preview_text``. Nested mappings (``ImmutableMapping`` included) become JSON objects;
  any other value JSON cannot represent becomes its ``str()``: a preview is a lossy,
  human-readable view, never data to parse.

Inputs: ``limit`` comes from ``ObservabilitySettings.max_preview_characters`` through
``EventDispatcher.preview``, the one place emitters shorten text.

Errors: ``ConfigurationError`` when ``limit`` is below 1, since no preview fits.

Invariants: pure functions; deterministic output (sorted keys), no I/O, no state.

This module does NOT decide which texts are previewed (emitting sites do) and does NOT
redact secrets: callers never put secrets into events.
"""

import json
from collections.abc import Mapping

from base_harness.errors import ConfigurationError

_ELLIPSIS = "…"

# ---- Text ----


def preview_text(text: str, limit: int) -> str:
    """Return ``text`` on one line, cut to at most ``limit`` characters with ``"…"``.

    Raises:
        ConfigurationError: ``limit`` is below 1.
    """
    if limit < 1:
        raise ConfigurationError(
            f"A preview limit must be at least 1 character, not {limit}.",
            hint="Set `max_preview_characters` (observability settings) to 1 or more.",
        )

    single_line = " ".join(text.split())

    if len(single_line) <= limit:
        return single_line

    kept_text = single_line[: limit - 1].rstrip()

    return kept_text + _ELLIPSIS


# ---- Mappings ----


def preview_mapping(mapping: Mapping[str, object], limit: int) -> str:
    """Return ``mapping`` as sorted single-line JSON, cut like ``preview_text``.

    Raises:
        ConfigurationError: ``limit`` is below 1.
    """
    json_text = json.dumps(
        dict(mapping),
        sort_keys=True,
        ensure_ascii=False,
        default=_jsonable_fallback,
    )

    return preview_text(json_text, limit)


def _jsonable_fallback(value: object) -> object:
    """Serialise a nested mapping as an object and anything else JSON lacks as ``str``."""
    if isinstance(value, Mapping):
        return dict(value)

    return str(value)
