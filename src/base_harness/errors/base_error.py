"""The root of the error hierarchy: ``HarnessError``.

Contract
--------
Public names:
- ``HarnessError(Exception)``: the base class of every error the library raises.
  - Class attributes, set by each concrete subclass: ``error_code`` (a ``StrEnum``
    member; ``ErrorCode`` in the library, a member package's own enum elsewhere),
    ``default_hint`` (``str | None``, default ``None``) and ``recoverable_by_model``
    (``bool``, default ``False``).
  - ``recoverable_by_model`` is True when the model can act on the error (retry the
    tool, shorten the output, try again), so the tool executor and delegation turn it
    into an error tool result. When False the error propagates and ends the run.
  - ``__init__(message, *, hint=None, details=None)`` stores ``message``, ``hint``
    (falling back to the class's ``default_hint`` when ``None``) and ``details`` (a copy,
    so later changes to the caller's mapping do not leak in).
  - ``str(error)`` is ``"[<code>] <message>"``.
  - ``render() -> str`` is a multi-line terminal message: ``Error [<code>]: <message>``,
    then ``Hint: <hint>`` when a hint exists, then one ``  <name>: <value>`` entry per
    detail, in insertion order. A multi-line value continues on lines indented by four
    spaces, so every entry stays visibly one detail.

Invariants:
- Subclasses only set ``error_code``, ``default_hint`` and ``recoverable_by_model``;
  they never override ``__init__``.
- ``HarnessError`` is abstract: instantiating a class that has no ``error_code`` raises
  ``TypeError``, like instantiating an abstract base class. An inherited code counts, so
  a member package may subclass a concrete error (``class X(ToolExecutionError)``) and
  keep its code, hint and ``recoverable_by_model``.
- This module imports the standard library only. It must not import
  ``base_harness.types`` (not even ``types.immutable_mapping``): any ``types`` import
  runs ``types/__init__.py``, which imports ``errors`` and would form an import cycle.

This module does NOT translate SDK or LangGraph exceptions (``models`` and ``agents`` do
that at their boundaries) and never logs.
"""

from collections.abc import Mapping
from enum import StrEnum
from typing import ClassVar

# ---- Base error ----


class HarnessError(Exception):
    """Base class of every error raised by the library; never raised directly."""

    error_code: ClassVar[StrEnum]
    default_hint: ClassVar[str | None] = None
    recoverable_by_model: ClassVar[bool] = False

    def __init__(
        self,
        message: str,
        *,
        hint: str | None = None,
        details: Mapping[str, object] | None = None,
    ) -> None:
        if not hasattr(type(self), "error_code"):
            raise TypeError(
                f"{type(self).__name__} has no error_code and cannot be raised; "
                "raise a concrete subclass from base_harness.errors instead."
            )

        super().__init__(message)

        self.message: str = message
        self.hint: str | None = hint if hint is not None else type(self).default_hint
        self.details: Mapping[str, object] = dict(details or {})

    def __str__(self) -> str:
        return f"[{self.error_code}] {self.message}"

    # ---- Presentation ----

    def render(self) -> str:
        """Return a readable multi-line message for terminals.

        Returns:
            ``Error [<code>]: <message>``, then ``Hint: <hint>`` when a hint exists, then
            one indented ``<name>: <value>`` entry per detail (continuation lines of a
            multi-line value are indented further).
        """
        lines = [f"Error [{self.error_code}]: {self.message}"]

        if self.hint is not None:
            lines.append(f"Hint: {self.hint}")

        for detail_name, detail_value in self.details.items():
            # splitlines() of an empty string is empty, so fall back to one empty line.
            value_lines = str(detail_value).splitlines() or [""]

            lines.append(f"  {detail_name}: {value_lines[0]}")
            lines.extend(f"    {continuation_line}" for continuation_line in value_lines[1:])

        return "\n".join(lines)
