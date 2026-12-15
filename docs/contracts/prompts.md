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
| `prompt_metadata.py` | `class PromptMetadata(HarnessSettings)`: `name: PromptName` (`^[a-z][a-z0-9_]{0,63}$`), `description: str` (non-empty) and `inputs: tuple[str, ...] = ()`. Inputs must be unique identifiers and may not use names Jinja binds itself (`self`, `loop`, `super`, `caller`, `varargs`, `kwargs`, `true`, `false`, `none`, `range`, `namespace`). Validators raise `ValueError` (never a `HarnessError`); `split_frontmatter` turns the resulting `ConfigurationError` into `PromptFormatError`. |
| `template_text.py` | `normalise_template_bytes(raw: bytes, *, source_description: str) -> str` decodes UTF-8 (a decode error becomes `PromptFormatError`), drops a BOM and normalises CRLF and CR to LF. `split_frontmatter(text, *, source_description) -> tuple[PromptMetadata \| None, str]`: frontmatter is a leading `---\n...\n---\n` block, parsed with `config.parse_yaml_mapping` and validated as `PromptMetadata` with `config.validate_settings`. An unterminated block raises `PromptFormatError`. A `ConfigurationError` from the frontmatter is re-raised as `PromptFormatError`, with the cause chained. |
| `template_loader.py` | `class FrontmatterStrippingLoader(jinja2.BaseLoader)`: `__init__(search_directories: Sequence[Path])`. `get_source` resolves the name with `jinja2.loaders.split_template_path` (no path escape), picks the first matching directory, normalises the text, strips the frontmatter, and returns an `uptodate` callable based on mtime. Subclassing Jinja's `BaseLoader` is the one sanctioned third-party inheritance. |
| `rendered_prompt.py` | `@dataclass(frozen=True, slots=True) class RenderedPrompt`: `name: PromptName`, `text: str`, `version: int \| None`, `fingerprint: str`, `is_dirty: bool` and `version_label: str` (`"name@v3#abcdef123456"`, plus `+dirty` when the fingerprint differs from the manifest, or `"name@unversioned#..."` when it is absent from the manifest). |
| `fingerprinting.py` | `compute_fingerprint(root_template_name: str, read_source: Callable[[str], str \| None]) -> str` returns the sha256 hex over the normalised source of the root plus every template it includes, transitively (`jinja2.Environment().parse` + `jinja2.meta.find_referenced_templates`). Inputs are ordered deterministically and framed as `name\0source\0`. A missing include raises `PromptNotFoundError`, and a cycle raises `PromptFormatError("include cycle: a -> b -> a")`. `read_source` abstracts the working tree versus the git index. |
| `version_manifest.py` | `class PromptVersionEntry(HarnessDataModel)`: `version: int` (`>= 1`) and `fingerprint: str` (64 hex characters). `class PromptVersionManifest(HarnessDataModel)`: `prompts: FrozenMapping[PromptName, PromptVersionEntry] = ImmutableMapping()`. `MANIFEST_FILE_NAME = "prompt_versions.json"`. `read_manifest(path) -> PromptVersionManifest` returns an empty manifest when the file is absent, and raises `PromptManifestError` when the JSON or schema is invalid. `parse_manifest_text(text, *, source_description)`. `serialise_manifest(manifest) -> str` writes sorted keys, a 2-space indent and a trailing newline (canonical). |
| `version_planning.py` | `plan_manifest(fingerprints: Mapping[PromptName, str], references: Sequence[PromptVersionManifest]) -> ManifestPlan`. `ManifestPlan` is frozen: `manifest` and `changes: tuple[PromptVersionChange, ...]`, where `PromptVersionChange{name, previous_version \| None, new_version, fingerprint}`. Rules:<br>1. If the fingerprint equals the one in **every** reference that has the name (at least one), keep that version.<br>2. Otherwise use `max(version across references) + 1`.<br>3. A name absent from every reference starts at 1.<br>4. Names not in `fingerprints` are dropped.<br>It is pure and deterministic. |
| `root_prompts.py` | `list_root_prompt_names(list_files: Iterable[str]) -> tuple[PromptName, ...]` treats files `*.md.j2` directly in the prompts dir (not in subfolders) as root prompts. `read_root_prompt_metadata(name, read_source) -> PromptMetadata` enforces that frontmatter exists and that `name` equals the stem, otherwise raising `PromptFormatError`. |
| `prompt_library.py` | `class PromptLibrary`: `__init__(search_directories: Sequence[Path])`. The first directory wins, so applications put their own directory before `default_prompt_directory()`. It builds a Jinja `Environment(loader=FrontmatterStrippingLoader, undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True, trim_blocks=True, lstrip_blocks=True)` and lazily loads each directory's manifest. Methods: `metadata(name) -> PromptMetadata` (raises `PromptNotFoundError`, listing the available names); `list_prompts() -> tuple[PromptMetadata, ...]`; `render(name, variables: Mapping[str, object], *, optional_variables: AbstractSet[str] = frozenset()) -> RenderedPrompt`. `render` raises `PromptRenderError` when a declared input is missing, or when a supplied variable is neither declared nor in `optional_variables`. Jinja errors become `PromptRenderError`. It computes the fingerprint from the directory the root template came from, and attaches the version from that directory's manifest. `default_prompt_directory() -> Path` returns `base_harness/prompt_templates` via `importlib.resources.files`, so it works from wheels. |
| `git_repository.py` | A thin typed wrapper over the `git` CLI (`subprocess.run`, list arguments, no shell, `check=False`, decoded as UTF-8). `find_repository_root(start: Path) -> Path`. `list_index_paths(root) -> tuple[str, ...]` (`git ls-files -z`). `read_index_file(root, path) -> bytes` (`git show :<path>`). `read_revision_file(root, revision, path) -> bytes \| None` (`None` when the revision or path does not exist). `stage_paths(root, paths)` (`git add -- <paths>`). Every failure raises `PromptManifestError`, with the git stderr in the details. It inherits `GIT_INDEX_FILE` from the environment. |
| `versioning_operations.py` | `discover_prompt_directories(paths: Iterable[str]) -> tuple[str, ...]`: directories that directly contain at least one `*.md.j2` and are named `prompts` or `prompt_templates`. `record_working_tree(prompts_dir: Path) -> ManifestPlan` writes the manifest from working-tree files. `check_working_tree(prompts_dir) -> tuple[PromptName, ...]` lists stale names. `record_index(root: Path) -> tuple[ManifestPlan, ...]` plans every discovered prompts directory from **index** content, using the references `HEAD:<manifest>` and the staged manifest. It writes nothing if any directory fails, then writes the canonical manifests and stages them. `commit_message_trailers(root) -> tuple[str, ...]` compares each staged manifest with `HEAD` and returns `Prompt-Version: <dir>/<name> v<N> (<fingerprint[:12]>)` for each new or bumped entry, sorted. |
| `versioning_cli.py` | `main(argv: Sequence[str] \| None = None) -> int` (argparse, no click), installed as the console script `base-harness-prompts`. Commands:<br>- `record <prompts_dir>...` (working tree)<br>- `check <prompts_dir>...` (exit 1 when stale, listing the names)<br>- `pre-commit` (`record_index`)<br>- `prepare-commit-msg <message_file> [source] [sha]` (appends the trailers idempotently, after a blank line, skipping trailers already present; does nothing for `merge`, and when there are no changes)<br>Errors print `HarnessError.render()` to stderr and exit 2. |
| `__init__.py` | Re-exports. |

Also create, at the repo root:
- `.githooks/pre-commit`: `#!/bin/sh`, then `exec uv run --no-sync base-harness-prompts pre-commit`.
- `.githooks/prepare-commit-msg`: `exec uv run --no-sync base-harness-prompts prepare-commit-msg "$@"`.
- `.gitattributes` entries forcing `eol=lf` for `.githooks/*` and `*.j2`.

The orchestrator enables the hooks with `git config core.hooksPath .githooks`.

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
