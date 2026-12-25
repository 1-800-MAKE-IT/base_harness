"""Unit tests for ``PromptLibrary.render``.

Contract under test
-------------------
- ``render`` returns the rendered text and its version label, from the manifest of the
  directory holding the template: ``name@unversioned#<12>`` without an entry,
  ``name@v<N>#<12>`` when the entry matches the files, plus ``+dirty`` when it does not.
- Directories are searched in order: the application's directory wins over the default
  one, for the text and for the manifest that labels it, and a template found only in
  the default directory takes its label from the default directory's manifest.
- An unknown name raises ``PromptNotFoundError``, and a directory that does not exist raises
  ``ConfigurationError``.
- A BOM is not part of the prompt.
- A missing variable raises ``PromptRenderError`` (``StrictUndefined``), cause chained.

Real template files under ``tmp_path``; no git.
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import jinja2
import pytest

from base_harness.errors import ConfigurationError, PromptNotFoundError, PromptRenderError
from base_harness.prompts import (
    PromptLibrary,
    PromptVersionEntry,
    PromptVersionManifest,
    default_prompt_directory,
    template_fingerprint,
)
from base_harness.prompts.version_manifest import write_manifest
from base_harness.types import PromptName

type TreeWriter = Callable[[Path, Mapping[str, str]], Path]
type RecordedEntries = Callable[[str], dict[PromptName, PromptVersionEntry]]

GREETING = PromptName("greeting")
FAREWELL = PromptName("farewell")
GREETING_FILES = {
    "greeting.md.j2": 'Hello {{ user_name }}.\n{% include "fragments/sign_off.md.j2" %}',
    "fragments/sign_off.md.j2": "Goodbye.\n",
}


def nothing_recorded(_fingerprint: str) -> dict[PromptName, PromptVersionEntry]:
    return {}


def current_recorded(fingerprint: str) -> dict[PromptName, PromptVersionEntry]:
    return {GREETING: PromptVersionEntry(version=3, fingerprint=fingerprint)}


def stale_recorded(_fingerprint: str) -> dict[PromptName, PromptVersionEntry]:
    return {GREETING: PromptVersionEntry(version=3, fingerprint="0" * 64)}


@pytest.mark.parametrize(
    ("recorded_entries", "expected_label"),
    [
        (nothing_recorded, "greeting@unversioned#{short}"),
        (current_recorded, "greeting@v3#{short}"),
        (stale_recorded, "greeting@v3#{short}+dirty"),
    ],
    ids=["unversioned", "versioned", "dirty"],
)
def test_render_returns_the_text_and_its_version_label(
    tmp_path: Path,
    write_tree: TreeWriter,
    recorded_entries: RecordedEntries,
    expected_label: str,
) -> None:
    prompts = write_tree(tmp_path / "prompts", GREETING_FILES)
    environment = jinja2.Environment(loader=jinja2.FileSystemLoader(prompts))
    fingerprint = template_fingerprint(environment, "greeting.md.j2")
    write_manifest(prompts, PromptVersionManifest(prompts=recorded_entries(fingerprint)))

    rendered = PromptLibrary([prompts]).render(GREETING, {"user_name": "Ada"})

    assert rendered.text == "Hello Ada.\nGoodbye.\n"
    assert rendered.version_label == expected_label.format(short=fingerprint[:12])


def test_the_application_directory_wins_over_the_default_directory(
    tmp_path: Path, write_tree: TreeWriter
) -> None:
    application = write_tree(tmp_path / "application", {"greeting.md.j2": "\ufeffapplication"})
    default = write_tree(
        tmp_path / "default", {"greeting.md.j2": "default", "farewell.md.j2": "farewell"}
    )
    default_entry = PromptVersionEntry(version=5, fingerprint="0" * 64)
    default_entries = {GREETING: default_entry, FAREWELL: default_entry}
    write_manifest(default, PromptVersionManifest(prompts=default_entries))
    library = PromptLibrary([application, default])

    rendered = library.render(GREETING, {})
    default_only = library.render(FAREWELL, {})

    assert rendered.text == "application"
    assert rendered.version_label.startswith("greeting@unversioned#")
    assert default_only.version_label.startswith("farewell@v5#")


def test_an_unknown_name_raises_not_found(tmp_path: Path, write_tree: TreeWriter) -> None:
    prompts = write_tree(tmp_path / "prompts", GREETING_FILES)

    with pytest.raises(PromptNotFoundError) as raised:
        PromptLibrary([prompts]).render(PromptName("missing"), {})

    assert raised.value.details["name"] == "missing"


def test_a_missing_directory_raises(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="does not exist"):
        PromptLibrary([tmp_path / "prompts", default_prompt_directory()])


def test_a_missing_variable_raises_a_render_error(tmp_path: Path, write_tree: TreeWriter) -> None:
    prompts = write_tree(tmp_path / "prompts", GREETING_FILES)

    with pytest.raises(PromptRenderError) as raised:
        PromptLibrary([prompts]).render(GREETING, {})

    assert isinstance(raised.value.__cause__, jinja2.UndefinedError)
