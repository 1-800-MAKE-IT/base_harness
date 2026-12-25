# Contracts: `errors/`, `types/`, `config/`

---

## errors/ (layer 0, standard library only)

### The 26 classes and codes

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
| model_errors | `ModelError(HarnessError)` and its 11 subclasses, listed below | `model.*` | only `ModelOutputTruncatedError` is **True** |
| agent_errors | `AgentError(HarnessError)` | `agent.error` | False |
| agent_errors | `AgentIterationLimitError(AgentError)` | `agent.iteration_limit_exceeded` | **True** |

The model classes are `ModelError`, `ModelAuthenticationError`, `ModelNotFoundError`,
`ModelRequestInvalidError`, `ModelRateLimitError`, `ModelOverloadedError`,
`ModelConnectionError`, `ModelRefusalError`, `ModelOutputTruncatedError`,
`ModelContextWindowExceededError`, `ModelBudgetExceededError` and `ModelResponseInvalidError`.
`model_errors.py` says when each is raised.

The code strings are public identifiers in logs, events and metrics: changing one breaks its
readers.

### Files
- `base_error.py`: `HarnessError(message, *, hint=None, details=None)`. `hint` falls back to the
  class's `default_hint`; `details` is a copy. `str(error)` is `[<code>] <message>`, and
  `render()` is the terminal form with the hint and the details. A class without an `error_code`
  cannot be instantiated. A member package subclasses it with its own code enum.
- `error_codes.py`: `ErrorCode`, the 26 codes in table order.
- `error_catalogue.py`: `ERROR_CATALOGUE`, a read-only map from every code to its class.
- One module per area, as in the table. A subclass sets only `error_code`, `default_hint` and
  `recoverable_by_model`.

**Recoverable errors.** When `recoverable_by_model` is True, the message and hint become an error
tool result, so the hint speaks to the model first: what to do differently in the next call. Every
other error propagates and ends the run.

LangGraph's recursion limit is only a backstop above `max_model_calls`; its own exception is not
translated.

### Tests (`tests/unit/errors/`)
- `test_errors_base_error.py`: `str` and `render`; the default hint; copied details;
  `HarnessError` itself cannot be raised.
- `test_errors_catalogue.py`: every code maps to one class and every class appears; the code
  strings are pinned.
- `test_errors_recoverable.py`: the recoverable set is pinned.
- `test_errors_import_order.py`: each low-layer package imports first in a fresh interpreter.

---

## types/ (layer 0)

| Module | Holds |
|---|---|
| `enumerations.py` | `EffortLevel`, `TraceVerbosity` |
| `identifiers.py` | the name and identifier types, their Pydantic fields and `validate_*` functions (`ConfigurationError`) |
| `immutable_mapping.py` | `ImmutableMapping`, the read-only mapping behind `FrozenMapping` |
| `messages.py` | the conversation message and content block types, and their readers |
| `tool_calls.py` | `ToolCall` and `tool_calls_in_message` |
| `usage.py` | `TokenUsage` and its dict form |

Each module's docstring is its exact contract.

Tests (`tests/unit/types/`): one file per module, one test per behaviour its docstring lists.
They never test Python, Pydantic or the standard library, nor the same rule twice.

---

## config/ (layer 1): load and crash

- `settings_base.py`: `HarnessSettings` and `HarnessDataModel`, both strict, frozen,
  `extra="forbid"` and `hide_input_in_errors=True`. The last flag keeps a `ValidationError` from
  printing the rejected value, which may be a secret pasted into the wrong field. A default is
  written once, as `Field(default=..., description=...)`; a mapping default is
  `Field(default_factory=ImmutableMapping, ...)`.
- `frozen_mapping.py`: `FrozenMapping[K, V]`, the type of every mapping field. It accepts a `dict`
  or an `ImmutableMapping`, stores an `ImmutableMapping`, and dumps a plain dict.
- `settings_loading.py`: the only module that imports `yaml`, with four functions and no
  try/except:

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

A YAML error quotes the offending line, so a YAML file never holds a secret.

The package re-exports `HarnessSettings`, `HarnessDataModel`, `FrozenMapping`, `ImmutableMapping`,
`validate_settings`, `validate_yaml_text`, `load_settings` and `load_packaged_settings`.

### Tests (`tests/unit/config/`)
- `test_config_settings_loading.py`: a valid file (UTF-8, an enum, a tuple) loads; both bases are
  strict, frozen, closed and never print the rejected value; a wrong value in a file raises the raw
  `ValidationError`; a missing file raises `FileNotFoundError`; a packaged resource loads.
- `test_config_frozen_mapping_fields.py`: `FrozenMapping` as a model field: what it accepts, what
  it stores, how it dumps, and its JSON schema.
