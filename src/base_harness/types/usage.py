"""Token usage: an immutable value type and its dict form for graph state and events.

Contract
--------
Public names:
- ``TokenUsage``: frozen, slotted, keyword-only dataclass of five ``int`` counts
  (default 0; a positional call raises ``TypeError``, so adding a count can never shift
  another count's meaning):
  ``input_tokens``, ``output_tokens``, ``cache_creation_five_minutes_input_tokens``,
  ``cache_creation_one_hour_input_tokens`` and ``cache_read_input_tokens``. The two
  cache-creation counts mirror the SDK's ``usage.cache_creation``
  (``ephemeral_5m_input_tokens`` and ``ephemeral_1h_input_tokens``), because the API
  prices a one-hour cache write higher than a five-minute one; cost is priced per count.
  - ``usage + other`` adds field by field and returns a new ``TokenUsage``; adding
    anything that is not a ``TokenUsage`` raises ``TypeError`` (``NotImplemented``).
  - ``cache_creation_input_tokens`` (property): both cache-creation counts, the SDK's
    ``usage.cache_creation_input_tokens``.
  - ``total_input_tokens`` (property): input + cache creation + cache read tokens, which
    is how the API defines the total input.
  - ``TokenUsage.ZERO``: the all-zero instance.
  - ``to_dict() -> TokenUsageDict`` and ``TokenUsage.from_dict(TokenUsageDict)``.
    ``from_dict`` reads our own serialised form, so every key is required and no other
    key is allowed: a missing or unknown key raises ``ModelResponseInvalidError``
    (corrupt state is never read as zero usage).
- ``TokenUsageDict``: TypedDict with the same five ``int`` keys (plain data for
  LangGraph state and events).

Invariants:
- Every count is a plain non-negative ``int`` (not ``bool``, ``float``, ``None`` or
  ``str``). Anything else raises ``ModelResponseInvalidError``: usage comes from model
  responses and graph state, so a bad count means corrupt response or state data.

This module does NOT convert the SDK's ``Usage`` (the model client does, including the
per-TTL split) and does NOT aggregate usage per model or agent (``observability`` does).
"""

from dataclasses import dataclass, fields
from typing import ClassVar, TypedDict

from base_harness.errors import ModelResponseInvalidError

# ---- Dict form ----


class TokenUsageDict(TypedDict):
    """Token usage as plain data, for graph state, events and JSON."""

    input_tokens: int
    output_tokens: int
    cache_creation_five_minutes_input_tokens: int
    cache_creation_one_hour_input_tokens: int
    cache_read_input_tokens: int


# ---- Value type ----


@dataclass(frozen=True, slots=True, kw_only=True)
class TokenUsage:
    """Token counts of one or more model calls; immutable and never negative."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_five_minutes_input_tokens: int = 0
    cache_creation_one_hour_input_tokens: int = 0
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
            cache_creation_five_minutes_input_tokens=(
                self.cache_creation_five_minutes_input_tokens
                + other.cache_creation_five_minutes_input_tokens
            ),
            cache_creation_one_hour_input_tokens=(
                self.cache_creation_one_hour_input_tokens
                + other.cache_creation_one_hour_input_tokens
            ),
            cache_read_input_tokens=self.cache_read_input_tokens + other.cache_read_input_tokens,
        )

    @property
    def cache_creation_input_tokens(self) -> int:
        """Cache-write tokens of both lifetimes (five minutes and one hour)."""
        return (
            self.cache_creation_five_minutes_input_tokens
            + self.cache_creation_one_hour_input_tokens
        )

    @property
    def total_input_tokens(self) -> int:
        """Input tokens including cache writes and cache reads."""
        return self.input_tokens + self.cache_creation_input_tokens + self.cache_read_input_tokens

    # ---- Dict conversions ----

    def to_dict(self) -> TokenUsageDict:
        """Return the counts as a ``TokenUsageDict``."""
        return TokenUsageDict(
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            cache_creation_five_minutes_input_tokens=self.cache_creation_five_minutes_input_tokens,
            cache_creation_one_hour_input_tokens=self.cache_creation_one_hour_input_tokens,
            cache_read_input_tokens=self.cache_read_input_tokens,
        )

    @classmethod
    def from_dict(cls, data: TokenUsageDict) -> "TokenUsage":
        """Build from a ``TokenUsageDict``; every key is required and no other is allowed."""
        expected_keys = {field.name for field in fields(cls)}
        missing_keys = sorted(expected_keys - data.keys())
        unknown_keys = sorted(str(key) for key in data.keys() - expected_keys)

        if missing_keys or unknown_keys:
            raise ModelResponseInvalidError(
                "Token usage data must hold exactly the five counts "
                f"(missing: {missing_keys or 'none'}; unknown: {unknown_keys or 'none'}).",
                details={
                    "missing_keys": ", ".join(missing_keys),
                    "unknown_keys": ", ".join(unknown_keys),
                },
            )

        return cls(
            input_tokens=data["input_tokens"],
            output_tokens=data["output_tokens"],
            cache_creation_five_minutes_input_tokens=data[
                "cache_creation_five_minutes_input_tokens"
            ],
            cache_creation_one_hour_input_tokens=data["cache_creation_one_hour_input_tokens"],
            cache_read_input_tokens=data["cache_read_input_tokens"],
        )


TokenUsage.ZERO = TokenUsage()
