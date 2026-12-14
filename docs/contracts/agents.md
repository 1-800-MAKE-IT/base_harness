# Contracts: `structured_output/`, `agents/` (WP7, WP8), `composition/` (WP8)

**The user's requirement: agents are building blocks for LangGraph workflows, not only
chatbots.**
- **Every** agent, the supervisor included, ends each run with output validated by a
  Pydantic model named in its config.
- An agent may also declare a Pydantic **input** model.
- Any agent can become a node in a parent workflow (`agents/workflow_node.py`).

LangGraph facts (`.scratch/research/langgraph-semantics.md`):
- Nodes get `config: RunnableConfig` injected by parameter name.
- A child graph invoked inside a node with that node's config uses the parent's saver,
  or none. With `compile(checkpointer=None)` it starts fresh on every call, under the
  namespace `node:<task_id>`. Calling the same child twice in one node is safe.
- State values must be plain JSON data (strict msgpack).
- Set `recursion_limit` explicitly (the default is 10007).
- `GraphRecursionError` is importable from `langgraph.errors`.

---

## `structured_output/` (WP7, layer 4: imports `tools`, `models`, `prompts` and below)

| File | Contract |
|---|---|
| `model_reference.py` | `ModelReference = Annotated[type[BaseModel], ...]`, a Pydantic field type that accepts either an import string `"package.module:ClassName"` (resolved with `importlib`) or a class object. It validates that the target is a `BaseModel` subclass and that `build_input_schema(model)` succeeds, otherwise raising `OutputModelError` (as a Pydantic error inside settings validation). It serialises back to `"module:qualname"`. Config is trusted code, like tool modules: document this. |
| `output_settings.py` | `class StructuredOutputSettings(HarnessSettings)` with fields: `emit_tool_name: ToolNameField = "emit_output"`; `emit_tool_description: str = "Submit your final answer. Call this exactly once, alone, when the task is complete. The arguments must match the schema exactly."`; `max_invalid_attempts: int = 3` (`>= 1`), invalid emits per turn before failing; `max_missing_attempts: int = 2` (`>= 1`), the turns that end without any tool call before failing; `strict_schema: bool = False`. |
| `emit_tool.py` | `build_emit_tool_definition(output_model, settings) -> ToolParam` uses the output model's JSON schema (`tools.tool_schema.build_input_schema`) and sets `strict` only when `settings.strict_schema`. When strict is set and `check_strict_compatibility` returns problems, it raises `OutputModelError` listing them. `find_emit_calls(calls: Sequence[ToolCall], settings) -> tuple[ToolCall, ...]`. |
| `output_validation.py` | `@dataclass(frozen=True) class AcceptedOutput{model_instance: BaseModel, json_data: dict[str, object]}` (`model_dump(mode="json")`). `@dataclass(frozen=True) class RejectedOutput{feedback: str}`. `validate_emitted_output(arguments: Mapping, output_model) -> AcceptedOutput \| RejectedOutput`. Feedback comes from `tools.validation_feedback.format_validation_feedback(subject="emit_output arguments")`. It never raises for model mistakes. |
| `output_messages.py` | `render_missing_output_reminder(prompt_library, *, emit_tool_name, attempt_number, max_attempts) -> RenderedPrompt` renders `structured_output_missing_reminder`. `render_invalid_output_feedback(prompt_library, *, feedback, attempt_number, max_attempts) -> RenderedPrompt` renders `structured_output_invalid_feedback`. Both templates ship in `prompt_templates/`, so these texts are versioned prompts. |
| `structured_completion.py` | `class StructuredCompletion`, a reusable **non-graph** loop for one-shot structured calls (the gate verifier, the eval judges). Constructor: `(model_client: ModelClient, prompt_library: PromptLibrary, events: EventDispatcher)`. `async complete(*, agent_path, model_settings, system_prompt: RenderedPrompt, user_text: str, output_model: type[OutputT], settings: StructuredOutputSettings) -> StructuredCompletionResult[OutputT]`. Details below the table. |
| `__init__.py` | Re-exports. |

**`StructuredCompletion.complete` behaviour.**
- It sends one request offering **only** the emit tool. An invalid or missing emit
  appends the assistant message plus the feedback or reminder (append-only) and retries.
  A valid emit returns immediately; no final `tool_result` is needed because the
  conversation is discarded.
- Exhausting either limit raises `StructuredOutputAttemptsExhaustedError`, with the last
  feedback in its details.
- `StructuredCompletionResult` is frozen: `output: OutputT`, `usage: TokenUsage`,
  `model_call_count: int` and `prompt_version_labels: tuple[str, ...]`.

---

## `agents/` (WP7: state, nodes, ReAct and gated; WP8: supervisor, delegation, factory)

### Settings (`agent_settings.py`, `gate_settings.py`, `supervisor_settings.py`)

These are the settings models. Every one is a `HarnessSettings` (frozen,
`extra="forbid"`).

```python
class AgentPromptSettings:
    system_template: PromptName = "react_agent_system"
    task_template: PromptName | None = None        # renders structured input into the task message
    variables: Mapping[str, str] = {}              # static extra template variables (frozen prompt)

class ReactAgentSettings:
    kind: Literal["react"] = "react"
    name: AgentNameField
    role_description: str                           # non-empty; used in prompts and delegation tool text
    output_model: ModelReference                    # REQUIRED for every agent
    input_model: ModelReference | None = None
    model: ModelSettings
    prompts: AgentPromptSettings = AgentPromptSettings()
    tools: tuple[ToolBindingSettings, ...] = ()
    tool_execution: ToolExecutionSettings = ToolExecutionSettings()
    structured_output: StructuredOutputSettings = StructuredOutputSettings()
    skills: tuple[SkillName, ...] = ()              # selected from the runtime's SkillCatalogue
    max_model_calls: int = 25                       # per turn, >= 1

class GateSettings:
    model: ModelSettings
    review_criteria: tuple[str, ...]                # >= 1 item; rendered into the verifier prompt
    system_template: PromptName = "gate_verifier_system"
    request_template: PromptName = "gate_verifier_request"
    feedback_template: PromptName = "gate_feedback"
    transcript_max_characters: int = 40_000         # >= 1000
    structured_output: StructuredOutputSettings = StructuredOutputSettings(emit_tool_name="emit_verdict")

class GatedReactAgentSettings:
    kind: Literal["gated_react"]
    agent: ReactAgentSettings
    gate: GateSettings

class DelegationSettings:
    subagent: AgentSettings                         # recursive discriminated union (nested supervisors allowed)
    tool_name: ToolNameField | None = None          # default: f"delegate_to_{subagent name}"
    tool_description: str | None = None             # default: built from subagent.role_description

class SupervisorAgentSettings:
    kind: Literal["supervisor"]
    agent: ReactAgentSettings                       # the supervisor's own loop (incl. its output_model)
    delegations: tuple[DelegationSettings, ...]     # >= 1; unique tool names, unique subagent names
    gate: GateSettings | None = None                # a supervisor may itself be gated (composition)

AgentSettings = Annotated[ReactAgentSettings | GatedReactAgentSettings | SupervisorAgentSettings,
                          Field(discriminator="kind")]
```

Validators:
- agent names are unique across a whole settings tree (checked in the factory);
- tool names inside one agent are unique, including `emit_output`, `load_skill` and the
  delegation tools (checked in assembly with `AgentConfigurationError`).

### State (`agent_state.py`, `state_reducers.py`)

```python
class AgentState(TypedDict, total=False):        # plain JSON values only
    messages: Annotated[list[ConversationMessage], append_messages]   # append-only, across turns
    turn_task_text: str
    turn_start_index: int                         # len(messages) before this turn's task message
    model_call_count: int                         # per turn
    tool_call_count: int                          # per turn
    invalid_output_count: int                     # per turn
    missing_output_count: int                     # per turn
    consecutive_tool_failure_count: int           # per turn
    pending_tool_result_blocks: list[dict]        # ALL result blocks of the emitting message, in call order,
                                                  # held back while a candidate awaits gate/finalize; the emit
                                                  # block's content is a placeholder that gate/finalize replace
                                                  # by building a NEW list (never mutating)
    pending_emit_tool_call_identifier: str | None # tool_use id of the accepted emit call
    candidate_output: dict | None
    gate_run_count: int                           # per turn; 0 or 1, never more
    gate_verdict: dict | None                     # GateVerdict JSON
    final_output: dict | None
    usage: TokenUsageDict                         # per turn; written by one node per superstep
    prompt_version_labels: list[str]

class AgentInput(TypedDict):
    task_text: str
```

`append_messages(existing, new) -> list` returns `existing + new` and never edits
existing items.

### The turn lifecycle (nodes; one file each)

| File | Contract |
|---|---|
| `prepare_turn_node.py` | `build_prepare_turn_node(components) -> node`. It appends `user_text_message(task_text)`, sets `turn_start_index`, and resets every per-turn counter, `candidate_output`, `pending_tool_result_blocks`, `gate_*`, `final_output` and `usage`. |
| `model_node.py` | `build_model_node(components) -> async node(state, config)` (details below the table). |
| `tool_node.py` | `build_tool_node(components) -> async node(state, config)` (details below the table). |
| `remind_node.py` | Runs when the last assistant message has no `tool_use`. It increments `missing_output_count` and emits `StructuredOutputMissing`. Past `max_missing_attempts` it raises `StructuredOutputAttemptsExhaustedError`. Otherwise it appends the rendered missing-output reminder as a user message. |
| `gate_node.py` | `build_gate_node(gate_components) -> async node` (details below the table). |
| `finalize_node.py` | Appends one user message holding the `pending_tool_result_blocks`, with the emit block's content set to `"Output accepted."`, sets `final_output = candidate_output`, and emits `StructuredOutputAccepted`. The stored history therefore always ends validly, ready for another turn. |
| `routing.py` | Pure functions over the state. `route_after_model`: tool calls go to `"execute_tools"`, otherwise `"remind"`. `route_after_tools`: no candidate goes to `"call_model"`; a candidate with the gate enabled and `gate_run_count == 0` goes to `"gate"`; otherwise `"finalize"`. `route_after_gate`: `gate_verdict.approved` goes to `"finalize"`, else `"call_model"`. Node name constants live here. |
| `transcript_rendering.py` | `render_turn_transcript(messages, *, start_index, max_characters) -> str` produces readable `[assistant] text`, `[tool call] name {json}` and `[tool result|error] ...` lines. Thinking is omitted. When over the limit, it keeps the head and tail and drops the middle with a marker. It is deterministic. |

**`model_node.py`.** The node:
1. Reads the `RunContext` and applies the run overrides (model, effort, max calls) with
   `runtime.apply_agent_overrides`.
2. Raises `AgentIterationLimitError` when `model_call_count >= effective max`.
3. Builds a `ModelRequest` from the frozen system blocks, all `messages` and
   `toolset.definitions(trailing=[emit definition])`, and awaits `model_client.complete`.
4. Appends the assistant message verbatim and updates the counts and usage.

**`tool_node.py`.** The node:
- Splits the last assistant message's calls into emit and other calls, and runs the
  other calls through `ToolExecutor`.
- **More than one emit call** makes every emit call an error result ("call emit_output
  exactly once") and counts one invalid attempt.
- **One emit call** is validated.
  - Rejected: an error `tool_result` with the rendered feedback, and
    `invalid_output_count += 1`.
  - Accepted: `candidate_output` is set, and **every** result block of this message
    (other tools plus emit) is stored in `pending_tool_result_blocks`, not appended.
    This keeps all `tool_result`s of one assistant message in one user message: gate or
    finalize appends them.
- **Without an accepted candidate**, it appends one user message with all the result
  blocks.
- It updates `consecutive_tool_failure_count`: it resets on any successful
  non-emit call, and increments when all non-emit calls failed. Past the limit it raises
  `ToolFailureLimitExceededError`.
- Past the invalid limit it raises `StructuredOutputAttemptsExhaustedError`.

**`gate_node.py`.** The node:
- Raises `GateError("gate already ran this turn")` if `gate_run_count >= 1`. This is a
  defensive invariant: routing already prevents it.
- Renders the request template with `task_text`, the transcript, the candidate output
  (JSON, sorted keys) and the `review_criteria`. It calls
  `StructuredCompletion.complete(output_model=GateVerdict, system_prompt=<rendered verifier system>)`.
- Sets `gate_run_count = 1`, sets `gate_verdict`, and emits `GateVerdictIssued`.
- **Approved:** it hands `pending_tool_result_blocks` to finalize unchanged.
- **Rejected:** it appends one user message with the pending blocks. Its emit block's
  content is the rendered `gate_feedback` (not `is_error`). It then clears the candidate
  and the pending blocks.
- `ModelError` and `StructuredOutputError` from the verifier are wrapped in `GateError`,
  with the cause chained.

`GateVerdict(HarnessDataModel)`: `approved: bool`, `feedback: str` (1–4000 characters)
and `issues: tuple[str, ...] = ()`.

### Assembly and the agent classes

| File | Contract |
|---|---|
| `agent_dependencies.py` | `@dataclass(frozen=True, slots=True) class AgentDependencies{model_client: ModelClient, prompt_library: PromptLibrary, tool_registry: ToolRegistry, skill_catalogue: SkillCatalogue, events: EventDispatcher}`. This is the DI bundle that every agent receives. |
| `agent_components.py` | `@dataclass(frozen=True) class AgentComponents`. Fields: `agent_name`, `agent_kind`, `settings: ReactAgentSettings`, `system_prompt: RenderedPrompt`, `system_blocks`, `toolset: BoundToolset`, `tool_executor: ToolExecutor`, `emit_tool_definition: ToolParam`, `output_model`, `input_model`, `prompt_library`, `model_client`, `events` and `prompt_version_labels`. `assemble_agent_components(settings, dependencies, *, agent_kind: str, extra_tools: Sequence[BoundTool] = ()) -> AgentComponents` does the following:<br>1. Binds the YAML tools from the registry.<br>2. Adds `load_skill` when `skills` is non-empty.<br>3. Adds the `extra_tools` (delegations).<br>4. Checks name uniqueness, including against the emit tool name.<br>5. Renders the system template **once** with the standard variables `agent_name`, `agent_role`, `emit_tool_name`, `output_model_name`, `skills` (index entries), `tool_names` and `delegate_names`, all passed as `optional_variables`, merged with `settings.prompts.variables`. |
| `gate_components.py` | `@dataclass(frozen=True) class GateComponents{settings, system_prompt: RenderedPrompt, structured_completion: StructuredCompletion, prompt_library, events}` and `assemble_gate_components(gate_settings, dependencies, *, agent_name) -> GateComponents`. |
| `react_graph_builder.py` | `build_agent_graph(components, gate: GateComponents \| None) -> StateGraph[AgentState]`. It is the only graph builder: `START → prepare_turn → call_model`, with conditional edges as in `docs/architecture.md` §3. The `gate` node and its routes exist only when `gate` is given. `compile_agent_graph(graph, *, checkpointer, name) -> CompiledStateGraph`. `recursion_limit_for(max_model_calls) -> int` returns `6 * max_model_calls + 10` (documented derivation). |
| `task_input.py` | `render_task_text(task: str \| BaseModel \| Mapping, *, input_model, task_template, prompt_library) -> tuple[str, tuple[str, ...]]`. Returns `(text, prompt version labels)`. A `str` is allowed only when `input_model` is `None`. A `Mapping` is validated into `input_model` (`ConfigurationValidationError` becomes `AgentConfigurationError`, with the field paths). A model instance must be an instance of `input_model`. Structured input is rendered with `task_template` when set, otherwise as `"Task input:\n```json\n<sorted JSON>\n```"`. |
| `agent_result.py` | `@dataclass(frozen=True) class AgentResult(Generic[OutputT])`. Fields: `agent_name`, `thread_id`, `output: OutputT`, `output_json: Mapping[str, object]`, `usage: TokenUsage`, `model_call_count`, `tool_call_count`, `gate_verdict: GateVerdict \| None` and `prompt_version_labels: tuple[str, ...]`. `output_as(model_type: type[T]) -> T` raises `AgentConfigurationError` on a type mismatch. |
| `agent_runner.py` | `class AgentRunner`, the shared run logic. All three classes compose it; none inherits it. `async run(task, *, runnable_config) -> AgentResult` (details below the table). |
| `react_agent.py` | `class ReactAgent(Generic[OutputT])`: `__init__(settings: ReactAgentSettings, dependencies: AgentDependencies, *, checkpointer: BaseCheckpointSaver \| None = None)`. It assembles components, builds the graph without a gate, and composes an `AgentRunner`. Properties: `name`, `description`, `input_model`, `output_model` and `compiled_graph`. `async run(task, *, runnable_config) -> AgentResult[OutputT]`. |
| `gated_react_agent.py` | `class GatedReactAgent(Generic[OutputT])`: `__init__(settings: GatedReactAgentSettings, dependencies, *, checkpointer=None)`. The same, plus `assemble_gate_components`. |
| `agent_protocols.py` | `class DelegatableAgent(Protocol)`: `name`, `description`, `input_model`, `output_model`, and `async run(task, *, runnable_config) -> AgentResult[Any]`. All three classes satisfy it structurally. |
| `workflow_node.py` | `agent_workflow_node(agent: DelegatableAgent, *, build_task: Callable[[StateT], str \| BaseModel \| Mapping], store_result: Callable[[AgentResult[Any]], Mapping[str, object]]) -> Callable[[StateT, RunnableConfig], Awaitable[dict]]`. It returns an async LangGraph node that builds the task from the workflow state, runs the agent with the node's own `config` (the cascade), and returns the update `store_result` produces. Workflow state must stay JSON-only, so store `result.output_json`. |
| `__init__.py` | Re-exports the public API. |

**`AgentRunner.run`.** In order:
1. Reads the `RunContext` from `runnable_config`.
2. Derives the child config: `derive_child_runnable_config(runnable_config, child_agent_name=name, recursion_limit=recursion_limit_for(effective max))`.
3. Renders the task text.
4. Emits `AgentRunStarted`.
5. Awaits `compiled_graph.ainvoke({"task_text": ...}, child_config)`.
6. Maps `GraphRecursionError` to `AgentIterationLimitError`.
7. Validates `final_output` with the output model. A `ValidationError` here is a bug, so
   it raises `AgentError`.
8. Builds the `AgentResult` and emits `AgentRunFinished`, or emits a failure and
   re-raises the `HarnessError` unchanged.

### WP8: supervisor, delegation and factory

| File | Contract |
|---|---|
| `delegation_tool.py` | `build_delegation_tool(subagent: DelegatableAgent, settings: DelegationSettings) -> BoundTool` (details below the table). |
| `supervisor_agent.py` | `class SupervisorAgent(Generic[OutputT])`: `__init__(settings: SupervisorAgentSettings, dependencies, *, subagents: Sequence[DelegatableAgent], checkpointer=None)`. The subagents are **injected** and matched to `settings.delegations` by name; a missing or extra subagent raises `AgentConfigurationError`. It builds one delegation tool per subagent, calls `assemble_agent_components(settings.agent, extra_tools=delegation tools)`, assembles the gate when `settings.gate` is set, builds with `build_agent_graph`, and composes an `AgentRunner`. Properties: `subagents`, plus those of the other classes. |
| `agent_factory.py` | `build_agent(settings: AgentSettings, dependencies, *, checkpointer=None) -> ReactAgent \| GatedReactAgent \| SupervisorAgent`. It recursively builds the subagents with `checkpointer=None`, so they inherit the parent's saver and get fresh state on every delegation. It checks that agent names are unique across the tree. `load_agent_settings(path, *, overrides=None) -> AgentSettings` uses `config.load_settings` with a `RootModel` wrapper over the discriminated union. |

**`build_delegation_tool`.**
- The arguments model is `subagent.input_model` when present. Otherwise it is
  `DelegationArguments(ToolArguments){task: str (min 1, described as "complete, self-contained instructions; the subagent cannot see this conversation"), context: str | None}`.
- The spec has `requires_invocation_context=True`.
- The function:
  - derives nothing itself: `AgentRunner` derives the child config from
    `context.runnable_config`;
  - emits `SubagentDelegationStarted` and `SubagentDelegationFinished`;
  - returns `output_json` as sorted JSON.
- A `HarnessError` from the subagent becomes a `ValueError`, so the executor returns an
  error result and the supervisor can retry or re-plan. The exceptions are errors with
  `configuration.*` or `agent.configuration` codes, which propagate.
- The delegation tool's description is
  `settings.tool_description or f"Delegate a task to the {name} subagent: {role}. Returns its validated {output model name} as JSON."`.

---

## `composition/` (WP8, layer 6): the reusable composition root

| File | Contract |
|---|---|
| `runtime_settings.py` | `class HarnessRuntimeSettings(HarnessSettings)`: `connection: BedrockConnectionSettings = BedrockConnectionSettings()`, `checkpointer: CheckpointerSettings = CheckpointerSettings()`, `observability: ObservabilitySettings = ObservabilitySettings()`, `logging: LoggingSettings = LoggingSettings()`, `prompt_directories: tuple[Path, ...] = ()`, `skill_directories: tuple[Path, ...] = ()`, `tool_modules: tuple[str, ...] = ()` and `include_built_in_tools: bool = True`. `resolve_relative_paths(settings, base_directory: Path) -> HarnessRuntimeSettings` returns a new object in which relative paths, including `sqlite_path` and `jsonl_event_path`, are resolved against `base_directory`. |
| `harness_runtime.py` | `class HarnessRuntime`, an async context manager. `HarnessRuntime.open(settings, *, base_directory: Path, configure_process_logging: bool = True)` does the following, in order:<br>1. Resolves paths.<br>2. Configures logging, when requested.<br>3. Builds the `MetricsRegistry` and the event dispatcher.<br>4. Opens the checkpointer.<br>5. Opens the model client pool.<br>6. Builds the prompt library (`prompt_directories` + `default_prompt_directory()`).<br>7. Builds the tool registry (built-ins + `tool_modules`).<br>8. Builds the skill catalogue.<br>Exposes: `dependencies: AgentDependencies`, `checkpointer`, `metrics: MetricsRegistry` and `build_agent(settings) -> agent` (passes the checkpointer for top-level agents). `__aexit__` closes everything in reverse order, even when a step fails. |
| `__init__.py` | Re-exports. |

## Prompt templates shipped in `src/base_harness/prompt_templates/` (WP7)

The root templates are:
- `react_agent_system`
- `supervisor_agent_system`, which adds delegation guidance: delegate self-contained
  tasks, never assume subagents see the conversation, and integrate the results
- `gate_verifier_system`, which contains the marker `GATE-VERIFIER` so the fake server
  can route it
- `gate_verifier_request`
- `gate_feedback`
- `structured_output_missing_reminder`
- `structured_output_invalid_feedback`

The fragments are in `fragments/`:
- `emit_output_rules`
- `tool_use_rules`: self-healing advice, "read tool errors and fix the arguments"
- `skills_index`: lists the skills and says to call `load_skill` before relying on one

Prompt rules:
- Concise, general rules, not brittle if-else lists.
- No dates and no ids, so the prompts stay cache-stable.
- `prompt_versions.json` is recorded with the versioning CLI.

## Tests (WP7/WP8)

**Unit tests:**
- routing tables;
- reducers;
- each node, driven directly with a fake `ModelClient`. This is the one sanctioned test
  double, a scripted Protocol implementation, used **only** in node unit tests;
- transcript rendering;
- task input;
- settings validators;
- the factory's uniqueness checks.

**Integration tests** run the real agents through real graphs against `FakeBedrockServer`
with the real SDK. They cover:
- **The ReAct loop and output repair:**
  - a happy path with tools;
  - invalid emit, then repair;
  - no tool call, then a reminder, then emit;
  - an emit alongside other tools in one message, checking that all results land in one
    message in the journal;
  - consecutive tool failures reaching the limit;
  - max model calls;
  - refusal mapping.
- **Gating:**
  - the gate rejecting, then a revision, then finalize without a second gate (the journal
    shows exactly one verifier request);
  - the gate approving.
- **Supervision:**
  - a supervisor with a ReAct subagent and with a gated subagent;
  - delegation failure recovery;
  - nested `thread_id` constancy, by checking the run context captured inside a tool;
  - structured input via the delegation schema.
- **History integrity:**
  - thinking blocks sent back byte-identical;
  - cache markers on every request;
  - a second turn on the same thread with an `AsyncSqliteSaver` in `tmp_path`, with the
    history valid on the wire.
- **Workflow integration:** an agent used as a node in a tiny parent workflow, using
  `agent_workflow_node`.
