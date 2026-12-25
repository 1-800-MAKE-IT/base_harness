# Contracts: `prompts/` (WP-L2) and `skills/` (WP-N3)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

---

## prompts/ (layer 3: imports `errors`, `types`, `config`, `jinja2` and the standard library)

What it does:
- **Templates** are `<name>.md.j2` files directly inside a prompts directory, with no
  frontmatter. **Fragments** live in `<directory>/fragments/` and are pulled in with
  `{% include "fragments/<file>.md.j2" %}`.
- **Versions** live in `<directory>/prompt_versions.json`, which maps each root template
  name to `{version, fingerprint}`.
- **Logs:** every rendered prompt carries a version label such as
  `react_agent_system@v3#abcdef123456`. A `+dirty` suffix is added when the files differ
  from the manifest.

### `prompt_library.py` (R, target 110 lines)
```python
TEMPLATE_SUFFIX: Final = ".md.j2"

class PromptLibrary:
    def __init__(self, directories: Sequence[Path]) -> None
    def render(self, name: PromptName, variables: Mapping[str, object]) -> RenderedPrompt
    def version_label(self, name: PromptName) -> str

def default_prompt_directory() -> Path   # base_harness/prompt_templates (importlib.resources.files)
```
- The constructor builds one environment:
  `jinja2.Environment(loader=FileSystemLoader([str(d) for d in directories]), undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True)`.
  Directories are searched in the order given: the application's first, the library's
  default directory last.
- It reads each directory's manifest once with `read_manifest`, into a dict keyed by
  `Path(directory).resolve()`.
- `render` does these steps in order:
  1. Gets the template `f"{name}{TEMPLATE_SUFFIX}"`. `jinja2.TemplateNotFound` becomes
     `PromptNotFoundError` (details: `name`, `directories`).
  2. Renders it with `**variables`. `jinja2.UndefinedError` and
     `jinja2.TemplateError` become `PromptRenderError` (details: `name`), with the cause
     chained.
  3. Returns `RenderedPrompt` with `version_label(name)`.
- `version_label` needs no variables, so a prompt's version is known before it is rendered:
  1. Gets the template as `render` does, with the same error.
  2. Computes `template_fingerprint(environment, template_name)`.
  3. Returns `version_label_for(name, entry, fingerprint)`, where `entry`
     comes from the manifest of the directory holding the template, looked up with
     `Path(template.filename).resolve().parent`. Jinja normalises the filename, so both
     sides are resolved. `entry` is `None` when that manifest has no entry for `name`.

### `rendered_prompt.py` (~)
- `@dataclass(frozen=True, slots=True) class RenderedPrompt{name: PromptName, text: str, version_label: str}`.
  Its other landed fields are deleted.
- `version_label_for(name, entry: PromptVersionEntry | None, fingerprint: str) -> str`.
  The signature changes so that the dirty rule lives here; the label formats are
  unchanged:
  - `entry is None` gives `f"{name}@unversioned#{fingerprint[:12]}"`;
  - otherwise it gives `f"{name}@v{entry.version}#{fingerprint[:12]}"`, plus `"+dirty"`
    when `entry.fingerprint != fingerprint`.

### `fingerprinting.py` (R, target 70 lines)
`template_fingerprint(environment: jinja2.Environment, template_name: str) -> str`:
1. Starting from `template_name`, it collects each template's source with
   `environment.loader.get_source(environment, name)` and follows
   `jinja2.meta.find_referenced_templates(environment.parse(source))` transitively, with
   a visited set.
2. A `None` reference (a dynamic include) raises `PromptRenderError("Dynamic includes
   cannot be versioned.")`.
3. The result is the sha256 hex digest over the sorted names, each added as
   `name + "\0" + source + "\0"`.

### `version_manifest.py` (~, target 90 lines)
- `MANIFEST_FILE_NAME = "prompt_versions.json"`.
- `PromptVersionEntry(HarnessDataModel){version: int = Field(ge=1), fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")}`.
- `PromptVersionManifest(HarnessDataModel){prompts: FrozenMapping[PromptName, PromptVersionEntry] = Field(default_factory=ImmutableMapping)}`.
- `read_manifest(directory) -> PromptVersionManifest`: a missing file gives an empty
  manifest.
- `parse_manifest_text(text) -> PromptVersionManifest`: `model_validate_json`, where
  `ValidationError` becomes `PromptManifestError`.
- `serialise_manifest(manifest) -> str`: `json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"`.
- `write_manifest(directory, manifest)`.
- **Delete** the repeated-key machinery and `parse_manifest_bytes`.

### `versioning.py` (R, replaces planning, operations and git; target 120 lines)
```python
def root_template_names(directory: Path) -> tuple[PromptName, ...]   # *.md.j2 directly in directory (directory.iterdir(), so a missing directory raises FileNotFoundError), sorted, suffix removed
def current_fingerprints(directory: Path) -> dict[PromptName, str]   # Environment(FileSystemLoader(directory)) + template_fingerprint
def committed_manifest(directory: Path) -> PromptVersionManifest     # see below
def planned_manifest(committed: PromptVersionManifest, fingerprints: Mapping[PromptName, str]) -> PromptVersionManifest
def record(directory: Path) -> tuple[PromptName, ...]                # writes the plan; returns names whose entry changed
def stale_prompts(directory: Path) -> tuple[PromptName, ...]         # names whose working-tree entry differs from the plan
def git_commit_of(directory: Path) -> str | None                     # see below
```
- `committed_manifest` runs
  `subprocess.run(["git", "-C", str(directory), "show", f"HEAD:./{MANIFEST_FILE_NAME}"], capture_output=True, check=False, env=<os.environ without GIT_DIR and GIT_WORK_TREE>)`.
  Git sets `GIT_DIR` for hooks. In a linked worktree, an inherited `GIT_DIR` makes `-C`
  resolve `./` against the wrong root, so both variables are removed for this call.
  First it runs `git -C <directory> rev-parse --git-dir` with the same environment and
  `check=True`. When git cannot open the repository (not a repository, or one git refuses
  as unsafe) the raw `CalledProcessError` propagates and git's own message reaches stderr;
  otherwise `record` would reset every version to 1.
  After that, a non-zero return code from `show` can only mean no commit yet or the file
  not committed: it returns an empty manifest. Otherwise it parses the output.
- A template's includes must live in its own directory. Rendering could find a fragment
  in a later directory, but versioning reads one directory, so `record` raises a raw
  `TemplateNotFound`.
- `planned_manifest` is pure:
  - an unchanged fingerprint keeps its committed entry;
  - a changed one gets the committed version + 1 and the new fingerprint;
  - a new name gets version 1;
  - committed entries of removed templates are kept, so versions never repeat.
- `record` writes `planned_manifest(committed_manifest(d), current_fingerprints(d))` to
  the working tree.
- `stale_prompts` compares that plan with `read_manifest(d)`: missing, different or
  extra entries are stale.
- `git_commit_of` returns the output of
  `git -C <directory> describe --always --dirty --abbrev=40 --exclude=*`, run without
  `GIT_DIR` and `GIT_WORK_TREE`: the full hash, plus `-dirty` when tracked files changed.
  It is `None` when git is not installed or fails: a deployed application has neither.

### `versioning_cli.py` (R, target 70 lines)
`main(argv: Sequence[str] | None = None) -> int` uses `argparse`, with two subcommands.
The directory arguments stay the strings given (printed as given, so the `Run:` line
pastes into a shell on any platform). They become `Path` only for the library calls.
- `record DIRECTORY...` prints `"<directory>: recorded <names>"` or
  `"<directory>: unchanged"` for each directory, and returns 0.
- `check DIRECTORY...` prints `"<directory>: stale: <names>"` for each stale directory,
  then `"Run: base-harness-prompts record <directories>"`, and returns 1. Otherwise it
  prints `"prompt versions are current"` and returns 0.
- The `pyproject.toml` script entry is unchanged.

### `.githooks/pre-commit` (~)
`exec uv run --no-sync base-harness-prompts check src/base_harness/prompt_templates`.
WP-N6 and WP-N7 append their own prompts directories to this line.

### `prompt_templates/` (~)
Keep `__init__.py`. Add `prompt_versions.json` holding exactly
`serialise_manifest(PromptVersionManifest())`, so the first `record` changes nothing. WP-N4 adds the library's templates and records them.

### `__init__.py` (R)
Re-export `PromptLibrary`, `RenderedPrompt`, `TEMPLATE_SUFFIX`, `default_prompt_directory`,
`PromptVersionEntry`, `PromptVersionManifest`, `MANIFEST_FILE_NAME`, `read_manifest`,
`template_fingerprint`, `record`, `stale_prompts` and `git_commit_of`.

**Delete:** `prompt_metadata.py`, `template_text.py`, `template_sources.py`,
`template_loader.py`, `root_prompts.py`, `prompt_directory.py`, `git_repository.py`,
`version_planning.py` and `versioning_operations.py`.

### Tests (delete every other file in `tests/unit/prompts/` and `tests/integration/prompts/`)

Keep both `conftest.py` files, cut down to the fixtures the tests below use:
- `tests/unit/prompts/conftest.py`: `write_tree`;
- `tests/integration/prompts/conftest.py`: `git_environment` (autouse), `git_outcome`, `git`,
  `repository_root`, `write_files` and `commit`.
Delete their other fixtures and helpers.

| File | Tests |
|---|---|
| `unit/prompts/test_prompts_prompt_library.py` | 4: render with a label (parametrised: unversioned, versioned, `+dirty`); app directory wins over default, and a template found only in the default directory takes its label from the default directory's manifest; unknown name raises `PromptNotFoundError`; missing variable raises `PromptRenderError`. |
| `unit/prompts/test_prompts_fingerprinting.py` | 2: changing a fragment included through another fragment (two levels deep) changes the fingerprint; CRLF and LF give the same fingerprint (the text-mode `FileSystemLoader` already normalises line endings, so this pins that behaviour and needs no code of ours). |
| `unit/prompts/test_prompts_versioning.py` | 2: `planned_manifest` rules (parametrised: unchanged, changed, new, removed kept); the manifest round-trips through `serialise_manifest`/`parse_manifest_text`. |
| `integration/prompts/test_prompts_versioning_commands.py` | 5: `git_commit_of` gives the hash, `-dirty` after an edit and `None` outside a repository; outside a repository `record` raises `CalledProcessError` and writes nothing; then, in a temporary git repository: `record` gives v1 and `check` passes; after a template edit `check` fails, `record` gives v2, a second edit and `record` before committing still give v2 (planned against HEAD), and after a commit `check` passes; the CLI exit codes. |
| `integration/prompts/test_prompts_repository_manifests.py` | 1: `stale_prompts` is empty for every directory named in `.githooks/pre-commit`. |

---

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
