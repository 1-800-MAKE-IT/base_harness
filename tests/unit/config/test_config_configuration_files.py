"""Unit tests for reading packaged configuration text through ``importlib.resources``.

Contract under test
-------------------
- ``read_packaged_configuration`` returns the resource's text unchanged, from a package
  on disk and from a zip-imported package (as from a wheel); ``resource_path`` uses
  ``/``. A packaged document is then ``validate_settings(parse_yaml_mapping(...))``
  with ``describe_packaged_resource`` (``"<package>:<resource_path>"``) as the source.
- A missing package or resource raises ``ConfigurationFileNotFoundError``; a resource
  that is a directory, or a package name that is not an absolute dotted module name,
  raises plain ``ConfigurationError`` (never ``ValueError`` or ``TypeError``). Details
  always name the source.

``read_configuration_file`` (missing, unreadable and non-UTF-8 files) is tested through
``load_settings`` in ``test_config_settings_loading.py``.

Each test gets a fresh, uniquely named fixture package on ``sys.path`` (removed after).
"""

import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from base_harness.config import (
    HarnessSettings,
    describe_packaged_resource,
    parse_yaml_mapping,
    read_packaged_configuration,
    validate_settings,
)
from base_harness.errors import ConfigurationError, ConfigurationFileNotFoundError

PACKAGE_INIT = '"""Fixture package holding packaged configuration."""\n'
AGENT_YAML = "name: analyst\r\nretries: 2\n"
RESOURCE_PATH = "configs/agent.yaml"


class PackagedAgentSettings(HarnessSettings):
    name: str
    retries: int


# ---- Fixture packages ----


def build_directory_package(root: Path, package_name: str) -> Path:
    package_directory = root / package_name
    (package_directory / "configs").mkdir(parents=True)
    (package_directory / "__init__.py").write_bytes(PACKAGE_INIT.encode("utf-8"))
    (package_directory / "configs" / "agent.yaml").write_bytes(AGENT_YAML.encode("utf-8"))
    return root


def build_zip_package(root: Path, package_name: str) -> Path:
    archive_path = root / "packaged_configs.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(f"{package_name}/__init__.py", PACKAGE_INIT)
        archive.writestr(f"{package_name}/configs/agent.yaml", AGENT_YAML)
    return archive_path


@pytest.fixture(params=["directory", "zip"])
def fixture_package(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[str]:
    package_name = f"wp1_packaged_configuration_{request.param}"

    if request.param == "directory":
        import_root = build_directory_package(tmp_path, package_name)
    else:
        import_root = build_zip_package(tmp_path, package_name)

    monkeypatch.syspath_prepend(str(import_root))
    yield package_name
    sys.modules.pop(package_name, None)


# ---- Reading ----


def test_packaged_document_is_read_unchanged_and_validates(fixture_package: str) -> None:
    text = read_packaged_configuration(fixture_package, RESOURCE_PATH)
    source = describe_packaged_resource(fixture_package, RESOURCE_PATH)

    data = parse_yaml_mapping(text, source_description=source)
    settings = validate_settings(data, PackagedAgentSettings, source_description=source)

    assert text == AGENT_YAML
    assert source == f"{fixture_package}:{RESOURCE_PATH}"
    assert settings == PackagedAgentSettings(name="analyst", retries=2)


# ---- Failures ----


@pytest.mark.parametrize(
    ("resource_path", "error_type"),
    [
        ("configs/absent.yaml", ConfigurationFileNotFoundError),
        ("configs", ConfigurationError),
    ],
)
def test_missing_or_unreadable_resources_fail(
    fixture_package: str, resource_path: str, error_type: type[ConfigurationError]
) -> None:
    with pytest.raises(ConfigurationError) as caught:
        read_packaged_configuration(fixture_package, resource_path)

    assert type(caught.value) is error_type
    assert caught.value.details["source"] == f"{fixture_package}:{resource_path}"


@pytest.mark.parametrize(
    ("package_name", "error_type"),
    [
        ("no_such_package_anywhere", ConfigurationFileNotFoundError),
        ("", ConfigurationError),
        (".config", ConfigurationError),
    ],
)
def test_missing_or_invalid_packages_fail(
    package_name: str, error_type: type[ConfigurationError]
) -> None:
    with pytest.raises(ConfigurationError) as caught:
        read_packaged_configuration(package_name, RESOURCE_PATH)

    assert type(caught.value) is error_type
    assert caught.value.details["source"] == f"{package_name}:{RESOURCE_PATH}"
