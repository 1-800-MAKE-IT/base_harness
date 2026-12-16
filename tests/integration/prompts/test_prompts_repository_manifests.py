"""The repository's own prompt manifests are current: the backstop for commits that skip hooks.

Contract under test
-------------------
Merges, rebases, cherry-picks and reverts never run the pre-commit hook, and a clone may
not have installed it. So this test checks, against this repository's real ``HEAD``,
that ``check_working_tree`` finds nothing stale in:
- the library's packaged ``prompt_templates`` directory (``default_prompt_directory``;
  the uv workspace installs the library editable, so it lies inside this repository);
- every prompts directory that ``discover_prompt_directories`` finds in the index.
A directory without prompts is trivially current, so this passes vacuously until
templates land, and CI catches a stale manifest from then on.

Reads this repository through read-only git commands; writes nothing.
"""

from pathlib import Path

from base_harness.prompts import (
    check_working_tree,
    default_prompt_directory,
    discover_prompt_directories,
)
from base_harness.prompts.git_repository import find_repository_root, list_index_paths


def test_every_prompts_directory_in_this_repository_is_recorded() -> None:
    root = find_repository_root(Path(__file__).resolve().parent)
    indexed_directories = discover_prompt_directories(list_index_paths(root))
    prompts_directories = {default_prompt_directory().resolve()} | {
        (root / directory).resolve() for directory in indexed_directories
    }

    stale = {
        str(directory): check_working_tree(directory) for directory in sorted(prompts_directories)
    }

    assert all(names == () for names in stale.values()), stale
