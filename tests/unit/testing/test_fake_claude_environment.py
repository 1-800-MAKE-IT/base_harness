"""Unit tests for ``base_harness.testing.environment``.

Contract under test
-------------------
- ``applied_fake_credentials()`` sets the fake credentials, the tripwire base URLs,
  ``AWS_EC2_METADATA_DISABLED`` and ``NO_PROXY``, points the AWS, boto and Anthropic
  configuration at paths that do not exist, and hides every variable in
  ``MUST_BE_HIDDEN``. That list is written out here, so deleting an entry from the module
  under test fails.
- On exit, also when the body raises, ``os.environ`` equals what it was before, key for
  key (nested inside the session-wide application of the root ``conftest.py``).
- Every variable name it touches is one the ``anthropic`` SDK or ``botocore`` actually
  reads, so an SDK rename fails here instead of silently opening a hole.

The pre-existing values used here are placeholders set through ``monkeypatch``; no real
credential is read or printed. ``monkeypatch`` also restores the process environment.
"""

import importlib.util
import os
from pathlib import Path

import pytest

from base_harness.testing import applied_fake_credentials
from base_harness.testing.environment import (
    FAKE_CREDENTIAL_VARIABLES,
    REMOVED_VARIABLES,
    TRIPWIRE_VARIABLES,
)

EXPECTED_VALUES = {
    "AWS_ACCESS_KEY_ID": "fake-access-key",
    "AWS_SECRET_ACCESS_KEY": "fake-secret-key",
    "AWS_REGION": "us-east-1",
    "ANTHROPIC_API_KEY": "fake-anthropic-api-key",
    "ANTHROPIC_BASE_URL": "http://127.0.0.1:9",
    "ANTHROPIC_BEDROCK_MANTLE_BASE_URL": "http://127.0.0.1:9",
    "ANTHROPIC_BEDROCK_BASE_URL": "http://127.0.0.1:9",
    "AWS_EC2_METADATA_DISABLED": "true",
    "NO_PROXY": "127.0.0.1",
}
CONFIGURATION_PATHS = (
    "AWS_CONFIG_FILE",
    "AWS_SHARED_CREDENTIALS_FILE",
    "BOTO_CONFIG",
    "ANTHROPIC_CONFIG_DIR",
)
LANGSMITH_SWITCHES = (
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING",
    "LANGCHAIN_TRACING_V2",
)
MUST_BE_HIDDEN = (
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_PROFILE",
    "ANTHROPIC_CUSTOM_HEADERS",
    "ANTHROPIC_IDENTITY_TOKEN",
    "ANTHROPIC_IDENTITY_TOKEN_FILE",
    "ANTHROPIC_FEDERATION_RULE_ID",
    "ANTHROPIC_ORGANIZATION_ID",
    "ANTHROPIC_SERVICE_ACCOUNT_ID",
    "ANTHROPIC_WORKSPACE_ID",
    "ANTHROPIC_SCOPE",
    "ANTHROPIC_AWS_API_KEY",
    "AWS_SESSION_TOKEN",
    "AWS_SECURITY_TOKEN",
    "AWS_CREDENTIAL_EXPIRATION",
    "AWS_ACCOUNT_ID",
    "AWS_PROFILE",
    "AWS_DEFAULT_PROFILE",
    "AWS_ROLE_ARN",
    "AWS_ROLE_SESSION_NAME",
    "AWS_WEB_IDENTITY_TOKEN_FILE",
    "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
    "AWS_CONTAINER_CREDENTIALS_FULL_URI",
    "AWS_CONTAINER_AUTHORIZATION_TOKEN",
    "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE",
    "AWS_CREDENTIAL_FILE",
    "AWS_BEARER_TOKEN_BEDROCK",
    "AWS_BEARER_TOKEN_SOME_SERVICE",
    *LANGSMITH_SWITCHES,
)


def package_directory(package_name: str) -> Path:
    specification = importlib.util.find_spec(package_name)
    assert specification is not None
    assert specification.origin is not None

    return Path(specification.origin).parent


@pytest.fixture
def placeholder_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every touched variable but one a placeholder, so hiding and restoring show."""
    for name in (*MUST_BE_HIDDEN, *EXPECTED_VALUES, *CONFIGURATION_PATHS):
        monkeypatch.setenv(name, f"placeholder-{name.lower()}")

    monkeypatch.delenv("AWS_SHARED_CREDENTIALS_FILE")


@pytest.mark.usefixtures("placeholder_environment")
def test_fake_values_are_applied_and_real_ones_hidden() -> None:
    with applied_fake_credentials():
        assert {name: os.environ[name] for name in EXPECTED_VALUES} == EXPECTED_VALUES
        assert [name for name in CONFIGURATION_PATHS if Path(os.environ[name]).exists()] == []
        assert [name for name in MUST_BE_HIDDEN if name in os.environ] == []


@pytest.mark.usefixtures("placeholder_environment")
def test_the_environment_is_restored_exactly() -> None:
    before = dict(os.environ)

    with applied_fake_credentials():
        assert dict(os.environ) != before

    assert dict(os.environ) == before


@pytest.mark.usefixtures("placeholder_environment")
def test_the_environment_is_restored_after_an_exception() -> None:
    before = dict(os.environ)

    with pytest.raises(RuntimeError, match="body failed"), applied_fake_credentials():
        raise RuntimeError("body failed")

    assert dict(os.environ) == before


def test_every_variable_name_is_read_by_the_sdk_or_botocore() -> None:
    sources = "".join(
        path.read_text(encoding="utf-8")
        for package_name in ("anthropic", "botocore")
        for path in package_directory(package_name).rglob("*.py")
    )
    touched_names = {
        *(name for name, _value in (*FAKE_CREDENTIAL_VARIABLES, *TRIPWIRE_VARIABLES)),
        *REMOVED_VARIABLES,
        *CONFIGURATION_PATHS,
    }

    # Python itself reads NO_PROXY, and LangSmith builds its names from two prefixes.
    for name in touched_names - {"NO_PROXY", *LANGSMITH_SWITCHES}:
        assert f"'{name}'" in sources or f'"{name}"' in sources, name
