"""``TraceLine``, the unit of trace wording, and the two helpers every event family shares.

Contract
--------
Public names (internal to ``observability``; the trace description modules and
``trace_formatting.py`` are the users):
- ``TraceLine``: one line before verbosity, preview shortening and indentation:
  ``text`` (always shown); ``separator + preview + closing`` (appended at full verbosity
  when ``preview`` is not empty); ``full_only`` (shown only at full verbosity);
  ``boundary`` (an agent boundary, not indented as a body line).
- ``preview_line(label, preview) -> tuple[TraceLine, ...]``: a full-only
  ``<label>: <preview>`` line, or nothing when ``preview`` is empty.
- ``outcome_text(succeeded, error_code) -> str``: ``succeeded``, ``failed`` or
  ``failed (<error code>)``.

This module does NOT word any particular event (``trace_line_descriptions.py`` and
``trace_call_lines.py`` do) and raises nothing.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TraceLine:
    """One trace line before verbosity, preview shortening and indentation."""

    text: str
    preview: str = ""
    separator: str = ": "
    closing: str = ""
    full_only: bool = False
    boundary: bool = False


def preview_line(label: str, preview: str) -> tuple[TraceLine, ...]:
    """A full-only ``<label>: <preview>`` line, or nothing when the preview is empty."""
    if not preview:
        return ()

    return (TraceLine(label, preview, full_only=True),)


def outcome_text(succeeded: bool, error_code: str | None) -> str:
    """``succeeded``, ``failed`` or ``failed (<error code>)``."""
    if succeeded:
        return "succeeded"

    return "failed" if error_code is None else f"failed ({error_code})"
