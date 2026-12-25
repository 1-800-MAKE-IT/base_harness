# Contracts: `runtime/`, `checkpointing/` (WP-L3)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else. Both packages are
layer 2: they import `errors`, `types`, `config`, `pydantic`, `langchain_core`, `langgraph` and the
standard library only. They never import `observability` or `providers`.

---

## runtime/

### `run_settings.py` (~, target 95 lines)
```python
class AgentRuntimeOverrides(HarnessSettings):
    model_identifier: ModelIdentifierField | None = Field(default=None, description="None: the agent's configured model.")
    effort: EffortLevel | None = Field(default=None, description="None: the agent's configured effort.")
    max_model_calls: int | None = Field(default=None, ge=1, description="None: the agent's configured cap.")

class RunSettings(HarnessSettings):
    agent_overrides: FrozenMapping[AgentNameField, AgentRuntimeOverrides] = Field(default_factory=ImmutableMapping, description="Per-agent overrides, by agent name.")
    default_overrides: AgentRuntimeOverrides = Field(default_factory=AgentRuntimeOverrides, description="Applied to every agent before its own entry.")
    run_label: str | None = Field(default=None, description="None: the run is unlabelled.")
    tags: tuple[str, ...] = Field(default=(), description="Free-form run tags, shown on the root agent's trace line.")

    def overrides_for(self, agent_name: AgentName) -> AgentRuntimeOverrides:
        # default_overrides, then each non-None field of agent_overrides[agent_name] wins
        # (model_copy(update={field: value for non-None fields})). A name without an entry
        # gets default_overrides unchanged.
```
Delete `OverrideTargetField`, `gate_override_target` and the `.gate` target syntax. The
gate's single verifier call uses its own `GateSettings.model` and takes no run overrides
(agents.md).

### `run_budget_settings.py` (~, docstring only)
`RunBudgetSettings{max_model_calls, max_input_tokens, max_output_tokens,
max_estimated_cost}`, each `| None` (None means no cap). The fields are unchanged; the
docstring names the new owners (`RuntimeSettings.run_budget`, `runtime.RunBudgetLedger`).

### `run_budget_ledger.py` (+, target 110 lines)
```python
class RunBudgetLedger:
    def __init__(self, settings: RunBudgetSettings) -> None
    def reserve_model_call(self, *, is_priced: bool) -> None
    def record_usage(self, usage: TokenUsage, estimated_cost: float | None) -> None
    @property
    def model_call_count(self) -> int
    @property
    def usage(self) -> TokenUsage
    @property
    def estimated_cost(self) -> float
```
- `reserve_model_call` first checks the price, so no unpriced call is ever paid for.
  When `is_priced` is false and `max_estimated_cost` is set, it raises
  `ConfigurationError("No price for this model, so the cost cap cannot be enforced.", hint="Add the model's price to the provider settings.")`.
- It then raises `ModelBudgetExceededError` when any cap is **already
  reached**. The checks are, in this order:
  1. `model_call_count >= max_model_calls`;
  2. total input tokens `>= max_input_tokens`;
  3. `usage.output_tokens >= max_output_tokens`;
  4. `estimated_cost >= max_estimated_cost`.
  Total input tokens are `input_tokens + cache_creation_five_minutes_input_tokens +
  cache_creation_one_hour_input_tokens + cache_read_input_tokens`.
  - The error's message is `f"The run budget cap {cap_name} ({limit}) is reached."`,
    its details are `{"cap": <field name>, "limit": <limit>}`, and its hint is the
    class default (core.md): `"Raise the run budget in the runtime settings, or simplify the task."`.
  - Otherwise it increments the call count.
- `record_usage` adds the usage, and the cost when it is not `None`. It raises nothing.
- No lock: one ledger lives in one event loop, and nothing awaits between a check and
  its update. The docstring says so.

### `run_context.py` (R, target 70 lines)
```python
RUN_CONTEXT_KEY: Final = "base_harness_run_context"

@dataclass(frozen=True, slots=True)
class RunContext:
    thread_id: ThreadId
    run_identifier: RunIdentifier
    agent_path: tuple[AgentName, ...]
    run_settings: RunSettings
    budget: RunBudgetLedger

def read_run_context(config: RunnableConfig) -> RunContext
```
`read_run_context` reads `config["configurable"][RUN_CONTEXT_KEY]`.
- If it is missing or not a `RunContext`, it raises `ConfigurationError("This
  RunnableConfig carries no base_harness run context.", hint="Build the config with
  build_root_runnable_config and pass it down unchanged.")`.
- If `config["configurable"]["thread_id"] != context.thread_id`, it raises
  `ConfigurationError("thread_id was changed below the root config.", hint="Never change
  thread_id; derive child configs with child_runnable_config.")`.

### `runnable_config.py` (R, target 75 lines)
```python
def build_root_runnable_config(*, thread_id: ThreadId, run_settings: RunSettings,
                               budget_settings: RunBudgetSettings, recursion_limit: int) -> RunnableConfig
def child_runnable_config(config: RunnableConfig, *, agent_name: AgentName,
                          recursion_limit: int) -> RunnableConfig
```
- `build_root_runnable_config` returns this dict, with a new `RunIdentifier` and a new
  `RunBudgetLedger(budget_settings)` in the context:
  ```python
  {"configurable": {"thread_id": thread_id,
                    RUN_CONTEXT_KEY: RunContext(thread_id, new_run_identifier(), (), run_settings, ledger)},
   "recursion_limit": recursion_limit}
  ```
- `child_runnable_config` returns
  `patch_config(config, configurable={RUN_CONTEXT_KEY: replace(context, agent_path=context.agent_path + (agent_name,))}, recursion_limit=recursion_limit)`,
  where `context = read_run_context(config)`. `patch_config` (langchain_core) returns a
  new dict and never mutates its input. `thread_id` is never touched.

### `__init__.py` (~)
Re-export exactly: `AgentRuntimeOverrides`, `RunSettings`, `RunBudgetSettings`,
`RunBudgetLedger`, `RUN_CONTEXT_KEY`, `RunContext`, `read_run_context`,
`build_root_runnable_config` and `child_runnable_config`.

**Delete:** `runnable_config_builder.py`, `runnable_config_keys.py` and `settings_cascade.py`.

### Tests (`tests/unit/runtime/`; delete every other file there)
- `test_runtime_run_settings.py` has 2 tests:
  - an agent entry wins field by field over the defaults;
  - an unknown name gets the defaults.
- `test_runtime_run_budget_ledger.py` has 3 tests:
  1. each cap raises when reached (parametrised over the 4 caps);
  2. usage and cost accumulate;
  3. an unpriced call under a cost cap is refused at the reservation.
- `test_runtime_runnable_config.py` has 4 tests:
  1. the root config holds `thread_id` and a fresh context;
  2. a child extends the agent path, keeps the same thread and the same ledger object,
     and leaves its input unchanged;
  3. a missing context raises;
  4. a changed `thread_id` raises.
- `test_runtime_langgraph_cascade.py` keeps its single test, rewritten to the new API:
  a real two-level LangGraph graph whose inner node sees the same `thread_id` and the
  extended agent path.

---

## checkpointing/

### `checkpointer_settings.py` (~, target 60 lines)
```python
class CheckpointerKind(StrEnum):
    NONE = "none"
    MEMORY = "memory"
    SQLITE = "sqlite"

class CheckpointerSettings(HarnessSettings):
    kind: CheckpointerKind = Field(description="Which LangGraph saver to open.")  # required
    sqlite_path: Path | None = Field(default=None, description="Required when kind is sqlite; None otherwise.")
```
A `model_validator(mode="after")` raises `ValueError` when `kind is SQLITE` and
`sqlite_path is None`, or when another kind has a path.

### `checkpointer_factory.py` (~, target 50 lines)
```python
@asynccontextmanager
async def open_checkpointer(settings: CheckpointerSettings) -> AsyncIterator[BaseCheckpointSaver[str] | None]:
    # NONE -> yield None; MEMORY -> yield InMemorySaver();
    # SQLITE -> async with AsyncSqliteSaver.from_conn_string(str(settings.sqlite_path)) as saver: yield saver
```
No write probe and no error wrapping: a bad path raises the library's own exception.

### `__init__.py` (~)
Re-export `CheckpointerKind`, `CheckpointerSettings` and `open_checkpointer`.

**Delete:** `checkpoint_inspection.py`.

### Tests
- `tests/unit/checkpointing/test_checkpointing_settings.py` has 2 tests:
  - sqlite without a path raises;
  - memory with a path raises.
- Delete `test_checkpointing_factory.py`.
- `tests/integration/checkpointing/test_checkpointing_sqlite_persistence.py` keeps 1
  test: a tiny graph persists to SQLite and `graph.aget_state(config)` reads the values
  back after reopening.
