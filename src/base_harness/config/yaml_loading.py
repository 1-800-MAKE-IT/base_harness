"""YAML text parsing with one strict loader: the only module in the codebase that imports ``yaml``.

Contract
--------
Public names:
- ``parse_yaml_mapping_text(text, *, source_description) -> dict[str, object]``: a
  document whose root is a mapping (configuration files, prompt or skill frontmatter).
- ``parse_yaml_sequence_text(text, *, source_description) -> list[object]``: a document
  whose root is a list (eval datasets).

Strict loader rules (a ``yaml.SafeLoader`` subclass; results are JSON-compatible data):
- Plain scalars follow the YAML 1.2 core schema (``yaml_core_schema.py``). Null is
  ``null``/``~``/empty; booleans are ``true``/``false`` (or ``True``/``TRUE``/``False``/
  ``FALSE``); ints are decimal ``[-+]?[0-9]+`` (``017`` is 17), ``0o17`` or ``0x1F``;
  floats are ``1.5``, ``.5``, ``1e3`` or ``.inf``/``-.inf``/``.nan``. All else is a
  string: ``on``/``off``/``yes``/``no``, sexagesimal ``1:20``, ``1_000``, ``0b101``, dates;
  ``<<`` is an ordinary key. Explicitly tagged null/bool/int/float text must match too.
- A key repeated in one mapping raises ``ConfigurationParseError`` (key, line, column).
- Anchors (``&name``) and aliases (``*name``) raise ``ConfigurationParseError`` (layer
  files with ``deep_merge`` instead); this also rules out alias bombs.
- Tags other than ``!!null``, ``!!bool``, ``!!int``, ``!!float``, ``!!str``, ``!!seq``
  and ``!!map`` raise ``ConfigurationParseError`` (``!!set``, ``!!binary``, ``!tags``...).
- An empty document gives ``{}`` (``[]`` for sequences); a root of the wrong kind
  raises ``ConfigurationParseError``. A leading byte order mark is skipped.

Errors: ``ConfigurationParseError`` (invalid YAML, a broken rule, a wrong root kind) with
details ``source``, the 1-based ``line``/``column`` when known, ``key`` for a repeated key.

Not here: reading files (``configuration_files.py``), interpolation and validation.
"""

from collections.abc import Callable, Hashable
from typing import Any, ClassVar, NoReturn

import yaml

from base_harness.config.yaml_core_schema import (
    CORE_SCALAR_RULES,
    TAG_PREFIX,
    CoreScalarRule,
    implicit_resolver_table,
)
from base_harness.errors import ConfigurationParseError

# ---- Strict loader ----

_COLLECTION_AND_STRING_TAGS = tuple(f"{TAG_PREFIX}{name}" for name in ("str", "seq", "map"))

_ANCHOR_HINT = "Remove anchors and aliases; layer configuration files with deep_merge instead."
_DUPLICATE_KEY_HINT = "Keep each key once per mapping; combine the repeated entries."
_TAG_HINT = "Use plain mappings, lists, strings, numbers, booleans and null."


class _LoaderRuleViolation(yaml.MarkedYAMLError):
    """A document breaks a strict loader rule; carries the hint and the repeated key."""

    def __init__(self, problem: str, mark: Any, *, hint: str, key: str | None = None) -> None:
        super().__init__(problem=problem, problem_mark=mark)
        self.hint = hint
        self.key = key


def _core_constructor(rule: CoreScalarRule) -> Callable[[yaml.SafeLoader, yaml.Node], object]:
    """Build the constructor of one core tag; explicitly tagged text must match it too."""

    def construct(loader: yaml.SafeLoader, node: yaml.Node) -> object:
        text = loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode) else None

        if text is None or rule.pattern.match(text) is None:
            problem = f"the value is not a YAML 1.2 core {rule.tag_name}"
            raise _LoaderRuleViolation(problem, node.start_mark, hint=_TAG_HINT)

        return rule.convert(text)

    return construct


def _reject_unsupported_tag(_loader: yaml.SafeLoader, node: yaml.Node) -> NoReturn:
    raise _LoaderRuleViolation(f"unsupported tag {node.tag}", node.start_mark, hint=_TAG_HINT)


class _StrictLoader(yaml.SafeLoader):
    """``yaml.SafeLoader`` that yields JSON-compatible data and rejects ambiguous YAML."""

    yaml_implicit_resolvers = implicit_resolver_table()

    # SafeLoader's str/seq/map, the core scalar rules; PyYAML calls None for any other tag.
    yaml_constructors: ClassVar[dict[str | None, Any]] = {
        **{tag: yaml.SafeLoader.yaml_constructors[tag] for tag in _COLLECTION_AND_STRING_TAGS},
        **{rule.tag: _core_constructor(rule) for rule in CORE_SCALAR_RULES},
        None: _reject_unsupported_tag,
    }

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


# ---- Public parsers ----


def parse_yaml_mapping_text(text: str, *, source_description: str) -> dict[str, object]:
    """Parse YAML text whose root is a mapping (empty text gives ``{}``)."""
    document = _parse_document(text, source_description)

    if document is None:
        return {}

    if not isinstance(document, dict):
        raise _wrong_root_error(document, "a mapping (key: value pairs)", source_description)

    return document


def parse_yaml_sequence_text(text: str, *, source_description: str) -> list[object]:
    """Parse YAML text whose root is a list (empty text gives ``[]``)."""
    document = _parse_document(text, source_description)

    if document is None:
        return []

    if not isinstance(document, list):
        raise _wrong_root_error(document, "a list", source_description)

    return document


# ---- Parsing and errors ----


def _parse_document(text: str, source: str) -> object:
    """Parse one document with the strict loader; YAML errors become parse errors."""
    try:
        return yaml.load(text, Loader=_StrictLoader)
    except yaml.YAMLError as error:
        raise _yaml_error(error, source) from error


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


def _wrong_root_error(document: object, expected: str, source: str) -> ConfigurationParseError:
    """Build the error for a document whose root is of the wrong kind."""
    actual_kind = type(document).__name__

    return ConfigurationParseError(
        f"{source} must hold {expected} at the top level, but its root is a {actual_kind}.",
        hint=f"Make the top level of the document {expected}.",
        details={"source": source, "root_type": actual_kind},
    )
