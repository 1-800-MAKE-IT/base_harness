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
<prompts_dir>/
├── prompt_versions.json          manifest (written by the versioning tools only)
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
| `template_loader.py` | `class FrontmatterStrippingLoader(jinja2.BaseLoader)`: `__init__(search_directories: Sequence[Path])`. `get_source` resolves the name with `jinja2.loaders.split_template_path` (no path escape), picks the first matching directory, normalises the text, strips the frontmatter, and returns an `uptodate` callable based on mtime. Subclassing Jinja's `BaseLoader` is the one sanctioned third-party inheritance. `read_directory_template(directory, template_name) -> str \| None` is the working-tree `read_source`: the normalised source, frontmatter kept, or `None` when the file is absent or the name escapes the directory. |
| `rendered_prompt.py` | `@dataclass(frozen=True, slots=True) class RenderedPrompt`: `name: PromptName`, `text: str`, `version: int \| None`, `fingerprint: str`, `is_dirty: bool` and `version_label: str` (`"name@v3#abcdef123456"`, plus `+dirty` when the fingerprint differs from the manifest, or `"name@unversioned#..."` when it is absent from the manifest). An unversioned prompt is never dirty. The label shows the current fingerprint. `RenderedPrompt.create(name, text, *, fingerprint, recorded_entry)` derives `version`, `is_dirty` and `version_label` from the manifest entry (or `None`); `version_label_for(name, version, fingerprint, *, is_dirty)` is the label rule. |
| `fingerprinting.py` | `type TemplateSourceReader = Callable[[str], str \| None]`. `compute_fingerprint(root_template_name: str, read_source: TemplateSourceReader) -> str` returns the sha256 hex over the normalised source (frontmatter included) of the root plus every template it includes, extends or imports, transitively (`jinja2.Environment().parse` on each body + `jinja2.meta.find_referenced_templates`). Names are canonicalised with `split_template_path` before `read_source` sees them. Inputs are ordered by name and framed as `name\0source\0`. A missing include raises `PromptNotFoundError` (details `included_by`); a cycle raises `PromptFormatError("include cycle: a -> b -> a")`; a dynamic include (a name that is not a literal string) and a Jinja syntax error raise `PromptFormatError`. `read_source` abstracts the working tree versus the git index. |
| `version_manifest.py` | `class PromptVersionEntry(HarnessDataModel)`: `version: int` (`>= 1`) and `fingerprint: str` (64 lowercase hex characters). `class PromptVersionManifest(HarnessDataModel)`: `prompts: FrozenMapping[PromptName, PromptVersionEntry] = Field(default=ImmutableMapping())`. `MANIFEST_FILE_NAME = "prompt_versions.json"`. `read_manifest(path) -> PromptVersionManifest` returns an empty manifest when the file is absent, and raises `PromptManifestError` when the bytes, JSON or schema are invalid. `parse_manifest_text(text, *, source_description)` (a key repeated in one JSON object is rejected) and `parse_manifest_bytes(raw, *, source_description)` (strict UTF-8 first, for manifests read from git). `serialise_manifest(manifest) -> str` writes sorted keys, a 2-space indent and a trailing newline (canonical). `write_manifest(path, manifest)` writes the canonical text as UTF-8 bytes (LF on every platform), only when the file's bytes differ. |
| `version_planning.py` | `plan_manifest(fingerprints: Mapping[PromptName, str], references: Sequence[PromptVersionManifest]) -> ManifestPlan`. `ManifestPlan` is frozen: `manifest` and `changes: tuple[PromptVersionChange, ...]` (sorted by name), where `PromptVersionChange{name, previous_version \| None, new_version, fingerprint}`. Rules, over the entries the references hold for a name:<br>1. If every entry at the **highest** recorded version has the fingerprint, keep that version.<br>2. Otherwise use the highest recorded version + 1.<br>3. A name absent from every reference starts at 1.<br>4. Names not in `fingerprints` are dropped.<br>`previous_version` is the highest recorded version; a change is reported when `new_version` differs from it. Rule 1 looks only at the highest version because versions only increase along a history, so each reference's entry is its history's highest. Keeping it is safe when everyone holding it agrees, and two common flows stay idempotent instead of bumping twice: running `record` before committing, and retrying a commit after the hook already staged a bump (for example after aborting the message editor: HEAD `v1#x`, staged `v2#y`, index content `y` keeps `v2`). A merge whose sides recorded different content under the same version still bumps. It is pure and deterministic (the order of the references does not matter). |
| `root_prompts.py` | `ROOT_PROMPT_SUFFIX = ".md.j2"` and `root_template_name(name) -> str`. `list_root_prompt_names(list_files: Iterable[str]) -> tuple[PromptName, ...]` treats files `*.md.j2` directly in the prompts dir (not in subfolders) as root prompts. `read_root_prompt_metadata(name, read_source) -> PromptMetadata` enforces that frontmatter exists and that `name` equals the stem, otherwise raising `PromptFormatError`. `PROMPT_DIRECTORY_NAMES` and `discover_prompt_directories(paths: Iterable[str]) -> tuple[str, ...]`: directories (sorted) that directly contain at least one `*.md.j2` and are named `prompts` or `prompt_templates`. `validated_root_fingerprints(root_names, read_source) -> dict[PromptName, str]` checks each root's frontmatter, then fingerprints it, so a malformed template is never recorded. `in_prompt_directory(directory_description)` is a context manager that re-raises a `PromptError` as the same class with the directory appended to the message and added to the details (`prompts_directory`), chained. |
| `prompt_directory.py` | `class PromptDirectory(directory: Path)` (internal, not re-exported): one search directory. It raises `PromptNotFoundError` when the path is not a directory. It has **its own** Jinja `Environment(loader=FrontmatterStrippingLoader([directory]), undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True, trim_blocks=True, lstrip_blocks=True)`, so includes resolve inside the root template's own directory only: exactly the files its fingerprint and the hook cover. It also exposes `manifest` (read lazily, once), `read_source(name)`, `root_names()`, `holds_root(name)` and `render_template(template_name, variables)`. Jinja errors become `PromptRenderError`. |
| `prompt_library.py` | `class PromptLibrary`: `__init__(search_directories: Sequence[Path])` fails fast with `PromptNotFoundError` for an empty sequence or a path that is not a directory. The first directory holding a root prompt wins, so applications put their own directory before `default_prompt_directory()`. Each directory is a `PromptDirectory` (one Jinja environment per directory, includes never cross directories). Methods: `metadata(name) -> PromptMetadata` (raises `PromptNotFoundError`, listing the available names and the searched directories); `list_prompts() -> tuple[PromptMetadata, ...]` (sorted, first directory winning); `render(name, variables: Mapping[str, object], *, optional_variables: Set[str] = frozenset()) -> RenderedPrompt`. `render` raises `PromptRenderError` when a declared input is missing, or when a supplied variable is neither declared nor in `optional_variables`. Jinja errors become `PromptRenderError`. It computes the fingerprint from the root's directory **before** rendering, so cycles, dynamic includes and syntax errors fail with `PromptFormatError` and missing includes with `PromptNotFoundError`, and it attaches the version from that directory's manifest. Errors name their directory. `default_prompt_directory() -> Path` returns `base_harness/prompt_templates` via `importlib.resources.files`, so it works from wheels. It raises `PromptNotFoundError` if the package is not on the file system. |
| `git_repository.py` | A thin typed wrapper over the `git` CLI (`subprocess.run`, list arguments, no shell, `check=False`, stdin closed, `--literal-pathspecs`, decoded as UTF-8). `find_repository_root(start: Path) -> Path`. `list_index_paths(root) -> tuple[str, ...]` (`git ls-files -z`). `read_index_file(root, path) -> bytes` (`git cat-file blob :<path>`: the raw blob, never a textconv). `read_revision_file(root, revision, path) -> bytes \| None` (`None` when the revision or path does not exist, or the path is not a regular file; `rev-parse --verify --quiet`, `ls-tree`, then `cat-file blob`). `stage_paths(root, paths)` (`git add -- <paths>`). Every failure raises `PromptManifestError`, with the git stderr in the details. It inherits `GIT_INDEX_FILE` from the environment. |
| `versioning_operations.py` | `discover_prompt_directories` (re-exported from `root_prompts`). `record_working_tree(prompts_dir: Path) -> ManifestPlan` plans from working-tree files against the directory's current manifest and writes the canonical manifest. `check_working_tree(prompts_dir) -> tuple[PromptName, ...]` lists the stale names, sorted (new, changed, or recorded without a template) and writes nothing. `record_index(root: Path) -> tuple[ManifestPlan, ...]` plans every discovered prompts directory from **index** content, using the references `HEAD:<manifest>` and the staged manifest. It writes nothing if any directory fails, then writes the canonical manifests and stages them. `commit_message_trailers(root) -> tuple[str, ...]` compares each staged manifest with `HEAD` and returns `Prompt-Version: <dir>/<name> v<N> (<fingerprint[:12]>)` for each new entry, or each entry whose version changed, sorted. |
| `commit_message_editing.py` | `message_with_trailers(message_text, trailers) -> str` (pure, not re-exported) appends the trailers that are not already lines of the message, in order; it is idempotent. It places them where git reads them: they join a final trailer paragraph (not the subject, every line `Key: value`, for example `Co-Authored-By: ...`); otherwise they form a new paragraph after a blank line; and they always go above a `git commit -v` scissors line. |
| `versioning_cli.py` | `main(argv: Sequence[str] \| None = None) -> int` (argparse, no click), installed as the console script `base-harness-prompts`. Commands:<br>- `record <prompts_dir>...` (working tree; one line per change)<br>- `check <prompts_dir>...` (exit 1 when stale, listing the names)<br>- `pre-commit` (`record_index`)<br>- `prepare-commit-msg <message_file> [source] [sha]` (`message_with_trailers`, writing the file only when it changes; does nothing for `merge`, and when there are no changes)<br>Errors print `HarnessError.render()` to stderr and exit 2. This is the library's only module that prints. |
| `__init__.py` | Re-exports the public names above, except `git_repository`, `prompt_directory`, `commit_message_editing` and `versioning_cli`. |

Also create, at the repo root:
- `.githooks/pre-commit`: `#!/bin/sh`, then `exec uv run --no-sync base-harness-prompts pre-commit`.
- `.githooks/prepare-commit-msg`: `exec uv run --no-sync base-harness-prompts prepare-commit-msg "$@"`.
- `.gitattributes` entries forcing `eol=lf` for `.githooks/*` and `*.j2`.

The orchestrator enables the hooks with `git config core.hooksPath .githooks`. The hook files must be committed executable (`git update-index --chmod=+x .githooks/*` on Windows).

Known limitation of `prepare-commit-msg`: it runs before the editor opens, so when a commit changes prompt versions its trailers make the message non-empty. Leaving the message blank in the editor therefore no longer aborts that commit: delete the trailer lines too, or exit the editor with an error (for example `:cq` in vim).

**Tests** use real git repositories created in `tmp_path` (`git init`, `git -c user.name=t -c user.email=t@example.invalid commit`). They cover:
- **Format and rendering:**
  - frontmatter parsing, including the failure cases;
  - CRLF and BOM handling;
  - render variable rules;
  - the dirty label.
- **Fingerprints:**
  - fingerprints changing when an include changes;
  - cycle detection.
- **Version recording and git hooks:**
  - planning rules, including a merge with two references;
  - index-versus-working-tree divergence: an unstaged edit does not affect the recorded
    version;
  - a full hook run with `core.hooksPath` pointing at the real `.githooks`;
  - trailers appearing in `git log -1 --format=%B`.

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
| `load_skill_tool.py` | `LOAD_SKILL_TOOL_NAME = "load_skill"`. `class LoadSkillArguments(ToolArguments)`: `skill_name: str`. `class LoadSkillConfiguration(ToolConfiguration)`: `skill_bodies: FrozenMapping[SkillName, str]`. `load_skill_specification: ToolSpecification`, defined with `define_tool`: a pure function that returns `"# Skill: <name>\n\n<body>"`, or raises `ValueError("unknown skill 'x'; available: a, b")`, which the executor turns into self-healing feedback. `build_load_skill_tool(catalogue: SkillCatalogue) -> BoundTool` builds the `BoundTool` directly (not through the registry, so this module defines no `TOOL_SPECIFICATIONS`): the configuration holds the selected skills' bodies, validated with `config.validate_settings`, and the execution policy is `ToolExecutionPolicy()`, which defers to the agent's `ToolExecutionSettings`. |
| `__init__.py` | Re-exports. |

Tests cover:
- the parser's failure cases;
- the catalogue's duplicate, missing and select behaviour;
- deterministic index ordering;
- the `load_skill` tool through the real `ToolExecutor`, once WP5 exists.
