r"""The plain YAML scalar spellings that YAML 1.1 (PyYAML) and YAML 1.2 read differently.

Contract
--------
Internal to ``base_harness.config`` (not re-exported). ``yaml_loading.py`` calls it for
every plain (unquoted, untagged) scalar before PyYAML resolves it, and rejects the
document when a spelling matches, so a configuration file means the same in every YAML
tool. It does not import ``yaml``: the rules are regular expressions over the scalar's
text, each matched against the whole text.

Public names:
- ``ambiguous_spelling(text) -> str | None``: the description of the first matching
  row ("a YAML 1.1 boolean word", ...), or ``None`` when the spelling reads the same.
- ``AMBIGUOUS_SPELLING_HINT``: the hint for the resulting error.

Rows (YAML 1.1 reading, then YAML 1.2 reading):
- boolean words in any case (``yes``, ``No``, ``on``, ``OFF``, ``y``, ``n``): booleans
  (``y``/``n`` per the 1.1 spec), then strings;
- a leading zero (``017``, ``08``): octal or a string, then decimal;
- binary or signed hexadecimal (``0b101``, ``+0x1F``): integers, then strings;
- ``0o`` octal (``0o17``): a string, then an integer;
- underscores (``1_000``, ``1_000.5``): numbers, then strings;
- an exponent without a dot or without an exponent sign (``1e3``, ``1E5``, ``1.0e3``):
  a string, then a float (PyYAML's float needs both);
- sexagesimal (``10:30``, ``1:5``): base-60 numbers, then strings.
Everything else reads the same: ``true``/``false``, ``null``/``~``, plain decimal
integers and floats (``15``, ``0.5``, ``1.0e+3``), ``0x1F``, ``.inf`` and ``.nan``.
"""

import re

AMBIGUOUS_SPELLING_HINT = (
    "Quote it if it is a string; otherwise write plain decimal, true or false."
)

_AMBIGUOUS_SPELLINGS = tuple(
    (description, re.compile(pattern))
    for description, pattern in (
        ("a YAML 1.1 boolean word", r"(?i:yes|no|on|off|y|n)"),
        ("a number with a leading zero", r"[-+]?0[0-9_]+"),
        ("a binary or signed hexadecimal number", r"[-+]?0b[01_]+|[-+]0x[0-9a-fA-F_]+"),
        ("a 0o octal number", r"0o[0-7]+"),
        (
            "a number with underscores",
            r"(?=.*_)[-+]?(?:[0-9][0-9_]*(?:\.[0-9_]*)?|\.[0-9_]+|0x[0-9a-fA-F_]+)"
            r"(?:[eE][-+]?[0-9]+)?",
        ),
        (
            "an exponent number without a dot or an exponent sign",
            r"[-+]?(?:[0-9]+[eE][-+]?[0-9]+|(?:[0-9]+\.[0-9]*|\.[0-9]+)[eE][0-9]+)",
        ),
        ("a sexagesimal number", r"[-+]?[0-9][0-9_]*(?::[0-5]?[0-9])+(?:\.[0-9_]*)?"),
    )
)


def ambiguous_spelling(text: str) -> str | None:
    """Describe the first row whose pattern matches the whole ``text``, or return None."""
    for description, pattern in _AMBIGUOUS_SPELLINGS:
        if pattern.fullmatch(text) is not None:
            return description

    return None
