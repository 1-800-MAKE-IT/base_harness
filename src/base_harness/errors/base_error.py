"""The root of the error hierarchy: ``HarnessError``, plus ``ErrorRecord`` for logs and events.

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
    (falling back to the class's ``default_hint`` when ``None``) and ``details`` (a copy
    wrapped in a read-only ``MappingProxyType``).
  - Instances survive ``copy.copy``, ``copy.deepcopy`` and ``pickle`` (LangGraph
    checkpoints and copies values), keeping class, message, hint and details.
    ``__reduce__`` rebuilds the error through ``__init__`` from a plain-dict copy of
    the details, then restores any other instance attribute (for example
    ``__notes__``). A pickled error's class must be importable, as for any pickle.
  - ``str(error)`` is ``"[<code>] <message>"``.
  - ``render() -> str`` is a multi-line terminal message: ``Error [<code>]: <message>``,
    then ``Hint: <hint>`` when a hint exists, then one ``  <name>: <value>`` entry per
    detail, in insertion order. A multi-line value continues on lines indented by four
    spaces, so every entry stays visibly one detail.
  - ``to_record() -> ErrorRecord`` gives a plain dict for logs and events.
- ``ErrorRecord``: TypedDict ``{error_code, error_type, message, hint, details}``. The
  code is the plain string value, the type is the class name, and every detail value is
  stringified with ``str()``.

Invariants:
- Subclasses only set ``error_code``, ``default_hint`` and ``recoverable_by_model``;
  they never override ``__init__``.
- ``details`` cannot be changed after construction (the mapping is read-only and holds
  a copy, so later changes to the caller's mapping do not leak in).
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

from collections.abc import Callable, Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Any, ClassVar, TypedDict

# Attributes that __init__ sets from its arguments; __reduce__ passes them as arguments.
_CONSTRUCTOR_ATTRIBUTE_NAMES = frozenset({"message", "hint", "details"})

# ---- Log record shape ----


class ErrorRecord(TypedDict):
    """A plain, JSON-ready description of a ``HarnessError`` for logs and events."""

    error_code: str
    error_type: str
    message: str
    hint: str | None
    details: dict[str, str]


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

        copied_details: dict[str, object] = dict(details) if details is not None else {}
        self.details: Mapping[str, object] = MappingProxyType(copied_details)

    def __str__(self) -> str:
        return f"[{self.error_code}] {self.message}"

    # ---- Copying and pickling ----

    def __reduce__(
        self,
    ) -> tuple[Callable[..., "HarnessError"], tuple[object, ...], dict[str, Any]]:
        # A MappingProxyType cannot be pickled or deep-copied, so hand over a plain dict
        # and let __init__ wrap it again. BaseException.__setstate__ then restores the
        # remaining instance attributes, such as notes added with add_note().
        constructor_arguments = (type(self), self.message, self.hint, dict(self.details))

        other_attributes = {
            attribute_name: attribute_value
            for attribute_name, attribute_value in self.__dict__.items()
            if attribute_name not in _CONSTRUCTOR_ATTRIBUTE_NAMES
        }

        return (_rebuild_harness_error, constructor_arguments, other_attributes)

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

    def to_record(self) -> ErrorRecord:
        """Return a plain dict describing this error, with every detail stringified.

        Returns:
            An ``ErrorRecord`` safe to serialise as JSON.
        """
        stringified_details = {
            detail_name: str(detail_value) for detail_name, detail_value in self.details.items()
        }

        return ErrorRecord(
            error_code=str(self.error_code),
            error_type=type(self).__name__,
            message=self.message,
            hint=self.hint,
            details=stringified_details,
        )


# ---- Unpickling ----


def _rebuild_harness_error(
    error_type: type[HarnessError],
    message: str,
    hint: str | None,
    details: Mapping[str, object],
) -> HarnessError:
    """Rebuild an error from ``__reduce__`` arguments (module level, so pickle finds it)."""
    return error_type(message, hint=hint, details=details)
