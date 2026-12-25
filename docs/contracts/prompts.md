# Contracts: `prompts/` and `skills/`

Each module's docstring states its rules in full; this page is the public API and the behaviour
other packages rely on.

## `prompts/`
Layer 3. It imports `errors`, `types`, `config`, `jinja2` and the standard library.

- **Templates** are `<name>.md.j2` files directly inside a prompts directory. **Fragments** live
  in `<directory>/fragments/` and are pulled in with `{% include "fragments/<file>.md.j2" %}`.
- **Versions** live in `<directory>/prompt_versions.json`, which maps each template name to
  `{version, fingerprint}`. The fingerprint covers the template and everything it includes.
- **Labels** such as `react_agent_system@v3#abcdef123456` go with every prompt, with `+dirty`
  when the files differ from the recorded version.

### `prompt_library.py`
```python
TEMPLATE_SUFFIX: Final = ".md.j2"

def prompt_environment(directories: Sequence[Path]) -> jinja2.Environment   # the one Jinja setup

class PromptLibrary:
    def __init__(self, directories: Sequence[Path]) -> None
    def render(self, name: PromptName, variables: Mapping[str, object]) -> RenderedPrompt
    def version_label(self, name: PromptName) -> str                        # needs no variables

def default_prompt_directory() -> Path                                      # base_harness/prompt_templates
```
- Directories are searched in the order given: the application's first, the library's last. That
  holds for fragments too, so an application fragment replaces the library's of the same name.
- The label comes from the manifest of the directory that holds the template.

| Problem | Error |
|---|---|
| A directory that does not exist | `ConfigurationError` |
| An unknown prompt name | `PromptNotFoundError` |
| A missing variable, or an include whose name is a variable | `PromptRenderError` |
| A template that is not valid Jinja | The raw `TemplateSyntaxError`, with file and line, when the agent is built |

### The other modules
- `rendered_prompt.py`: `RenderedPrompt{name, text, version_label}`, and `version_label_for(name,
  entry, fingerprint)`: `name@unversioned#...` without an entry, else `name@v<N>#...`.
- `fingerprinting.py`: `template_fingerprint(environment, template_name)`, a sha256 over the
  template and every template it references. Line endings do not matter.
- `version_manifest.py`: `PromptVersionEntry{version, fingerprint}`,
  `PromptVersionManifest{prompts}`, `read_manifest` (a missing file is an empty manifest),
  `write_manifest`, `parse_manifest_text` (invalid text raises `PromptManifestError`) and
  `serialise_manifest` (sorted, indented JSON).

### `versioning.py`
The only version reference is the manifest committed at `HEAD`.
- `planned_manifest(committed, fingerprints)`: an unchanged template keeps its entry, a changed
  one gets the committed version + 1, a new one gets version 1, and removed ones are kept, so a
  version number never repeats.
- `record(directory)` writes the plan and returns the names that changed.
- `stale_prompts(directory)` returns the names whose entry on disk differs from the plan.
- A directory git cannot read raises a raw `CalledProcessError`: treated as empty, it would reset
  every version to 1.
- Versioning reads one directory, so a template and its fragments must live in the same one.
- `git_commit_of(directory)` is the full commit hash, plus `-dirty` when tracked files changed, or
  `None` without git or a repository.

### `versioning_cli.py`
`base-harness-prompts record DIRECTORY...` and `check DIRECTORY...`. `check` exits 1 when a
version is stale and prints the `record` command to run. `.githooks/pre-commit` runs `check` on
every prompts directory of this repository. It reads the files on disk, not the git index.

### `__init__.py`
Re-exports exactly: `PromptLibrary`, `RenderedPrompt`, `TEMPLATE_SUFFIX`,
`default_prompt_directory`, `PromptVersionEntry`, `PromptVersionManifest`, `MANIFEST_FILE_NAME`,
`read_manifest`, `template_fingerprint`, `record`, `stale_prompts` and `git_commit_of`.

### Tests

| File | What it proves |
|---|---|
| `unit/prompts/test_prompts_prompt_library.py` | Text and label (unversioned, versioned, dirty); directory order; each error of the table. |
| `unit/prompts/test_prompts_fingerprinting.py` | Nested fragments count; line endings do not; dynamic includes are refused. |
| `unit/prompts/test_prompts_versioning.py` | The planning rules; the manifest text. |
| `integration/prompts/test_prompts_versioning_commands.py` | `record`, `check`, the CLI and `git_commit_of` in real git repositories. |
| `integration/prompts/test_prompts_repository_manifests.py` | This repository's own versions are current. |

## `skills/`
Layer 4. It imports `tools`, `config`, `errors`, `types`, `pydantic`, and `anthropic.types` and
`langchain_core` for the `AgentTool` signatures.

A skill is `<skills directory>/<skill-name>/SKILL.md`: YAML frontmatter between two `---` lines,
then a Markdown body.

### `skill_catalogue.py`
- `SKILL_FILE_NAME = "SKILL.md"`; `LOAD_SKILL_TOOL_NAME = "load_skill"`, used by the index text
  and by the tool.
- `SkillMetadata(HarnessSettings)`, the frontmatter: `name` (matches `[a-z][a-z0-9-]{0,63}` and
  equals the directory name) and `description` (one non-empty line).
- `Skill{name, description, body}` is a frozen dataclass; the body is stripped.
- `load_skill_catalogue(directory) -> Mapping[SkillName, Skill]` loads every subdirectory that
  holds a `SKILL.md`, in sorted order, and ignores the rest. A BOM and CRLF line endings are fine.
  - A missing directory raises a raw `FileNotFoundError`.
  - Missing `---` lines, or a name that differs from the directory's, raise `SkillFormatError`
    with `details={"path"}`.
  - Invalid frontmatter raises the raw YAML or Pydantic error, with a note that names the file.
- `skills_index_text(skills) -> str` is a header line and one `- <name>: <description>` line per
  skill, or `""` without skills.

### `load_skill_tool.py`
`LoadSkillTool(skills)` is an `AgentTool` over the agent's selected skills. Its argument is
`skill_name` (`LoadSkillArguments`). It returns the skill's body; invalid arguments and an unknown
name give an error outcome the model can act on.

### `__init__.py`
Re-exports exactly: `SKILL_FILE_NAME`, `SkillMetadata`, `Skill`, `load_skill_catalogue`,
`skills_index_text`, `LoadSkillArguments` and `LoadSkillTool`.

### Tests (`tests/unit/skills/`)
- `test_skills_catalogue.py`: two skills load, with the index text; missing `---` lines, a wrong
  name and a two-line description each raise and name the file.
- `test_skills_load_skill_tool.py`: a known skill, an unknown one, and missing arguments.
