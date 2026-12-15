"""Token usage: an immutable value type, its dict form for graph state, and a reducer.

Contract
--------
Public names:
- ``TokenUsage``: frozen, slotted dataclass with ``input_tokens``, ``output_tokens``,
  ``cache_creation_input_tokens`` and ``cache_read_input_tokens`` (``int``, default 0).
  - ``usage + other`` adds field by field and returns a new ``TokenUsage``; adding
    anything that is not a ``TokenUsage`` raises ``TypeError`` (``NotImplemented``).
  - ``total_input_tokens`` (property): input + cache creation + cache read tokens, which
    is how the API defines the total input.
  - ``TokenUsage.ZERO``: the all-zero instance.
  - ``TokenUsage.from_sdk_usage(usage: anthropic.types.Usage)``: copies the four
    counts; ``None`` cache fields count as 0.
  - ``to_dict() -> TokenUsageDict`` and ``TokenUsage.from_dict(TokenUsageDict)``.
- ``TokenUsageDict``: TypedDict with the same four ``int`` keys (plain data for
  LangGraph state and events).
- ``add_token_usage_dicts(left, right) -> TokenUsageDict``: a LangGraph reducer that adds
  two usage dicts.

Invariants:
- Every count is a plain non-negative ``int`` (not ``bool``, ``float``, ``None`` or
  ``str``). Anything else raises ``ModelResponseInvalidError``: usage comes from model
  responses and graph state, so a bad count means corrupt response or state data.
- ``from_dict`` (and so the reducer) treats a missing key as 0, because LangGraph seeds a
  TypedDict reducer channel with an empty dict before the first update.

This module does NOT aggregate usage per model or agent (``observability`` does).
"""

from dataclasses import dataclass, fields
from typing import ClassVar, TypedDict

from anthropic.types import Usage

from base_harness.errors import ModelResponseInvalidError

# ---- Dict form ----


class TokenUsageDict(TypedDict):
    """Token usage as plain data, for graph state, events and JSON."""

    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int
    cache_read_input_tokens: int


# ---- Value type ----


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Token counts of one or more model calls; immutable and never negative."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    ZERO: ClassVar["TokenUsage"]

    def __post_init__(self) -> None:
        for field in fields(self):
            count: object = getattr(self, field.name)

            # type() rather than isinstance(): bool is a subclass of int.
            if type(count) is not int:
                raise ModelResponseInvalidError(
                    f"Token usage count {field.name} must be an int, not {type(count).__name__}.",
                    details={"field": field.name, "value_type": type(count).__name__},
                )

            if count < 0:
                raise ModelResponseInvalidError(
                    f"Token usage count {field.name} is negative ({count}); "
                    "token counts are never negative.",
                    details={"field": field.name, "value": count},
                )

    def __add__(self, other: object) -> "TokenUsage":
        if not isinstance(other, TokenUsage):
            return NotImplemented

        return TokenUsage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_creation_input_tokens=(
                self.cache_creation_input_tokens + other.cache_creation_input_tokens
            ),
            cache_read_input_tokens=self.cache_read_input_tokens + other.cache_read_input_tokens,
        )

    @property
    def total_input_tokens(self) -> int:
        """Input tokens including cache writes and cache reads."""
        return self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens

    # ---- Conversions ----

    @classmethod
    def from_sdk_usage(cls, usage: Usage) -> "TokenUsage":
        """Build from the SDK's ``Usage``; ``None`` cache fields count as 0."""
        cache_creation_input_tokens = usage.cache_creation_input_tokens
        if cache_creation_input_tokens is None:
            cache_creation_input_tokens = 0

        cache_read_input_tokens = usage.cache_read_input_tokens
        if cache_read_input_tokens is None:
            cache_read_input_tokens = 0

        return cls(
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_creation_input_tokens=cache_creation_input_tokens,
            cache_read_input_tokens=cache_read_input_tokens,
        )

    def to_dict(self) -> TokenUsageDict:
        """Return the counts as a ``TokenUsageDict``."""
        return TokenUsageDict(
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            cache_creation_input_tokens=self.cache_creation_input_tokens,
            cache_read_input_tokens=self.cache_read_input_tokens,
        )

    @classmethod
    def from_dict(cls, data: TokenUsageDict) -> "TokenUsage":
        """Build from a ``TokenUsageDict``; a missing key counts as 0."""
        return cls(
            input_tokens=data.get("input_tokens", 0),
            output_tokens=data.get("output_tokens", 0),
            cache_creation_input_tokens=data.get("cache_creation_input_tokens", 0),
            cache_read_input_tokens=data.get("cache_read_input_tokens", 0),
        )


TokenUsage.ZERO = TokenUsage()


# ---- LangGraph reducer ----


def add_token_usage_dicts(left: TokenUsageDict, right: TokenUsageDict) -> TokenUsageDict:
    """Add two usage dicts; use as ``Annotated[TokenUsageDict, add_token_usage_dicts]``.

    Returns:
        A new dict; neither input is changed.
    """
    combined = TokenUsage.from_dict(left) + TokenUsage.from_dict(right)

    return combined.to_dict()
