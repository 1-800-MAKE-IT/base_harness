"""Unit tests for packaged configuration loading through ``importlib.resources``.

Contract under test
-------------------
- Resources are read through ``importlib.resources``, so both a package on disk and a
  zip-imported package (as from an archive) work; ``resource_path`` uses ``/``.
- ``load_packaged_settings`` interpolates the injected environment, merges overrides
  and validates; failures name the source as ``<package>:<resource_path>``.
- A missing package or resource raises ``ConfigurationFileNotFoundError`` with the
  package and resource in details; a resource that is a directory raises plain
  ``ConfigurationError``.
- A package name that is not an absolute dotted module name (``""``, ``".config"``)
  raises plain ``ConfigurationError``, never ``ValueError`` or ``TypeError``.

Each test gets a fresh, uniquely named fixture package on ``sys.path`` (removed after).
"""

import sys
import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from base_harness.config import HarnessSettings, load_packaged_settings, load_packaged_yaml_mapping
from base_harness.errors import (
    ConfigurationError,
    ConfigurationFileNotFoundError,
    ConfigurationValidationError,
)

PACKAGE_INIT = '"""Fixture package holding packaged configuration."""\n'
AGENT_YAML = "name: analyst\nregion: ${env:TEST_REGION:-us-east-1}\nretries: 2\n"
RESOURCE_PATH = "configs/agent.yaml"


class PackagedAgentSettings(HarnessSettings):
    name: str
    region: str
    retries: int


# ---- Fixture packages ----


def build_directory_package(root: Path, package_name: str) -> Path:
    package_directory = root / package_name
    (package_directory / "configs").mkdir(parents=True)
    (package_directory / "__init__.py").write_text(PACKAGE_INIT, encoding="utf-8")
    (package_directory / "configs" / "agent.yaml").write_text(AGENT_YAML, encoding="utf-8")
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


# ---- Loading ----


def test_loads_packaged_mapping(fixture_package: str) -> None:
    mapping = load_packaged_yaml_mapping(fixture_package, RESOURCE_PATH)

    assert mapping == {"name": "analyst", "region": "${env:TEST_REGION:-us-east-1}", "retries": 2}


def test_loads_packaged_settings_with_environment_and_overrides(fixture_package: str) -> None:
    settings = load_packaged_settings(
        fixture_package,
        RESOURCE_PATH,
        PackagedAgentSettings,
        overrides={"retries": 5},
        environment={"TEST_REGION": "eu-west-1"},
    )

    assert settings == PackagedAgentSettings(name="analyst", region="eu-west-1", retries=5)


def test_packaged_validation_error_names_the_resource(fixture_package: str) -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        load_packaged_settings(
            fixture_package, RESOURCE_PATH, PackagedAgentSettings, overrides={"retries": "many"}
        )

    assert caught.value.details["source"] == f"{fixture_package}:{RESOURCE_PATH}"
    assert "- retries: Input should be a valid integer" in caught.value.message


# ---- Failures ----


def test_missing_resource_raises_file_not_found(fixture_package: str) -> None:
    with pytest.raises(ConfigurationFileNotFoundError) as caught:
        load_packaged_yaml_mapping(fixture_package, "configs/absent.yaml")

    assert caught.value.details["package"] == fixture_package
    assert caught.value.details["resource_path"] == "configs/absent.yaml"


def test_missing_package_raises_file_not_found() -> None:
    with pytest.raises(ConfigurationFileNotFoundError, match="no_such_package_anywhere"):
        load_packaged_yaml_mapping("no_such_package_anywhere", RESOURCE_PATH)


def test_directory_resource_raises_plain_configuration_error(fixture_package: str) -> None:
    with pytest.raises(ConfigurationError) as caught:
        load_packaged_yaml_mapping(fixture_package, "configs")

    assert type(caught.value) is ConfigurationError


@pytest.mark.parametrize("package_name", ["", ".config", "..config"])
def test_invalid_package_name_raises_plain_configuration_error(package_name: str) -> None:
    with pytest.raises(ConfigurationError) as caught:
        load_packaged_yaml_mapping(package_name, RESOURCE_PATH)

    assert type(caught.value) is ConfigurationError
    assert "absolute dotted module name" in caught.value.message
    assert caught.value.details["package"] == package_name
