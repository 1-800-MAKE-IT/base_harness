"""Value-free reasons for Pydantic validation errors: a reason never contains an input value.

Contract
--------
Public names (used inside ``base_harness.config``; not re-exported by the package):
- ``value_free_reason(error_details) -> str``: the reason text for one Pydantic error
  (one item of ``ValidationError.errors()``).
  - Error types whose Pydantic message can carry text taken from the input (an echoed
    discriminator tag, a parser message quoting part of the input, an exception text)
    get a fixed reason built from schema-derived context only. For example
    ``union_tag_invalid`` gives ``The 'kind' tag does not match any of the expected
    tags: 'first', 'second'``.
  - Every other built-in Pydantic message is built from the schema alone (expected
    values, limits, patterns, class names), so it is used as is.
  - ``value_error`` and ``assertion_error`` carry the validator's own message, used as
    is. That is why validators in settings models must state the rule, never the value.

Why: configuration values may be secrets interpolated from the environment, and these
reasons end up in exception messages, terminals and logs.

This module does NOT build field paths (``validation_paths.py``) and raises nothing.
"""

from collections.abc import Mapping
from types import MappingProxyType

from pydantic_core import ErrorDetails

# ---- Fixed reasons ----

# Error types whose Pydantic message may contain input-derived text, mapped to a reason
# that uses only schema-derived context keys (the template's {placeholders}).
_VALUE_FREE_TEMPLATES: Mapping[str, str] = MappingProxyType(
    {
        "union_tag_invalid": (
            "The {discriminator} tag does not match any of the expected tags: {expected_tags}"
        ),
        "uuid_parsing": "Input should be a valid UUID",
        "json_invalid": "Invalid JSON",
        "bytes_invalid_encoding": "Data should be valid {encoding}",
        "timezone_offset": "Timezone offset of {tz_expected} required",
        "date_parsing": "Input should be a valid date in the format YYYY-MM-DD",
        "date_from_datetime_parsing": "Input should be a valid date or datetime",
        "time_parsing": "Input should be in a valid time format",
        "datetime_parsing": "Input should be a valid datetime",
        "datetime_object_invalid": "Invalid datetime object",
        "datetime_from_date_parsing": "Input should be a valid datetime or date",
        "time_delta_parsing": "Input should be a valid timedelta",
        "url_parsing": "Input should be a valid URL",
        "url_syntax_violation": "Input violated strict URL syntax rules",
        "mapping_type": "Input should be a valid mapping",
        "iteration_error": "Input could not be iterated over",
        "get_attribute_error": "An attribute of the input could not be read",
        "import_error": "Input should be an importable dotted path",
    }
)


# ---- Public function ----


def value_free_reason(error_details: ErrorDetails) -> str:
    """Return the reason for one Pydantic error without any input-derived text."""
    template = _VALUE_FREE_TEMPLATES.get(error_details["type"])

    if template is None:
        return error_details["msg"]

    return template.format_map(error_details.get("ctx", {}))
