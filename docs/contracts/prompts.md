# Contracts: `prompts/` and `skills/` (WP4)

`prompts/` is layer 3. It imports `errors`, `types` and `config`, plus `jinja2`.
`skills/` is layer 4. It imports `prompts`, `tools`, `config`, `errors` and `types`.
- WP4 starts once WP1 has landed. `tools/` (WP5) may still be landing in parallel, so
  write `skills/load_skill_tool.py` against `contracts/tools.md` and leave its test
  until WP5 exists.
- If WP5 is not yet present when you finish, report it, and the orchestrator will run
  that test later.

All YAML (frontmatter) goes through the one config pipeline: it is parsed with
`config.parse_yaml_mapping` and validated with `config.validate_settings` (strict JSON
mode, core.md). A frontmatter value that looks like a number, boolean, null or date must
be quoted.

---

## Prompt file format

```
<prompts_directory>/
├── prompt_versions.json          manifest (written by `base-harness-prompts record` only)
├── react_agent_system.md.j2      root prompt: frontmatter required, name == file stem
└── fragments/
    └── emit_output_rules.md.j2   fragment: frontmatter optional, included by root prompts
```

```markdown
---
name: react_agent_system
description: System prompt for a ReAct agent that ends with emit_output.
inputs: [agent_name, agent_role, emit_tool_name, skills]
---
{% include "fragments/emit_output_rules.md.j2" %}
...
```

## `prompts/`

| File | Contract |
|---|---|
| `prompt_metadata.py` | `class PromptMetadata(HarnessSettings)`: `name: PromptName` (`^[a-z][a-z0-9_]{0,63}$`), `description: str` (not empty or blank) and `inputs: tuple[str, ...] = ()`. Inputs must be unique ASCII identifiers and may not use names Jinja binds itself (`JINJA_BOUND_NAMES`: `self`, `loop`, `super`, `caller`, `varargs`, `kwargs`, `true`, `false`, `none`, `range`, `namespace`). `PromptNameField` (`Annotated[PromptName, AfterValidator]`) is the field type of every prompt name (frontmatter `name`, manifest keys), and `is_valid_prompt_name(value) -> bool` is the same rule as a plain check. Validators raise `ValueError` (never a `HarnessError`); `split_frontmatter` turns the resulting `ConfigurationError` into `PromptFormatError`. |
| `template_text.py` | `normalise_template_bytes(raw: bytes, *, source_description: str) -> str` decodes UTF-8 (a decode error becomes `PromptFormatError`), drops a BOM and normalises CRLF and CR to LF. `split_frontmatter(text, *, source_description) -> tuple[PromptMetadata \| None, str]`: frontmatter is a leading `---\n...\n---\n` block, parsed with `config.parse_yaml_mapping` and validated as `PromptMetadata` with `config.validate_settings`. Text whose first line is not exactly `---` has no frontmatter. An unterminated block raises `PromptFormatError`. A `ConfigurationError` from the frontmatter is re-raised as `PromptFormatError`, with the cause chained. |
| `template_sources.py` | The one safe way from a template name to a file. `canonical_template_name(name) -> str \| None` returns the clean `/`-joined segments (`./a//b` is `a/b`), or `None` when the name cannot name a file inside a prompts directory: a `..` segment or a backslash (`jinja2.loaders.split_template_path` rejects both), an absolute name (leading `/`), a segment holding `:` (a Windows drive such as `C:`), or nothing left. `template_file_path(directory, canonical_name) -> Path` joins with `posixpath.join`, as Jinja's `FileSystemLoader` does. `read_directory_template(directory, template_name) -> str \| None` is the working-tree `TemplateSourceReader`: the normalised source, frontmatter kept, or `None` when the name is not canonicalisable or the file is absent. |
| `fingerprinting.py` | `type TemplateSourceReader = Callable[[str], str \| None]` (a canonical name to a normalised source; abstracts the working tree versus the git index). `collect_template_sources(root_template_name, read_source) -> ImmutableMapping[str, str]` is the **snapshot** of a template tree: canonical name to normalised source (frontmatter included) for the root plus every template it includes, extends or imports, transitively, each read exactly once (`jinja2.Environment().parse` on each body + `jinja2.meta.find_referenced_templates`). `fingerprint_template_sources(sources) -> str` is the sha256 hex over the snapshot, ordered by name and framed as `name\0source\0`. `compute_fingerprint(root_template_name, read_source)` is the two steps. A missing template raises `PromptNotFoundError` (details `template`, and `included_by` for an include); a cycle raises `PromptFormatError("include cycle: a -> b -> a")`; a dynamic include (a name that is not a literal string), an include name that `canonical_template_name` rejects (details `template`, `included_by`) and a Jinja syntax error raise `PromptFormatError`. |
| `template_loader.py` | `class FrontmatterStrippingLoader(jinja2.BaseLoader)`: `__init__(sources: Mapping[str, str])` over a snapshot. `get_source` canonicalises the name, looks it up in the snapshot (missing or invalid: `TemplateNotFound`), strips the frontmatter and returns `(body, canonical_name, None)`: a snapshot never changes, so it is always up to date. Subclassing Jinja's `BaseLoader` is the one sanctioned third-party inheritance. `render_template_sources(sources, template_name, variables) -> str` renders from the snapshot in a fresh `jinja2.Environment(loader=FrontmatterStrippingLoader(sources), undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True, trim_blocks=True, lstrip_blocks=True, auto_reload=False)`; `auto_reload` is pinned off because nothing is read from files at render time. Jinja errors become `PromptRenderError` (details `jinja_error`), chained. |
| `rendered_prompt.py` | `@dataclass(frozen=True, slots=True) class RenderedPrompt`: `name: PromptName`, `text: str`, `version: int \| None`, `fingerprint: str`, `is_dirty: bool` and `version_label: str` (`"name@v3#abcdef123456"`, plus `+dirty` exactly when the fingerprint differs from the manifest entry, or `"name@unversioned#..."` when it is absent from the manifest). An unversioned prompt is never dirty. The label shows the current fingerprint. `RenderedPrompt.create(name, text, *, fingerprint, recorded_entry)` derives `version`, `is_dirty` and `version_label` from the manifest entry (or `None`); `version_label_for(name, version, fingerprint, *, is_dirty)` is the label rule. |
| `version_manifest.py` | `class PromptVersionEntry(HarnessDataModel)`: `version: int` (`>= 1`) and `fingerprint: str` (64 lowercase hex characters). `class PromptVersionManifest(HarnessDataModel)`: `prompts: FrozenMapping[PromptName, PromptVersionEntry] = Field(default=ImmutableMapping())`. `MANIFEST_FILE_NAME = "prompt_versions.json"`. `read_manifest(path) -> PromptVersionManifest` returns an empty manifest when the file is absent, and raises `PromptManifestError` when the bytes, JSON or schema are invalid. `parse_manifest_text(text, *, source_description)` (a key repeated in one JSON object is rejected) and `parse_manifest_bytes(raw, *, source_description)` (strict UTF-8 first, for manifests read from git). `serialise_manifest(manifest) -> str` writes sorted keys, a 2-space indent and a trailing newline (canonical). `write_manifest(path, manifest)` writes the canonical text as UTF-8 bytes (LF on every platform), only when the file's bytes differ. |
| `version_planning.py` | `plan_manifest(fingerprints: Mapping[PromptName, str], committed_manifest: PromptVersionManifest) -> ManifestPlan`. `ManifestPlan` is frozen: `manifest` and `changes: tuple[PromptVersionChange, ...]` (sorted by name), where `PromptVersionChange{name, previous_version \| None, new_version, fingerprint}`. The **only** reference is the manifest committed at `HEAD`:<br>1. A fingerprint equal to the committed entry keeps its version.<br>2. A different fingerprint gets the committed version + 1.<br>3. A prompt with no committed entry starts at 1.<br>4. A committed entry whose prompt no longer exists is kept unchanged, so versions never repeat: a re-added prompt continues after its old versions.<br>A change is reported when `new_version` differs from the committed version. Because nothing but the commit is consulted, planning is idempotent until the next commit (editing and recording twice still gives committed + 1). Pure and deterministic. `stale_names(planned, recorded) -> tuple[PromptName, ...]`: the names, sorted, whose entries differ between two manifests (present in one only included); empty means current. |
| `root_prompts.py` | `ROOT_PROMPT_SUFFIX = ".md.j2"` and `root_template_name(name) -> str`. `list_root_prompt_names(list_files: Iterable[str]) -> tuple[PromptName, ...]` treats files `*.md.j2` directly in the prompts directory (not in subfolders) as root prompts. `read_root_prompt_metadata(name, read_source) -> PromptMetadata` enforces that frontmatter exists and that `name` equals the stem, otherwise raising `PromptFormatError`. `PROMPT_DIRECTORY_NAMES` and `discover_prompt_directories(paths: Iterable[str]) -> tuple[str, ...]`: directories (sorted) that directly contain at least one `*.md.j2` and are named `prompts` or `prompt_templates`. `validated_root_fingerprints(root_names, read_source) -> dict[PromptName, str]` checks each root's frontmatter, then fingerprints it, so a malformed template is never recorded. `in_prompt_directory(directory_description)` is a context manager that re-raises a `PromptError` as the same class with the directory appended to the message and added to the details (`prompts_directory`), chained. |
| `prompt_directory.py` | `class PromptDirectory(directory: Path)` (internal, not re-exported): one search directory. It raises `PromptNotFoundError` when the path is not a directory. It exposes `manifest` (read lazily, once), `read_source(name)` (`read_directory_template`), `root_names()` and `holds_root(name)`. It renders nothing: rendering works on snapshots. |
| `prompt_library.py` | `class PromptLibrary`: `__init__(search_directories: Sequence[Path])` fails fast with `PromptNotFoundError` for an empty sequence or a path that is not a directory. The first directory holding a root prompt wins, so applications put their own directory before `default_prompt_directory()`. Methods: `metadata(name) -> PromptMetadata` (raises `PromptNotFoundError`, listing the available names and the searched directories); `list_prompts() -> tuple[PromptMetadata, ...]` (sorted, first directory winning); `render(name, variables: Mapping[str, object], *, optional_variables: Set[str] = frozenset()) -> RenderedPrompt`. `render` takes **one snapshot** of the tree from the root's own directory (`collect_template_sources`; includes never cross directories, and cycles, dynamic or invalid includes, syntax errors and bad frontmatter fail with `PromptFormatError`, missing includes with `PromptNotFoundError`), reads the root's frontmatter from it, checks the variables (`PromptRenderError` when a declared input is missing, or a supplied variable is neither declared nor in `optional_variables`), then renders **and** fingerprints that same snapshot, so the text and its label always describe the same bytes. It attaches the entry of that directory's manifest. Errors name their directory. `default_prompt_directory() -> Path` returns `base_harness/prompt_templates` via `importlib.resources.files`, so it works from wheels. It raises `PromptNotFoundError` if the package is not on the file system. |
| `git_repository.py` | A thin, typed, **read-only** wrapper over the `git` CLI (`subprocess.run`, list arguments, no shell, `check=False`, stdin closed, `--literal-pathspecs`, decoded as UTF-8). `find_repository_root(start: Path) -> Path`. `list_index_paths(root) -> tuple[str, ...]` (`git ls-files -z`). `read_index_file(root, path) -> bytes` (`git cat-file blob :<path>`: the raw blob, never a textconv). `read_head_file(root, path) -> bytes \| None`: `None` when there is no commit yet (`git rev-parse --verify --quiet HEAD` exits 1) or `HEAD` holds no regular file at `path` (`ls-tree`); then `cat-file blob`. Every other failure (outside a repository included) raises `PromptManifestError`, with the git stderr in the details. It inherits `GIT_INDEX_FILE` from the environment, so a hook reads the index git commits. |
| `versioning_operations.py` | `discover_prompt_directories` (re-exported from `root_prompts`). Nothing here touches the git index. `record_working_tree(prompts_directory: Path) -> ManifestPlan` validates and fingerprints the working-tree root prompts, plans against `HEAD:<prompts_directory>/prompt_versions.json` (empty before the first commit or when absent) and writes the canonical manifest to the working tree only; a malformed prompt fails before anything is written. `prompts_directory` must lie inside a git working tree. `check_working_tree(prompts_directory) -> tuple[PromptName, ...]` returns the `stale_names` of the working-tree manifest against that plan and writes nothing. `@dataclass(frozen=True, slots=True) class StalePrompts`: `prompts_directory: str` (repository-relative), `names: tuple[PromptName, ...]`. `check_index(root: Path) -> tuple[StalePrompts, ...]`: for every prompts directory discovered in the index, plans from **staged** content against `HEAD` and compares with the **staged** manifest (empty when not staged); returns the stale directories only. Errors name the directory (`<directory> (git index)` for the index). |
| `versioning_cli.py` | `main(argv: Sequence[str] \| None = None) -> int` (argparse, no click), installed as the console script `base-harness-prompts`. Commands:<br>- `record <prompts_directory>...`: the explicit developer command (`record_working_tree`); one line per version that differs from `HEAD` (`<name> v1 -> v2`, `<name> new at v1`), or `prompt versions match HEAD`.<br>- `check <prompts_directory>...`: read-only (`check_working_tree`).<br>- `check --staged`: read-only (`check_index` for the repository holding the current directory); takes no directories. The pre-commit hook runs exactly this.<br>`check` exits 1 when anything is stale, listing the names on stdout and a hint on stderr (run `record`; for `--staged`, also stage each changed template with its `prompt_versions.json`). Errors print `HarnessError.render()` to stderr and exit 2; usage errors exit 2. This is the library's only module that prints. |
| `__init__.py` | Re-exports the public names above, except `git_repository`, `prompt_directory` and `versioning_cli`. |

Also create, at the repo root:
- `.githooks/pre-commit`: `#!/bin/sh`, then `exec uv run --no-sync base-harness-prompts check --staged`. It only checks; it never edits a file, the index or the message.
- `.gitattributes` entries forcing `eol=lf` for `.githooks/*` and `*.j2`.

The orchestrator enables the hook with `git config core.hooksPath .githooks`. The hook file must be committed executable (`git update-index --chmod=+x .githooks/pre-commit` on Windows).

Why there are no commit-mutating hooks: a hook that stages files or edits the message cannot be made reliable across git's commit paths (merge, rebase, cherry-pick and revert skip `pre-commit`; a partial commit builds a temporary index; an amend re-runs the hooks on a commit that already holds its changes). So `record` is explicit, the hook only refuses a stale commit, and the committed manifest itself ties each version to its commit (no trailers). Commits that skip hooks are caught by a repository test that checks every prompts directory of this repository against `HEAD` (CI).

**Tests** use real git repositories created in `tmp_path` (`git init`, `git -c user.name=t -c user.email=t@example.invalid commit`). They cover:
- **Format and rendering:**
  - frontmatter parsing, including the failure cases;
  - CRLF and BOM handling;
  - template names: escapes, absolute and drive-letter names rejected;
  - render variable rules;
  - one snapshot per render: an edit that keeps the file's size and modification time
    shows in both the text and the fingerprint;
  - the dirty label.
- **Fingerprints:**
  - fingerprints changing when an include changes;
  - cycle detection and invalid include names.
- **Version recording and checking:**
  - planning rules against `HEAD` only, tombstones for deleted prompts, idempotence until
    a commit (edit and record twice: v2, not v3);
  - `record` never touches the index; `check_index` reads staged content only;
  - `read_head_file`: no commit yet versus a git failure;
  - a full commit with `core.hooksPath` pointing at the real `.githooks`: rejected while
    unrecorded, accepted after `record`, nothing edited;
  - this repository's own manifests are current against `HEAD`.

---

## `skills/` (Claude-Code-style skills)

```
<skills_dir>/<skill-name>/SKILL.md      frontmatter: name (== directory name), description
<skills_dir>/<skill-name>/...           optional extra files (not loaded automatically)
```

| File | Contract |
|---|---|
| `skill_metadata.py` | `class SkillMetadata(HarnessSettings)`: `name: SkillName` (`^[a-z0-9][a-z0-9-]{0,63}$`) and `description: str` (1–1024 characters, single paragraph). |
| `skill_document.py` | `@dataclass(frozen=True, slots=True) class SkillDocument{metadata, body: str, skill_file: Path}`. `parse_skill_file(path: Path) -> SkillDocument` uses the `prompts.template_text` normalisation and frontmatter split (frontmatter parsed with `config.parse_yaml_mapping` and validated as `SkillMetadata` with `config.validate_settings`). It raises `SkillFormatError` when the frontmatter is missing, the name differs from the directory name, or the body is empty. |
| `skill_catalogue.py` | `class SkillCatalogue`, immutable. `from_directories(directories: Sequence[Path]) -> SkillCatalogue` scans `*/SKILL.md` one level deep, sorted. The same name twice raises `DuplicateSkillError`, and a missing directory raises `SkillError`. Methods: `get(name) -> SkillDocument` (`SkillNotFoundError`, listing the names); `names()`; `select(names: Sequence[SkillName]) -> SkillCatalogue` (unknown names raise `SkillNotFoundError`); `index_entries() -> tuple[SkillIndexEntry, ...]` (`{name, description}` sorted by name, used as the `skills` prompt variable); `is_empty`. |
| `load_skill_tool.py` | `LOAD_SKILL_TOOL_NAME = "load_skill"`. `class LoadSkillArguments(HarnessDataModel)`: `skill_name: str` (with a `description`). `class LoadSkillConfiguration(HarnessSettings)`: `skill_bodies: FrozenMapping[SkillName, str]` (tools.md defines no tool base classes). `load_skill_specification: ToolSpecification`, defined with `define_tool`: a pure function that returns `"# Skill: <name>\n\n<body>"`, or raises `ValueError("unknown skill 'x'; available: a, b")`, which the executor turns into self-healing feedback. `build_load_skill_tool(catalogue: SkillCatalogue) -> BoundTool` builds the `BoundTool` directly (not through the registry, so this module defines no `TOOL_SPECIFICATIONS`): the configuration holds the selected skills' bodies, validated with `config.validate_settings`, and the execution policy is `ToolExecutionPolicy()`, which defers to the agent's `ToolExecutionSettings`. |
| `__init__.py` | Re-exports. |

Tests cover:
- the parser's failure cases;
- the catalogue's duplicate, missing and select behaviour;
- deterministic index ordering;
- the `load_skill` tool through the real `ToolExecutor`, once WP5 exists.
