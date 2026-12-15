"""YAML text parsing with one strict loader: the only module in the codebase that imports ``yaml``.

Contract
--------
Public name:
- ``parse_yaml_mapping_text(text, *, source_description) -> dict[str, object]``: parse
  one YAML document whose root is a mapping and whose data is JSON-compatible.
  ``load_settings`` uses it for files; owners of other YAML text (prompt and skill
  frontmatter) call it and then ``validate_settings``.

Strict loader rules (a ``yaml.SafeLoader`` subclass that only rejects, never converts):
- Plain scalars resolve exactly as in PyYAML's ``SafeLoader`` (YAML 1.1): ``yes``,
  ``no``, ``on`` and ``off`` are booleans, ``017`` is the octal 15 and ``1:20`` is 80.
  Strict validation then rejects a value of the wrong type, so quote every string that
  looks like a number, a boolean or null.
- A key repeated in one mapping raises (key, line, column).
- Anchors (``&name``) and aliases (``*name``) raise: write each value out in full (this
  also rules out alias bombs).
- Only the standard null, bool, int, float, str, seq and map types are allowed, written
  plainly or tagged (``!!int``). Anything else raises with its line and column: dates
  and times (quote them), merge keys (``<<``), ``!!set``, ``!!omap``, ``!!binary``,
  ``!!python/...`` and local ``!tags``.
- The root must be a mapping: an empty document, a list or a scalar raises.
- The data must be JSON-compatible (``json_compatibility.py``): non-string keys such
  as ``1:`` or ``true:`` and infinite or NaN numbers raise.
- A leading byte order mark is skipped.

Errors: ``ConfigurationParseError``. Details: ``source``; the 1-based ``line`` and
``column`` when known; ``key`` for a repeated key; ``field_path`` for JSON-incompatible
data.

This module does NOT read files (``settings_loading.py`` does) or validate.
"""

from collections.abc import Hashable
from typing import Any, ClassVar, NoReturn

import yaml

from base_harness.config.json_compatibility import require_json_compatible
from base_harness.errors import ConfigurationParseError

# ---- Strict loader ----

_STANDARD_TAG_PREFIX = "tag:yaml.org,2002:"
_ALLOWED_TAGS = tuple(
    f"{_STANDARD_TAG_PREFIX}{name}"
    for name in ("null", "bool", "int", "float", "str", "seq", "map")
)

_ANCHOR_HINT = "Remove anchors and aliases; write each value out in full."
_DUPLICATE_KEY_HINT = "Keep each key once per mapping; combine the repeated entries."
_TYPE_HINT = (
    "Quote dates and times so they stay strings. Only mappings, lists, strings, numbers, "
    "booleans and null are allowed (no merge keys, sets or custom tags)."
)
_ROOT_HINT = "Write the document as a mapping of key: value pairs."


class _LoaderRuleViolation(yaml.MarkedYAMLError):
    """A document breaks a strict loader rule; carries the hint and the repeated key."""

    def __init__(self, problem: str, mark: Any, *, hint: str, key: str | None = None) -> None:
        super().__init__(problem=problem, problem_mark=mark)
        self.hint = hint
        self.key = key


def _reject_unsupported_type(_loader: yaml.SafeLoader, node: yaml.Node) -> NoReturn:
    type_name = node.tag.removeprefix(_STANDARD_TAG_PREFIX)
    raise _LoaderRuleViolation(
        f"unsupported YAML type {type_name!r}", node.start_mark, hint=_TYPE_HINT
    )


class _StrictLoader(yaml.SafeLoader):
    """``yaml.SafeLoader`` that rejects ambiguous YAML and otherwise resolves exactly like it."""

    # SafeLoader's own constructors for the standard tags; PyYAML calls the None entry
    # for every other tag, implicit (a date, a merge key) or explicit.
    yaml_constructors: ClassVar[dict[str | None, Any]] = {
        tag: yaml.SafeLoader.yaml_constructors[tag] for tag in _ALLOWED_TAGS
    } | {None: _reject_unsupported_type}

    def compose_node(self, parent: yaml.Node | None, index: int) -> yaml.Node | None:
        event = self.peek_event()  # type: ignore[no-untyped-call]  # untyped in types-PyYAML

        # Node events carry an anchor, and an alias's anchor is its target: reject both.
        if getattr(event, "anchor", None) is not None:
            raise _LoaderRuleViolation(
                "anchors and aliases are not supported", event.start_mark, hint=_ANCHOR_HINT
            )

        return super().compose_node(parent, index)

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Hashable, Any]:
        first_lines: dict[Hashable, int] = {}

        for key_node, _value_node in node.value:
            key = self.construct_object(key_node, deep=deep)

            if not isinstance(key, Hashable):
                continue  # SafeLoader itself reports unhashable keys.

            if key in first_lines:
                raise _LoaderRuleViolation(
                    f"duplicate key {key!r} (first defined at line {first_lines[key]})",
                    key_node.start_mark,
                    hint=_DUPLICATE_KEY_HINT,
                    key=str(key),
                )

            first_lines[key] = key_node.start_mark.line + 1

        return super().construct_mapping(node, deep=deep)


# ---- Public parser ----


def parse_yaml_mapping_text(text: str, *, source_description: str) -> dict[str, object]:
    """Parse one YAML document whose root is a mapping of JSON-compatible data."""
    try:
        document = yaml.load(text, Loader=_StrictLoader)
    except yaml.YAMLError as error:
        raise _yaml_error(error, source_description) from error

    if not isinstance(document, dict):
        root_kind = "empty" if document is None else f"a value of type {type(document).__name__}"
        raise ConfigurationParseError(
            f"{source_description} must hold a mapping at the top level, but it is {root_kind}.",
            hint=_ROOT_HINT,
            details={"source": source_description},
        )

    require_json_compatible(document, source_description=source_description)

    return document


# ---- Errors ----


def _yaml_error(error: yaml.YAMLError, source: str) -> ConfigurationParseError:
    """Build a readable parse error, with the 1-based line and column when known."""
    details: dict[str, object] = {"source": source}
    location = ""
    problem = str(error)

    if isinstance(error, yaml.MarkedYAMLError):
        if error.problem is not None:
            problem = error.problem
        if error.problem_mark is not None:
            details["line"] = error.problem_mark.line + 1
            details["column"] = error.problem_mark.column + 1
            location = f" at line {details['line']}, column {details['column']}"

    hint: str | None = None
    if isinstance(error, _LoaderRuleViolation):
        hint = error.hint
        if error.key is not None:
            details["key"] = error.key

    return ConfigurationParseError(
        f"Invalid YAML in {source}{location}: {problem}.", hint=hint, details=details
    )
