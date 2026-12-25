"""Unit tests for ``base_harness.testing.environment``.

Contract under test
-------------------
- ``applied_fake_credentials()`` sets the fake credentials, the tripwire base URLs and
  ``AWS_EC2_METADATA_DISABLED``, points the AWS config and credentials files and
  ``BOTO_CONFIG`` at paths that do not exist, and removes every ``REMOVED_VARIABLES``
  entry and every ``AWS_BEARER_TOKEN_*`` variable for its duration.
- ``ANTHROPIC_CONFIG_DIR`` is set when a directory is given, and left alone otherwise.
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
    FAKE_ANTHROPIC_API_KEY,
    FAKE_CREDENTIAL_VARIABLES,
    REMOVED_VARIABLES,
    TRIPWIRE_BASE_URL,
    TRIPWIRE_VARIABLES,
)


def package_directory(package_name: str) -> Path:
    specification = importlib.util.find_spec(package_name)
    assert specification is not None
    assert specification.origin is not None

    return Path(specification.origin).parent


@pytest.fixture
def placeholder_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give every touched variable a placeholder value, so hiding and restoring show."""
    for name in (*REMOVED_VARIABLES, "ANTHROPIC_CONFIG_DIR", "AWS_CONFIG_FILE"):
        monkeypatch.setenv(name, f"placeholder-{name.lower()}")

    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder-api-key")
    monkeypatch.setenv("AWS_BEARER_TOKEN_SOME_SERVICE", "placeholder-bearer-token")
    monkeypatch.delenv("AWS_SHARED_CREDENTIALS_FILE", raising=False)


@pytest.mark.usefixtures("placeholder_environment")
def test_fake_values_and_tripwires_are_applied() -> None:
    with applied_fake_credentials():
        for name, value in (*FAKE_CREDENTIAL_VARIABLES, *TRIPWIRE_VARIABLES):
            assert os.environ[name] == value

        assert os.environ["ANTHROPIC_API_KEY"] == FAKE_ANTHROPIC_API_KEY
        assert os.environ["ANTHROPIC_BEDROCK_BASE_URL"] == TRIPWIRE_BASE_URL
        assert not Path(os.environ["AWS_CONFIG_FILE"]).exists()
        assert not Path(os.environ["AWS_SHARED_CREDENTIALS_FILE"]).exists()
        assert not Path(os.environ["BOTO_CONFIG"]).exists()

        for name in (*REMOVED_VARIABLES, "AWS_BEARER_TOKEN_SOME_SERVICE"):
            assert name not in os.environ


@pytest.mark.usefixtures("placeholder_environment")
def test_config_directory_is_set_only_when_given(tmp_path: Path) -> None:
    with applied_fake_credentials(anthropic_config_directory=tmp_path):
        assert os.environ["ANTHROPIC_CONFIG_DIR"] == str(tmp_path)

    with applied_fake_credentials():
        assert os.environ["ANTHROPIC_CONFIG_DIR"] == "placeholder-anthropic_config_dir"


@pytest.mark.usefixtures("placeholder_environment")
def test_the_environment_is_restored_exactly(tmp_path: Path) -> None:
    before = dict(os.environ)

    with applied_fake_credentials(anthropic_config_directory=tmp_path):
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
    touched_names = (
        *(name for name, _value in (*FAKE_CREDENTIAL_VARIABLES, *TRIPWIRE_VARIABLES)),
        *REMOVED_VARIABLES,
        "ANTHROPIC_CONFIG_DIR",
        "AWS_CONFIG_FILE",
        "AWS_SHARED_CREDENTIALS_FILE",
        "BOTO_CONFIG",
    )

    for name in touched_names:
        assert f"'{name}'" in sources or f'"{name}"' in sources, name
