# Contracts: `errors/`, `types/`, `config/` (WP-L1)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

---

## errors/ (layer 0, standard library only)

### Final error set (exactly these 26 classes and codes)

| Module | Class (base) | `error_code` | `recoverable_by_model` |
|---|---|---|---|
| configuration_errors | `ConfigurationError(HarnessError)` | `configuration.invalid` | False |
| prompt_errors | `PromptError(HarnessError)` | `prompt.error` | False |
| prompt_errors | `PromptNotFoundError(PromptError)` | `prompt.not_found` | False |
| prompt_errors | `PromptRenderError(PromptError)` | `prompt.render_failed` | False |
| prompt_errors | `PromptManifestError(PromptError)` | `prompt.manifest_invalid` | False |
| skill_errors | `SkillError(HarnessError)` | `skill.error` | False |
| skill_errors | `SkillNotFoundError(SkillError)` | `skill.not_found` | False |
| skill_errors | `SkillFormatError(SkillError)` | `skill.format_invalid` | False |
| tool_errors | `ToolError(HarnessError)` | `tool.error` | False |
| tool_errors | `ToolNotRegisteredError(ToolError)` | `tool.not_registered` | False |
| tool_errors | `DuplicateToolError(ToolError)` | `tool.duplicate` | False |
| tool_errors | `ToolExecutionError(ToolError)` | `tool.execution_failed` | **True** |
| model_errors | the 12 existing classes | unchanged, in their existing order | unchanged, except `ModelRefusalError` (False) |
| agent_errors | `AgentError(HarnessError)` | `agent.error` | False |
| agent_errors | `AgentIterationLimitError(AgentError)` | `agent.iteration_limit_exceeded` | **True** |

The 12 model classes are: `ModelError`, `ModelAuthenticationError`, `ModelNotFoundError`,
`ModelRequestInvalidError`, `ModelRateLimitError`, `ModelOverloadedError`,
`ModelConnectionError`, `ModelRefusalError`, `ModelOutputTruncatedError` (recoverable),
`ModelContextWindowExceededError`, `ModelBudgetExceededError` and
`ModelResponseInvalidError`. `ModelRefusalError` is no longer recoverable by the model (a
refusal ends the call; there is no refusal fallback, L6): `recoverable_by_model = False`,
`default_hint = "Rephrase the task; the model declined it."`.
`ModelBudgetExceededError.default_hint` is
`"Raise the run budget in the runtime settings, or simplify the task."` (set with WP-L3a).

### Files

| File | Change |
|---|---|
| `base_error.py` | `=` unchanged. |
| `error_codes.py` | `~` `ErrorCode` holds exactly the 26 codes above, in table order. Delete every other member. |
| `error_catalogue.py` | `~` `ERROR_CATALOGUE` maps exactly the 26 codes above, in `ErrorCode` order. `describe_error_catalogue` is unchanged. |
| `configuration_errors.py` | `~` Only `ConfigurationError`. Delete `ConfigurationFileNotFoundError`, `ConfigurationParseError` and `ConfigurationValidationError`. Its default hint: `"Fix the configuration named in the message."` |
| `prompt_errors.py` | `~` Delete `PromptFormatError`. `PromptRenderError` hint: `"Pass every variable the template uses, and keep its includes static."` (no frontmatter). The module docstring drops every frontmatter mention. `PromptManifestError` hint: `"Fix the manifest JSON, or regenerate it with \`base-harness-prompts record\`."` |
| `skill_errors.py` | `~` Delete `DuplicateSkillError`. |
| `tool_errors.py` | `~` Delete `ToolDefinitionError`, `ToolConfigurationError`, `ToolTimeoutError` and `ToolFailureLimitExceededError`. `ToolExecutionError.default_hint` is model-facing, because its text goes to the model: `"Fix the arguments or try another approach, then call the tool again."` (set with WP-N2, which also drops the stale "used internally and in events" wording from the module docstring). |
| `agent_errors.py` | `~` Delete `AgentConfigurationError`, `GateError`, `DelegationError`, `ThreadIdMutationError` and `RunContextError`. |
| `structured_output_errors.py`, `checkpoint_errors.py` | **delete** |
| `__init__.py` | `~` Re-export exactly the 26 classes, `HarnessError`, `ErrorCode`, `ERROR_CATALOGUE`, `ErrorCatalogueEntry` and `describe_error_catalogue`. |

### Tests (`tests/unit/errors/`)
- `test_errors_base_error.py`: 4 tests: `render` and `str`; the default hint; read-only
  copied details; `HarnessError` itself cannot be raised.
- `test_errors_copying_and_pickling.py`: 2 tests: a copy, deep copy and pickle keep the class,
  message, hint and read-only details; notes survive.
- `test_errors_import_order.py`: each low-layer package imports first in a fresh interpreter.
- `test_errors_catalogue.py`: one test that the catalogue is complete (every `ErrorCode`
  maps to one class whose code matches, and every concrete class appears once).
- `test_errors_recoverable.py`: one test pinning the recoverable set to exactly
  `{ToolExecutionError, ModelOutputTruncatedError, AgentIterationLimitError}`.

---

## types/ (layer 0) — unchanged

Every file stays as it is. Only imports of deleted errors change. These are the custom
types the user asked to keep (L8).

Tests (`tests/unit/types/`): one file per module, one test per behaviour its docstring lists.
They never test Python, Pydantic or the standard library, nor the same rule twice.

---

## config/ (layer 1): load and crash (L3)

| File | Final contract |
|---|---|
| `settings_base.py` | `~` `HarnessSettings(BaseModel)` and `HarnessDataModel(BaseModel)`, both `model_config = ConfigDict(strict=True, frozen=True, extra="forbid", hide_input_in_errors=True)`.
The last flag keeps the raw `ValidationError` (with its field path) from printing the
rejected value, which may be a secret pasted into the wrong field. **Delete** the `__pydantic_on_complete__` hook and every default check. A default is written once as `Field(default=..., description=...)`; a mapping default is `Field(default_factory=ImmutableMapping, ...)`. |
| `frozen_mapping.py` | `~` `FrozenMapping[K, V]` is unchanged in behaviour. Delete the docstring paragraphs about default checking and replace them with: "an empty default is `Field(default_factory=ImmutableMapping)`". |
| `settings_loading.py` | `R`. The only module that imports `yaml`. Four functions, each generic over `SettingsT: BaseModel` (PEP 695), listed below. **No** try/except anywhere in this module. |
| `__init__.py` | `~` Re-export `HarnessSettings`, `HarnessDataModel`, `FrozenMapping`, `ImmutableMapping`, `validate_settings`, `validate_yaml_text`, `load_settings` and `load_packaged_settings`. |

The four functions in `settings_loading.py`:

```python
def validate_settings(data: object, settings_type: type[SettingsT]) -> SettingsT:
    return settings_type.model_validate_json(json.dumps(data), strict=True)

def validate_yaml_text(text: str, settings_type: type[SettingsT]) -> SettingsT:
    return validate_settings(yaml.safe_load(text), settings_type)

def load_settings(path: Path, settings_type: type[SettingsT]) -> SettingsT:
    return validate_yaml_text(path.read_text(encoding="utf-8"), settings_type)

def load_packaged_settings(package: str, resource_name: str,
                           settings_type: type[SettingsT]) -> SettingsT:
    text = importlib.resources.files(package).joinpath(resource_name).read_text(encoding="utf-8")
    return validate_yaml_text(text, settings_type)
```

The docstring states:
- that every error propagates raw, for example: read errors (`FileNotFoundError`,
  `PermissionError`, `UnicodeDecodeError`), package import errors (`ModuleNotFoundError`),
  `yaml.YAMLError`, `TypeError` (from `json.dumps`, for example a YAML date) and
  `pydantic.ValidationError`;
- that strict JSON mode accepts a string for an enum or `Path` and an array for a tuple,
  and rejects any other type mismatch;
- that `yaml.safe_load` follows YAML 1.1 and is used as is: `yes`/`on`/`off` load as
  booleans, `010` as octal, `1:30` as sexagesimal, a repeated key keeps its last value,
  and `json.dumps` turns non-string keys into strings. Quote a value to keep it a string.

**Delete:** `yaml_loading.py`, `yaml_scalar_spellings.py`, `json_compatibility.py`,
`default_checks.py`, `validation_paths.py`, `validation_reasons.py`,
`validation_failures.py`, `configuration_files.py` and `settings_updates.py`.

**Importers (WP-L1 runs after L2–L5, which already stopped using the deleted names):**
- Fix any remaining caller of the deleted functions, moving it to the four above.
- Every caller of `updated_settings(model, changes)` uses `model.model_copy(update=changes)`.
  The values always come from already-validated settings.
- Every `Field(default=ImmutableMapping())` becomes `Field(default_factory=ImmutableMapping)`.
- (The architecture test rule that banned `model_copy(update=` was already deleted with WP-L3a, the first user of `model_copy(update=`.)
- `types/`: `InvocationIdentifier`, `new_invocation_identifier` and `validate_agent_name` are
  gone (nothing calls them), and `messages.py` / `tool_calls.py` read plain block dicts only.
- `types/identifiers.py`: the `validate_*` functions raise `ConfigurationError` in place of
  `ConfigurationValidationError`. Its docstring sentence about "the config loaders then
  turn it into a `ConfigurationValidationError`" becomes "the `ValidationError`
  propagates raw (L3)".
- Callers of the old `validate_settings(data, type, source_description=...)` drop
  `source_description`. A test that expected `ConfigurationValidationError` from settings
  validation expects `pydantic.ValidationError` and reads the field from
  `error.errors()[0]["loc"]`: `tests/unit/providers/test_providers_settings.py` and
  `tests/unit/types/test_types_enumerations.py`. A test of a `validate_*` function in
  `tests/unit/types/` expects `ConfigurationError`.
- The root `src/base_harness/__init__.py` docstring:
  - the `config` line reads "``config``: load-and-crash settings loading
    (``load_settings``, ``load_packaged_settings``, ``validate_yaml_text``,
    ``validate_settings``), ``FrozenMapping`` and the settings bases";
  - the `skills, structured_output` line reads "``skills``: Claude-Code-style skills";
  - the `composition` line reads "``composition``: ``open_harness``, the composition root".
- `tests/architecture/test_architecture_imports.py`, the import layer table (blueprint §2):
  - delete the `"structured_output": 4` entry;
  - the `yaml` restriction allows only `src/base_harness/config/settings_loading.py`;
  - the `harness_graphs` rule becomes
    `("base_harness.testing", ("graphs/src/",), ())`: graphs source never imports the
    fake server, though graphs tests may;
  - update the docstring sentences for these three rules. Change nothing else.

### Tests (`tests/unit/config/`)
Delete every file except `test_config_frozen_mapping_fields.py`, which you keep and trim
to the behaviour of `FrozenMapping` as a model field. Write `test_config_settings_loading.py` with exactly these 5
tests:
1. a valid YAML file loads into a frozen model, with an enum from a string and a tuple
   from a list;
2. an unknown key raises `pydantic.ValidationError` (parametrised over `HarnessSettings`
   and `HarnessDataModel` subclasses, which pins both bases' strict, frozen config);
3. `"3"` for an int field raises `pydantic.ValidationError` (strict);
4. a missing file raises `FileNotFoundError`;
5. a packaged resource loads through `load_packaged_settings`.
