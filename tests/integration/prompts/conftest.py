"""Fixtures for the prompt versioning integration tests: real git repositories in ``tmp_path``.

Contract
--------
- ``git_environment`` (autouse): isolates every git call from the developer's machine
  and from a git hook that might be running this test session:
  - removes git's repository variables (``GIT_DIR``, ``GIT_INDEX_FILE``,
    ``GIT_WORK_TREE`` and similar) and points ``GIT_CONFIG_GLOBAL`` at an empty file with
    ``GIT_CONFIG_NOSYSTEM=1``, so no user or system configuration (signing, hooks paths,
    line-ending conversion) applies;
  - makes the hooks' ``uv run --no-sync base-harness-prompts`` resolve to this virtual
    environment (``VIRTUAL_ENV`` and its scripts folder first on ``PATH``) with
    ``UV_OFFLINE=1``, so no hook can reach the network.
- ``repository_root``: a fresh repository (``git init``, branch ``main``) at
  ``tmp_path / "repo"``.
- ``git_outcome``: ``(*arguments) -> tuple[int, str]`` runs ``git -C <repository_root>
  ...`` and returns its exit code and stdout plus stderr, whatever the exit code.
- ``git``: the same, but asserts exit 0 and returns the output only.
- ``write_files``: ``(files) -> None`` writes ``{"/"-separated path: text}`` under the
  repository root as UTF-8 bytes (exact line endings on every platform).
- ``commit``: ``(message) -> str`` runs ``git -c user.name=t -c
  user.email=t@example.invalid commit -m <message>`` (as the contract describes) and
  returns git's output, hook output included.
- ``greeting_prompts_directory``: writes the prompts directory ``app/prompts`` (root
  prompt ``greeting`` with one declared input ``user_name``, including
  ``fragments/sign_off.md.j2``) into the repository, unstaged, and returns its path.
- ``real_hooks_directory``: the repository's own ``.githooks`` folder.

Test modules declare the callable types locally (conftest names cannot be imported).
"""

import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

GREETING_FILES: Mapping[str, str] = {
    "app/prompts/greeting.md.j2": (
        "---\nname: greeting\ndescription: Greets.\ninputs: [user_name]\n---\n"
        'Hello {{ user_name }}.\n{% include "fragments/sign_off.md.j2" %}'
    ),
    "app/prompts/fragments/sign_off.md.j2": "Goodbye.\n",
}

_GIT_REPOSITORY_VARIABLES = (
    "GIT_DIR",
    "GIT_INDEX_FILE",
    "GIT_WORK_TREE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_PREFIX",
    "GIT_EDITOR",
)


@pytest.fixture(autouse=True)
def git_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    for variable_name in _GIT_REPOSITORY_VARIABLES:
        monkeypatch.delenv(variable_name, raising=False)

    empty_configuration = tmp_path_factory.mktemp("git-configuration") / "gitconfig"
    empty_configuration.write_bytes(b"")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(empty_configuration))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    scripts_directory = Path(sys.executable).parent
    monkeypatch.setenv("VIRTUAL_ENV", sys.prefix)
    monkeypatch.setenv("PATH", f"{scripts_directory}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("UV_OFFLINE", "1")


@pytest.fixture
def real_hooks_directory() -> Path:
    return Path(__file__).resolve().parents[3] / ".githooks"


@pytest.fixture
def git_outcome(tmp_path: Path) -> Callable[..., tuple[int, str]]:
    root = tmp_path / "repo"

    def run_git(*arguments: str) -> tuple[int, str]:
        completed = subprocess.run(
            ["git", "-C", str(root), *arguments],
            capture_output=True,
            check=False,
            stdin=subprocess.DEVNULL,
        )
        output = completed.stdout.decode("utf-8") + completed.stderr.decode("utf-8")
        return (completed.returncode, output)

    return run_git


@pytest.fixture
def git(git_outcome: Callable[..., tuple[int, str]]) -> Callable[..., str]:
    def run_git(*arguments: str) -> str:
        exit_code, output = git_outcome(*arguments)
        assert exit_code == 0, output
        return output

    return run_git


@pytest.fixture
def repository_root(tmp_path: Path, git: Callable[..., str]) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    git("init", "--quiet", "--initial-branch=main")
    return root


@pytest.fixture
def write_files(repository_root: Path) -> Callable[[Mapping[str, str]], None]:
    def write(files: Mapping[str, str]) -> None:
        for relative_path, text in files.items():
            file_path = repository_root.joinpath(*relative_path.split("/"))
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_bytes(text.encode("utf-8"))

    return write


@pytest.fixture
def greeting_prompts_directory(
    repository_root: Path, write_files: Callable[[Mapping[str, str]], None]
) -> Path:
    write_files(GREETING_FILES)
    return repository_root / "app" / "prompts"


@pytest.fixture
def commit(git: Callable[..., str]) -> Callable[[str], str]:
    def make_commit(message: str) -> str:
        identity = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")
        return git(*identity, "commit", "-m", message)

    return make_commit
