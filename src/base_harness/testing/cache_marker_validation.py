"""Validate the ``cache_control`` breakpoints of a Messages API request body.

Contract
--------
``find_cache_marker_violations(body) -> list[str]`` collects every non-null
``cache_control`` in prompt order: tool definitions, ``system`` blocks, message
content blocks (a ``tool_result``'s own marker, then the markers of the blocks nested
in its ``content``), and last a top-level ``cache_control`` (automatic caching marks
the end of the prompt). It reports:
- more than 4 markers in total (the message lists where they are);
- a marker with ``ttl: "1h"`` after one with the default ``ttl: "5m"`` (1-hour
  entries must come before 5-minute entries); reported once, at the first offender.
  A marker without a ``ttl`` (or that is not an object) counts as ``"5m"``.

Invariants
----------
- Pure; never raises on odd shapes. String ``system`` or message content carries no
  markers; non-object entries are skipped.

Other request rules live in ``request_parameter_validation`` and the conversation
validators; ``messages_protocol_validation`` combines them all.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from base_harness.testing.conversation_turns import json_sequence

MAXIMUM_CACHE_MARKERS = 4
DEFAULT_TIME_TO_LIVE = "5m"
LONG_TIME_TO_LIVE = "1h"


@dataclass(frozen=True, slots=True)
class CacheMarker:
    """One ``cache_control`` breakpoint and where it sits in the request."""

    location: str
    time_to_live: str


# ---- Rules -----------------------------------------------------------------------------


def find_cache_marker_violations(body: Mapping[str, object]) -> list[str]:
    """Return one message per cache marker violation in ``body``."""
    markers = _markers_in_prompt_order(body)
    violations: list[str] = []

    if len(markers) > MAXIMUM_CACHE_MARKERS:
        locations = ", ".join(marker.location for marker in markers)
        violations.append(
            f"{len(markers)} cache_control markers found ({locations}); at most "
            f"{MAXIMUM_CACHE_MARKERS} are allowed."
        )

    first_short_marker: CacheMarker | None = None

    for marker in markers:
        if marker.time_to_live != LONG_TIME_TO_LIVE:
            if first_short_marker is None:
                first_short_marker = marker
            continue

        if first_short_marker is not None:
            violations.append(
                f"cache_control at {marker.location} has ttl '1h' but comes after a ttl '5m' "
                f"marker at {first_short_marker.location}; 1-hour entries must come before "
                "5-minute entries."
            )
            break

    return violations


# ---- Collection ------------------------------------------------------------------------


def _markers_in_prompt_order(body: Mapping[str, object]) -> list[CacheMarker]:
    """Every cache marker of the request, in prompt order."""
    markers: list[CacheMarker] = []

    _collect(markers, body.get("tools"), "tools")
    _collect(markers, body.get("system"), "system")

    for message_index, message in enumerate(json_sequence(body.get("messages")) or ()):
        if not isinstance(message, Mapping):
            continue

        for block_index, block in enumerate(json_sequence(message.get("content")) or ()):
            if not isinstance(block, Mapping):
                continue

            block_location = f"messages[{message_index}].content[{block_index}]"
            _add_marker(markers, block, block_location)

            if block.get("type") == "tool_result":
                _collect(markers, block.get("content"), f"{block_location}.content")

    top_level = body.get("cache_control")
    if top_level is not None:
        markers.append(CacheMarker("top-level cache_control", _time_to_live(top_level)))

    return markers


def _collect(markers: list[CacheMarker], value: object, location: str) -> None:
    """Append the markers of the blocks of a JSON array, located as ``location[i]``."""
    for index, block in enumerate(json_sequence(value) or ()):
        if isinstance(block, Mapping):
            _add_marker(markers, block, f"{location}[{index}]")


def _add_marker(markers: list[CacheMarker], block: Mapping[str, object], location: str) -> None:
    """Append the marker of one block, when it has a non-null ``cache_control``."""
    cache_control = block.get("cache_control")

    if cache_control is not None:
        markers.append(CacheMarker(location, _time_to_live(cache_control)))


def _time_to_live(cache_control: object) -> str:
    """The ``ttl`` of a marker; ``"5m"`` when absent or malformed."""
    if isinstance(cache_control, Mapping):
        return str(cache_control.get("ttl", DEFAULT_TIME_TO_LIVE))

    return DEFAULT_TIME_TO_LIVE
