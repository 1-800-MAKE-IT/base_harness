r"""The YAML 1.2 core schema for plain scalars: patterns and conversions, with no PyYAML import.

Contract
--------
Public names (used by ``yaml_loading.py``, which wires them into its strict loader):
- ``TAG_PREFIX``: ``"tag:yaml.org,2002:"``, the prefix of the standard YAML tags.
- ``CoreScalarRule``: frozen dataclass ``{tag_name, pattern, first_characters, convert}``
  with the full tag in ``.tag``; ``convert`` turns text that ``pattern`` matches into a value.
- ``CORE_SCALAR_RULES``: the rules in resolution order (the first match wins):
  - ``null``: ``~``, ``null``, ``Null``, ``NULL`` or empty text.
  - ``bool``: ``true|True|TRUE|false|False|FALSE``.
  - ``int``: ``[-+]?[0-9]+`` (always decimal, so ``017`` is 17), ``0o[0-7]+`` (octal)
    and ``0x[0-9a-fA-F]+`` (hexadecimal).
  - ``float``: ``[-+]?(\.[0-9]+|[0-9]+(\.[0-9]*)?)([eE][-+]?[0-9]+)?``, plus
    ``[-+]?.inf`` and ``.nan`` (each also as ``.Inf``/``.INF`` and ``.NaN``/``.NAN``).
  Int comes before float because text such as ``5`` matches both patterns.
- ``implicit_resolver_table()``: the rules in the shape of PyYAML's
  ``yaml_implicit_resolvers``: first character of the text (``""`` for empty text) to
  ``(tag, pattern)`` pairs in resolution order. A new dict on every call.

Invariants:
- The loader keeps text that matches no rule as a string: YAML 1.1 forms such as
  ``on``/``off``, sexagesimal ``1:20``, digit separators ``1_000`` and ``0b101`` included.
- ``convert`` is only called on text that its ``pattern`` matches.
- Patterns are anchored with ``^...$`` and applied with ``match``, as PyYAML does.

This module does NOT import ``yaml``; ``yaml_loading.py`` is the only module that does.
"""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass

TAG_PREFIX = "tag:yaml.org,2002:"

# ---- Rule type ----


@dataclass(frozen=True, slots=True)
class CoreScalarRule:
    """How one core-schema tag recognises plain text and converts it to a value."""

    tag_name: str
    pattern: re.Pattern[str]
    first_characters: tuple[str, ...]
    convert: Callable[[str], object]

    @property
    def tag(self) -> str:
        """The full YAML tag, such as ``tag:yaml.org,2002:int``."""
        return f"{TAG_PREFIX}{self.tag_name}"


# ---- Conversions (each only sees text its rule's pattern matched) ----


def _null_from_text(_text: str) -> None:
    return None


def _boolean_from_text(text: str) -> bool:
    return text.lower() == "true"


def _integer_from_text(text: str) -> int:
    if text.startswith("0o"):
        return int(text[2:], 8)

    if text.startswith("0x"):
        return int(text[2:], 16)

    # An explicit base 10 keeps leading zeros decimal ("017" is 17, never octal).
    return int(text, 10)


def _float_from_text(text: str) -> float:
    lowered_text = text.lower()

    if lowered_text.endswith(".inf"):
        return -math.inf if text.startswith("-") else math.inf

    if lowered_text == ".nan":
        return math.nan

    return float(text)


# ---- Rules, in resolution order ----

CORE_SCALAR_RULES = (
    CoreScalarRule(
        tag_name="null",
        pattern=re.compile(r"^(?:~|null|Null|NULL|)$"),
        first_characters=("~", "n", "N", ""),
        convert=_null_from_text,
    ),
    CoreScalarRule(
        tag_name="bool",
        pattern=re.compile(r"^(?:true|True|TRUE|false|False|FALSE)$"),
        first_characters=tuple("tTfF"),
        convert=_boolean_from_text,
    ),
    CoreScalarRule(
        tag_name="int",
        pattern=re.compile(r"^(?:[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+)$"),
        first_characters=tuple("-+0123456789"),
        convert=_integer_from_text,
    ),
    CoreScalarRule(
        tag_name="float",
        pattern=re.compile(
            r"^(?:[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?"
            r"|[-+]?\.(?:inf|Inf|INF)"
            r"|\.(?:nan|NaN|NAN))$"
        ),
        first_characters=tuple("-+.0123456789"),
        convert=_float_from_text,
    ),
)


# ---- Resolver table ----


def implicit_resolver_table() -> dict[str, list[tuple[str, re.Pattern[str]]]]:
    """Map each first character to its ``(tag, pattern)`` pairs, in resolution order."""
    table: dict[str, list[tuple[str, re.Pattern[str]]]] = {}

    for rule in CORE_SCALAR_RULES:
        for first_character in rule.first_characters:
            table.setdefault(first_character, []).append((rule.tag, rule.pattern))

    return table
