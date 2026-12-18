# Contracts: `structured_output/`, `agents/` (WP7, WP8), `composition/` (WP8)

**The user's requirement: agents are building blocks for LangGraph workflows, not only
chatbots.**
- **Every** agent, the supervisor included, ends each run with output validated by a
  Pydantic model named in its config.
- An agent may also declare a Pydantic **input** model.
- Any agent can become a node in a parent workflow (`agents/workflow_node.py`).

LangGraph facts (`.scratch/research/langgraph-semantics.md`, G0 experiments):
- Nodes get `config: RunnableConfig` injected by parameter name.
- With `input_schema=AgentInput`, **input-only keys never reach nodes**: every key a node
  reads must be declared in `AgentState` (hence `AgentState.task_text`).
- A node that raises has all its writes discarded; the checkpoint keeps the state from
  before that node. A turn can therefore end with an unanswered `tool_use` in the stored
  history, which `prepare_turn` closes on the next turn.
- A child graph invoked inside a node with that node's config uses the parent's saver,
  or none. Compiled with `checkpointer=None`, it starts fresh on each **new** call, under
  the namespace `node:<task_id>`; calling the same child twice in one node is safe. On a
  parent **resume**, a child whose run was interrupted resumes its own pending
  checkpoint, and a child that already completed returns its cached final state without
  re-running (R-F19). A child compiled with its own saver behaves the same way.
- State values must be plain JSON data (strict msgpack).
- Set `recursion_limit` explicitly (the default is 10007).
- `GraphRecursionError` is importable from `langgraph.errors`.

---

## `structured_output/` (WP7, layer 4: imports `tools`, `models`, `prompts` and below)

| File | Contract |
|---|---|
| `model_reference.py` | `ModelReference = Annotated[type[BaseModel], ...]`, a field type accepting an import string `"package.module:ClassName"` (resolved with `importlib`) or a class. It checks that the target is a `BaseModel` subclass and that `build_input_schema(model)` succeeds, and otherwise raises **`ValueError`** with a clear message (R-F14: never a `HarnessError` inside a validator; the loaders turn it into `ConfigurationValidationError` with the field path). It serialises back to `"module:qualname"`. Config is trusted code, like tool modules: document this. |
| `output_settings.py` | `class StructuredOutputSettings(HarnessSettings)`: `emit_tool_name: ToolNameField` (**required**: a tool name has no universally correct value; each owning field's default instance names it once, for example `emit_output` on `ReactAgentSettings.structured_output`); `emit_tool_description: str = "Submit your final answer. Call this exactly once, alone, when the task is complete. The arguments must match the schema exactly."`; `max_invalid_attempts: int = 3` (`>= 1`); `max_missing_attempts: int = 2` (`>= 1`); `strict_schema: bool = False`. |
| `emit_tool.py` | `build_emit_tool_definition(output_model, settings) -> ToolParam` uses `tools.tool_schema.build_input_schema` and sets `strict` only when `settings.strict_schema`; strict with problems from `check_strict_compatibility` raises `OutputModelError` listing them. `find_emit_calls(calls: Sequence[ToolCall], settings) -> tuple[ToolCall, ...]`. |
| `output_validation.py` | `@dataclass(frozen=True) class AcceptedOutput{model_instance: BaseModel, json_data: dict[str, object]}` (`model_dump(mode="json")`). `@dataclass(frozen=True) class RejectedOutput{feedback: str}`. `validate_emitted_output(arguments: Mapping, output_model) -> AcceptedOutput \| RejectedOutput` validates with `tools.validate_model_input` (tools.md): **strict JSON mode**, the one rule for every model-facing input, whatever the output model's own config. A JSON array fills a tuple field and a string an enum field; nothing else is converted. Feedback from `format_validation_feedback(subject="<emit tool name> arguments")`. Never raises for model mistakes. |
| `output_messages.py` | Versioned templates: `render_missing_output_reminder(prompt_library, *, emit_tool_name, attempt_number, max_attempts) -> RenderedPrompt` (`structured_output_missing_reminder`) and `render_invalid_output_feedback(prompt_library, *, feedback, attempt_number, max_attempts) -> RenderedPrompt` (`structured_output_invalid_feedback`). Fixed protocol texts: `emit_alone_feedback(emit_tool_name) -> str` = `"<emit> must be called alone, after you have read these tool results."`; `emit_exactly_once_feedback(emit_tool_name) -> str` = `"Call <emit> exactly once."`; `only_emit_available_feedback(emit_tool_name) -> str` = `"Only <emit> is available here."`. |
| `structured_completion.py` | `class StructuredCompletion(model_client: ModelClient, prompt_library: PromptLibrary, events: EventDispatcher)`, a reusable **non-graph** loop for one-shot structured calls (the gate verifier, the eval judges). `async complete(*, scope: EventScope, model_settings: ModelSettings, system_prompt: RenderedPrompt, user_text: str, output_model: type[OutputT], settings: StructuredOutputSettings) -> StructuredCompletionResult[OutputT]`. Behaviour below. |
| `__init__.py` | Re-exports. |

**`StructuredCompletion.complete` behaviour** (R-F06). The conversation starts as
`[user_text_message(user_text)]`. Every request offers **only** the emit tool and carries
`scope`, which must have a run identifier (the model client's ledger applies the run
budget by it; models.md). Rejections emit `StructuredOutputRejected` with
`feedback_preview=events.preview(feedback)`. For each response:
- **Accepted:** exactly one `tool_use`, it is the emit, and validation accepts it. Return
  at once; no final `tool_result` is needed because the conversation is discarded.
- **Invalid:** any other response with `tool_use` blocks. Append the assistant message,
  then **one** user message holding an `is_error` `tool_result` for **every** `tool_use`
  id in it, in order: a single rejected emit gets the rendered invalid-output feedback;
  with several emits each gets `emit_exactly_once_feedback`; any other tool name gets
  `only_emit_available_feedback`. Counts one invalid attempt.
- **Missing:** non-empty content without `tool_use`. Append the assistant message, then
  the rendered missing-output reminder as a plain user message. Counts one missing
  attempt.
- **Empty** (`content == []`): never appended (R-F05). Append the reminder as a user
  message (consecutive user messages are legal). Counts one missing attempt.
- A response with `served_by_fallback` pins the fallback model for the remaining
  attempts, as the model node does: `response.model_identifier` is the neutral fallback
  id (models.md), so `updated_settings` re-validates it on every provider.

Exhausting either limit raises `StructuredOutputAttemptsExhaustedError` with the last
feedback in its details. Model errors propagate unchanged. `StructuredCompletionResult`
is frozen: `output: OutputT`, `usage: TokenUsage` (every call), `model_call_count: int`
and `prompt_version_labels: tuple[str, ...]`.

---

## `agents/` (WP7: settings, state, nodes, ReAct and gated; WP8: supervisor, delegation, factory)

Every `*_preview` field that an agent component emits (`task_preview`,
`feedback_preview`) is made with `events.preview(...)`, which applies the dispatcher's
limit (runtime.md); no agent component has a preview setting of its own.

### Settings (WP7: `agent_settings.py`, `agent_settings_union.py`, `agent_tree.py`)

All are `HarnessSettings` (strict, frozen, `extra="forbid"`). Validators raise
`ValueError`. `kind` is **required** on every variant, including a `ReactAgentSettings`
nested as `agent:` (R-F16). Every default below is that field's one definition, written
as `Field(default=..., description=...)` (core.md); prompt template names, output models,
model ids and tool names are required.

```python
# agent_settings.py
class AgentPromptSettings:
    system_template: PromptName  # required (react_agent_system, supervisor_agent_system, ...)
    task_template: PromptName | None = None  # None: render_task_text's untemplated form (R-F29)
    variables: FrozenMapping[str, str] = ImmutableMapping()  # static extra variables


class ReactAgentSettings:
    kind: Literal["react"]  # required, no default
    name: AgentNameField
    role_description: str  # non-empty; used in prompts and delegation tool text
    output_model: ModelReference  # REQUIRED for every agent
    model: ModelSettings  # required; overrides from target "<name>"
    prompts: AgentPromptSettings  # required (its system_template is required)
    input_model: ModelReference | None = None  # None: the task is plain text
    tools: tuple[ToolBindingSettings, ...] = ()
    tool_execution: ToolExecutionSettings = ToolExecutionSettings()
    structured_output: StructuredOutputSettings = StructuredOutputSettings(
        emit_tool_name="emit_output"
    )
    skills: tuple[SkillName, ...] = ()  # selected from the runtime's SkillCatalogue
    max_model_calls: int = 25  # per turn, >= 1


class GateSettings:
    model: ModelSettings  # required; overrides from target "<agent name>.gate"
    review_criteria: tuple[str, ...]  # required, >= 1 item
    system_template: PromptName  # required (the library ships gate_verifier_system)
    request_template: PromptName  # required (the library ships gate_verifier_request)
    feedback_template: PromptName  # required (the library ships gate_feedback)
    transcript_max_characters: int = 40_000  # >= 1000
    structured_output: StructuredOutputSettings = StructuredOutputSettings(
        emit_tool_name="emit_verdict"
    )


class GatedReactAgentSettings:
    kind: Literal["gated_react"]
    agent: ReactAgentSettings
    gate: GateSettings


# agent_settings_union.py: the mutually recursive models in ONE module, then model_rebuild()
class DelegationSettings:
    subagent: AgentSettings  # recursive union (nested supervisors allowed)
    tool_name: ToolNameField | None = None  # None: f"delegate_to_{subagent name}"
    tool_description: str | None = None  # None: built from subagent.role_description


class SupervisorAgentSettings:
    kind: Literal["supervisor"]
    agent: ReactAgentSettings  # the supervisor's own loop (incl. its output_model)
    delegations: tuple[DelegationSettings, ...]  # >= 1; unique tool names, unique subagent names
    gate: GateSettings | None = None  # None: the supervisor is not gated


AgentSettings = Annotated[
    ReactAgentSettings | GatedReactAgentSettings | SupervisorAgentSettings,
    Field(discriminator="kind"),
]
AgentSettingsDocument = RootModel[AgentSettings]  # the YAML root for load_agent_settings
```

Validators and checks:
- `DelegationSettings`: when `tool_name` is `None`, the derived `delegate_to_<name>` must
  be at most 64 characters; otherwise `ValueError` with a hint to set `tool_name` (R-F26).
- `SupervisorAgentSettings`: at least one delegation; unique delegation tool names and
  subagent names.
- `agent_tree.py`: `agent_name_of(settings: AgentSettings) -> AgentName`;
  `iter_agent_settings(settings) -> Iterator[tuple[tuple[AgentName, ...], AgentSettings]]`
  (depth first, with the agent path); `validate_unique_agent_names(settings_trees: Sequence[AgentSettings]) -> None`
  raises `AgentConfigurationError` listing every duplicate name with its paths (R-F28).
  It is public: the factory checks one tree, and a workflow composition checks all its
  trees together.
- Tool names inside one agent are unique, including the emit tool, `load_skill` and the
  delegation tools (assembly raises `AgentConfigurationError`; `validate_agent_tree`
  checks it eagerly).

### State (`agent_state.py`, `state_reducers.py`)

```python
class AgentState(TypedDict, total=False):  # plain JSON values only
    messages: Annotated[list[ConversationMessage], append_messages]  # append-only, across turns
    task_text: str  # this turn's task (also the AgentInput key)
    turn_start_index: int  # len(messages) before this turn's first message
    model_call_count: int  # per turn
    tool_call_count: int  # per turn (non-emit calls executed)
    invalid_output_count: int  # per turn
    missing_output_count: int  # per turn
    consecutive_tool_failure_count: int  # per turn
    last_response_had_tool_calls: bool  # written by call_model
    last_response_was_empty: bool  # written by call_model; an empty response is never appended
    active_model_identifier: str | None  # per turn; the pinned refusal-fallback model
    candidate_output: dict | None  # accepted emit, awaiting gate or finalize
    candidate_emit_tool_call_identifier: str | None  # its tool_use id, answered by gate or finalize
    gate_run_count: int  # per turn; 0 or 1, never more
    gate_verdict: dict | None  # GateVerdict JSON
    final_output: dict | None
    usage: TokenUsageDict  # per turn, this agent's own loop calls; plain overwrite (no reducer)
    prompt_version_labels: list[
        str
    ]  # per turn: prompts rendered by nodes (reminders, feedback, verifier)


class AgentInput(TypedDict):
    task_text: str
```

`append_messages(existing, new) -> list` returns `existing + new` and never edits existing
items. `usage` has no reducer because `prepare_turn` must reset it; nodes write
`TokenUsage.from_dict(state["usage"]) + response.usage` as a new dict.

### The turn lifecycle (nodes; one file each)

```
START         → prepare_turn → call_model
call_model    → execute_tools  when the response had tool calls
              → remind         otherwise (no tool call, or an empty response)
remind        → call_model
execute_tools → call_model     no candidate output
              → gate           candidate, gate enabled, gate_run_count == 0
              → finalize       candidate otherwise
gate          → finalize       approved
              → call_model     rejected (feedback appended)
finalize      → END
```

| File | Contract |
|---|---|
| `prepare_turn_node.py` | `build_prepare_turn_node(components) -> node`. First it **closes an open tail** (R-F01): when the last stored message is an assistant message with `tool_use` blocks, it appends **one** user message (`user_tool_results_message(blocks, trailing_text=task_text)`) holding an `is_error` `tool_result` for each of those ids, content `"This tool call was abandoned because the previous turn ended early."`, followed by the task text block. Otherwise it appends `user_text_message(task_text)`. It sets `turn_start_index` to the message count before that append, and resets every per-turn field: the counters, both `last_response_*` flags, `active_model_identifier`, `candidate_output`, `candidate_emit_tool_call_identifier`, `gate_*`, `final_output`, `usage` and `prompt_version_labels`. |
| `model_node.py` | `build_model_node(components) -> async node(state, config)` (below). |
| `tool_node.py` | `build_tool_node(components) -> async node(state, config)` (below). |
| `remind_node.py` | Runs when the last response had no tool calls, including an empty response (which was not appended). It increments `missing_output_count` and emits `StructuredOutputMissing`. Past `max_missing_attempts` it raises `StructuredOutputAttemptsExhaustedError`. Otherwise it appends the rendered missing-output reminder as a plain user message and records its version label. |
| `gate_node.py` | `build_gate_node(gate_components) -> async node(state, config)` (below). |
| `finalize_node.py` | Appends exactly one user message with one `tool_result` for `candidate_emit_tool_call_identifier`, content `"Output accepted."`, sets `final_output = candidate_output`, and emits `StructuredOutputAccepted`. The stored history therefore ends validly. |
| `routing.py` | Pure functions over the state, plus the node name constants `prepare_turn`, `call_model`, `execute_tools`, `remind`, `gate`, `finalize`. `route_after_model`: `last_response_had_tool_calls` → `"execute_tools"`, otherwise (including empty responses) `"remind"`. `route_after_tools`: no candidate → `"call_model"`; a candidate with the gate enabled and `gate_run_count == 0` → `"gate"`; otherwise `"finalize"`. `route_after_gate`: `gate_verdict.approved` → `"finalize"`, else `"call_model"`. |
| `transcript_rendering.py` | `render_turn_transcript(messages, *, start_index, max_characters) -> str`: readable `[assistant] text`, `[tool call] name {json}` and `[tool result\|error] ...` lines; thinking omitted; over the limit it keeps head and tail and drops the middle with a marker. Deterministic. |

**`model_node.py`.** The node:
1. Reads the `RunContext` and takes `overrides = run_settings.overrides_for(agent_name)`.
   The effective model settings are `apply_agent_overrides(settings.model, overrides)`,
   then, when `active_model_identifier` is set, `updated_settings(..., {"model_identifier": active_model_identifier})`.
2. Raises `AgentIterationLimitError` when `model_call_count >= effective_max_model_calls(...)`.
3. Builds a `ModelRequest(scope=run_context.event_scope(), ...)` from the frozen system
   blocks, all `messages` and `components.tool_definitions` (built once at assembly),
   and awaits `model_client.complete`.
4. Writes `model_call_count + 1`, the new `usage`, `last_response_had_tool_calls` and
   `last_response_was_empty`. When the response has `served_by_fallback`, it sets
   `active_model_identifier = response.model_identifier` for the rest of the turn
   (R-F22). That value is the neutral id that was requested, never the wire value, so
   step 1 re-validates it with the neutral-id allow-list on every provider. It appends the assistant message verbatim **unless its content is empty**
   (R-F05).

**`tool_node.py`.** The node (R-F03, R-F25):
- Splits the last assistant message's calls into emit calls and other calls, and runs
  the other calls through `ToolExecutor.execute(..., scope=run_context.event_scope(), runnable_config=config)`.
- **One emit, alone** (the sole `tool_use` in the message) is validated:
  - accepted: sets `candidate_output` and `candidate_emit_tool_call_identifier` and
    appends **nothing** (gate or finalize answers it);
  - rejected: appends one user message with an `is_error` `tool_result` carrying the
    rendered invalid-output feedback; `invalid_output_count += 1`.
- **Emits alongside other calls:** the other calls run; each emit gets an `is_error`
  result `emit_alone_feedback(...)`. This is **not** an invalid attempt.
- **Several emits alone:** each gets an `is_error` result `emit_exactly_once_feedback(...)`;
  one invalid attempt.
- Whenever no candidate was accepted, it appends one user message with every result
  block, in call order.
- `consecutive_tool_failure_count`: unchanged when there are no non-emit calls; reset to
  0 when any non-emit call succeeded; `+= 1` when all non-emit calls failed. Past
  `max_consecutive_failures` it raises `ToolFailureLimitExceededError`.
- Past `max_invalid_attempts` it raises `StructuredOutputAttemptsExhaustedError`.

**`gate_node.py`.** The node:
- Raises `GateError("gate already ran this turn")` if `gate_run_count >= 1` (a defensive
  invariant; routing already prevents it).
- Renders the request template with `task_text`, the transcript, the candidate output
  (JSON, sorted keys) and the `review_criteria`. It calls
  `StructuredCompletion.complete(scope=run_context.event_scope(), model_settings=apply_agent_overrides(gate.model, run_settings.overrides_for(gate_override_target(agent_name))), output_model=GateVerdict, ...)`
  (R-F20). Only the `model_identifier` and `effort` overrides reach the verifier: the
  gate has no model-call cap to override (its calls are bounded by its
  `structured_output` attempt limits and the run budget), so `max_model_calls` has no
  owner on a `.gate` target (runtime.md). **The gate runs inside its agent's
  invocation**: its calls use the agent's own scope unchanged (same `agent_path` and
  `invocation_path`, no extra entry), so the agent's invocation usage and per-agent
  metrics include them.
- Sets `gate_run_count = 1` and `gate_verdict`, records the verifier's version labels,
  and emits `GateVerdictIssued` (`feedback_preview=events.preview(verdict.feedback)`).
- **Approved:** appends nothing; routing goes to `finalize`.
- **Rejected:** appends exactly one user message with one `tool_result` for
  `candidate_emit_tool_call_identifier` whose content is the rendered `gate_feedback`
  (not `is_error`), then clears `candidate_output` and the identifier.
- `ModelError` and `StructuredOutputError` from the verifier are wrapped in `GateError`,
  with the cause chained.

`GateVerdict(HarnessDataModel)`: `approved: bool`, `feedback: str` (1–4000 characters)
and `issues: tuple[str, ...] = ()` (empty means no itemised issues). The verifier's
arguments are validated in JSON mode (`structured_output`), so the strict model accepts
a JSON array for `issues`.

### Assembly and the agent classes

| File | Contract |
|---|---|
| `agent_dependencies.py` | `@dataclass(frozen=True, slots=True) class AgentDependencies{model_client: ModelClient, prompt_library: PromptLibrary, tool_registry: ToolRegistry, provided_tool_configurations: ProvidedToolConfigurations, skill_catalogue: SkillCatalogue, events: EventDispatcher, metrics: MetricsRegistry}`, the DI bundle every agent receives. (The run budget ledger lives inside the model client.) |
| `agent_components.py` | `@dataclass(frozen=True) class AgentComponents{agent_name, agent_kind, settings: ReactAgentSettings, system_prompt: RenderedPrompt, system_blocks, toolset: BoundToolset, tool_executor: ToolExecutor, emit_tool_definition: ToolParam, tool_definitions: tuple[ToolParam, ...], output_model, input_model, prompt_library, model_client, events, prompt_version_labels}`. `assemble_agent_components(settings, dependencies, *, agent_kind: str, extra_tools: Sequence[BoundTool] = ()) -> AgentComponents`:<br>1. Binds the YAML tools: `bind_tools(registry, settings.tools, agent_name=settings.name, provided_configurations=dependencies.provided_tool_configurations, additional_tools=...)`.<br>2. Adds `load_skill` when `skills` is non-empty.<br>3. Adds the `extra_tools` (delegations).<br>4. Checks name uniqueness, including the emit tool name.<br>5. Builds the emit definition (`build_emit_tool_definition`) and then **all** definitions once: `tool_definitions = tuple(toolset.definitions(strict=settings.tool_execution.strict_tool_schemas, trailing=[emit_tool_definition]))`. A tool schema that cannot be strict raises `ToolDefinitionError` here (and an emit schema `OutputModelError`), before any model call.<br>6. Renders the system template **once** with `agent_name`, `agent_role`, `emit_tool_name`, `output_model_name`, `skills` (index entries), `tool_names` and `delegate_names`, all as `optional_variables`, merged with `settings.prompts.variables`. |
| `gate_components.py` | `@dataclass(frozen=True) class GateComponents{settings, override_target: str, system_prompt: RenderedPrompt, structured_completion: StructuredCompletion, prompt_library, events}` and `assemble_gate_components(gate_settings, dependencies, *, agent_name) -> GateComponents` (`override_target = gate_override_target(agent_name)`). |
| `react_graph_builder.py` | `build_agent_graph(components, gate: GateComponents \| None) -> StateGraph[AgentState]` with `input_schema=AgentInput`, the only graph builder, wired as in the diagram above; `gate` and its routes exist only when `gate` is given. `compile_agent_graph(graph, *, checkpointer, name) -> CompiledStateGraph`. `recursion_limit_for(max_model_calls) -> int` returns `6 * max_model_calls + 10` (documented derivation). |
| `task_input.py` | `render_task_text(task: str \| BaseModel \| Mapping, *, input_model, task_template, prompt_library) -> tuple[str, tuple[str, ...]]` returns `(text, prompt version labels)`. A `str` is allowed only when `input_model` is `None`. A `Mapping` is validated into `input_model` with `config.validate_settings` (a `ConfigurationValidationError` becomes `AgentConfigurationError` with the field paths). A model instance must be an instance of `input_model`. With `task_template` (R-F29), the variables are the top-level fields of `instance.model_dump(mode="json")`, rendered with `optional_variables` = every field name; the template's declared `inputs` must be a subset of those field names, and a `task_template` requires an `input_model` (both raise `AgentConfigurationError`; `validate_agent_tree` checks them eagerly). Without a template the text is `"Task input:\n```json\n<sorted JSON>\n```"`. |
| `agent_result.py` | `@dataclass(frozen=True) class AgentResult(Generic[OutputT]){agent_name, thread_id, run_identifier, invocation_identifier, output: OutputT, output_json: Mapping[str, object], usage: TokenUsage, own_usage: TokenUsage, model_call_count, tool_call_count, gate_verdict: GateVerdict \| None, prompt_version_labels: tuple[str, ...]}`. `usage` is exact **per invocation**: `MetricsRegistry.usage_for(run_identifier, own invocation_path)`, covering this invocation's loop, gate, structured-output retries, refused and fallback calls, and every subagent invocation beneath it, failed ones included (R-F10). `own_usage` is this turn's loop calls, from the state. Agents return `AgentResult[BaseModel]`; `output_as(model_type: type[T]) -> T` raises `AgentConfigurationError` on a type mismatch. |
| `agent_runner.py` | `class AgentRunner`, the shared run logic; all three classes compose it, none inherits it. `async run(task, *, runnable_config) -> AgentResult[BaseModel]` (below). |
| `react_agent.py` | `class ReactAgent` (**not** generic, R-F15): `__init__(settings: ReactAgentSettings, dependencies: AgentDependencies, *, checkpointer: BaseCheckpointSaver \| None = None)`. Assembles components, builds the graph without a gate, composes an `AgentRunner`. Properties: `name`, `description`, `input_model`, `output_model`, `compiled_graph`. `async run(task, *, runnable_config) -> AgentResult[BaseModel]`. |
| `gated_react_agent.py` | `class GatedReactAgent` (not generic): `__init__(settings: GatedReactAgentSettings, dependencies, *, checkpointer=None)`. The same, plus `assemble_gate_components`. |
| `agent_protocols.py` | `class DelegatableAgent(Protocol)`: `name`, `description`, `input_model: type[BaseModel] \| None`, `output_model: type[BaseModel]`, `async run(task, *, runnable_config) -> AgentResult[BaseModel]`. All three classes satisfy it structurally. |
| `workflow_node.py` | `agent_workflow_node(agent: DelegatableAgent, *, build_task: Callable[[StateT], str \| BaseModel \| Mapping], store_result: Callable[[AgentResult[BaseModel]], Mapping[str, object]]) -> Callable[[StateT, RunnableConfig], Awaitable[dict]]`: an async LangGraph node that builds the task from the workflow state, runs the agent with the node's own `config` (the cascade), and returns `store_result`'s update. Workflow state stays JSON-only, so store `result.output_json`. |
| `__init__.py` | Re-exports the public API. |

**`AgentRunner.run`.** In order:
1. Reads the `RunContext` from `runnable_config`.
2. Mints `new_invocation_identifier()` (every run of an agent gets a fresh one:
   top-level, delegated subagent or workflow node) and derives the child config:
   `derive_child_runnable_config(runnable_config, child_agent_name=name, invocation_identifier=..., recursion_limit=recursion_limit_for(effective max))`.
   Every node reads its scope from that child config, so all calls of this invocation
   carry its `invocation_path`.
3. Renders the task text.
4. Emits `AgentRunStarted` with the child scope, `task_preview=events.preview(task_text)`,
   the prompt version labels (system prompt and task template), and `run_label` and
   `run_tags` copied from `run_context.run_settings` (runtime.md).
5. Awaits `compiled_graph.ainvoke({"task_text": ...}, child_config)`.
6. Maps `GraphRecursionError` to `AgentIterationLimitError`.
7. Validates `final_output` with the output model through `tools.validate_model_input`,
   the same strict JSON rule as `validate_emitted_output`; a `ValidationError` here is a
   bug, so it raises `AgentError`.
8. Builds the `AgentResult` (labels: system prompt, task template and the state's
   per-turn labels, sorted and unique; `usage` from
   `metrics.usage_for(run_identifier, child invocation_path)`) and emits
   `AgentRunFinished`, or emits a failed `AgentRunFinished` and re-raises the
   `HarnessError` unchanged.

### WP8: supervisor, delegation and factory

| File | Contract |
|---|---|
| `delegation_tool.py` | `build_delegation_tool(subagent: DelegatableAgent, settings: DelegationSettings) -> BoundTool` (below). |
| `supervisor_agent.py` | `class SupervisorAgent` (not generic): `__init__(settings: SupervisorAgentSettings, dependencies, *, subagents: Sequence[DelegatableAgent], checkpointer=None)`. The subagents are **injected** and matched to `settings.delegations` by name; a missing or extra subagent raises `AgentConfigurationError`. It builds one delegation tool per subagent, calls `assemble_agent_components(settings.agent, extra_tools=delegation tools)`, assembles the gate when `settings.gate` is set, builds with `build_agent_graph`, and composes an `AgentRunner`. Properties: `subagents`, plus those of the other classes. |
| `agent_factory.py` | `build_agent(settings: AgentSettings, dependencies, *, checkpointer=None) -> ReactAgent \| GatedReactAgent \| SupervisorAgent` calls `validate_unique_agent_names([settings])`, then builds the subagents recursively with `checkpointer=None` (they inherit the parent's saver; resume semantics as in the LangGraph facts above). `load_agent_settings(path: Path) -> AgentSettings` uses `config.load_settings(path, AgentSettingsDocument)` and returns its root. |

**`build_delegation_tool`.**
- The arguments model is `subagent.input_model` when present (the tools contract accepts
  any `BaseModel` and validates it in strict JSON mode, the same rule `render_task_text`
  applies to a mapping). Otherwise it is
  `DelegationArguments(HarnessDataModel){task: str (min 1, described as "complete, self-contained instructions; the subagent cannot see this conversation"), context: str | None = None}`,
  turned into the text `task`, plus `"\n\nContext:\n<context>"` when given.
- The spec has `requires_invocation_context=True`. The `BoundTool` has
  `execution_policy=ToolExecutionPolicy(no_timeout=True, truncate_output=False)`
  (R-F07): the subagent's own caps and the run budget bound it, and its JSON is never
  cut.
- The function emits `SubagentDelegationStarted` (`task_preview=events.preview(task)`)
  and `SubagentDelegationFinished` (scope from `context.scope`), awaits
  `subagent.run(task, runnable_config=context.runnable_config)` (the `AgentRunner`
  derives the child config), and returns `output_json` as sorted JSON.
- Errors (R-F08):
  - A `HarnessError` propagates unchanged to `ToolExecutor`, which turns one with
    `recoverable_by_model` into an error result (the supervisor can retry or re-plan)
    and lets every other one propagate (authentication, budget, configuration), with
    its own code.
  - Any other `Exception` from the subagent run is a bug in our own code that must not
    be shown to the model: the function raises **`DelegationError`** (its explicit
    raiser; not recoverable) naming the subagent and the exception type in `details`,
    with the cause chained, so the failure says which delegation broke.
    `asyncio.CancelledError` and other `BaseException`s propagate untouched.
- The description is
  `settings.tool_description or f"Delegate a task to the {name} subagent: {role}. Returns its validated {output model name} as JSON."`.

---

## `composition/` (WP8, layer 6): the reusable composition root

| File | Contract |
|---|---|
| `runtime_settings.py` | `class HarnessRuntimeSettings(HarnessSettings)`: `retries: RetrySettings = RetrySettings()`, `checkpointer: CheckpointerSettings = CheckpointerSettings()`, `observability: ObservabilitySettings = ObservabilitySettings()`, `logging: LoggingSettings = LoggingSettings()`, `prompt_directories: tuple[Path, ...] = ()` and `skill_directories: tuple[Path, ...] = ()` (empty: no application directories; the library's default prompt directory is always searched last), `tool_modules: tuple[str, ...] = ()`, `include_built_in_tools: bool = True`, `run_budget: RunBudgetSettings = RunBudgetSettings(max_model_calls=200)` (the budget of every run on this runtime; this default caps model calls only, so it needs no prices). Each default is defined only on these fields. It has **no provider field**: the provider is injected into `HarnessRuntime.open`, so the settings validate without one. `resolve_relative_paths(settings, base_directory: Path) -> HarnessRuntimeSettings` resolves relative paths (the directory tuples, `checkpointer.sqlite_path` and `observability.jsonl_event_path`) with `config.updated_settings`, rebuilding the nested `checkpointer` and `observability` models with their own `updated_settings` call and replacing them whole (top-level replacement only). |
| `agent_tree_validation.py` | `validate_agent_tree(settings: AgentSettings, *, registry: ToolRegistry, provided_tool_configurations: ProvidedToolConfigurations, skill_catalogue: SkillCatalogue) -> None` walks the whole tree eagerly, before anything is built (R-F14, R-F23): binds every agent's tools (`bind_tools`, so tool configs are validated with their YAML context and every `configuration: null` binding must find its provided configuration), checks the selected skills exist, checks tool-name uniqueness per agent, builds each agent's tool and emit definitions with its `strict_tool_schemas` and `strict_schema` (so a schema that cannot be strict fails here), checks each `task_template` against its `input_model` (R-F29), and calls `validate_unique_agent_names([settings])`. It raises the first `HarnessError` found. It needs no provider: model settings are provider-neutral and already validated, so a tree valid for one provider is valid for every provider. |
| `harness_runtime.py` | `class HarnessRuntime`, an async context manager. `HarnessRuntime.open(settings, *, provider: ModelProvider, base_directory: Path, provided_tool_configurations: ProvidedToolConfigurations, configure_process_logging: bool = True)`. The `provider` is **required, already opened and owned by the caller**: the runtime never builds, opens or closes it, and keeps no ownership flag. `provided_tool_configurations` is required too (pass `{}` when the composition root provides none). In order:<br>1. Resolves paths.<br>2. Configures logging, when requested.<br>3. Builds the `MetricsRegistry(maximum_tracked_runs=settings.observability.maximum_tracked_runs)` and the event dispatcher (`build_event_dispatcher`; metrics always wired, preview limit from the observability settings).<br>4. Opens the checkpointer.<br>5. Builds the `RunBudgetLedger(provider.price_table, settings.run_budget, run_activity=metrics, maximum_tracked_runs=settings.observability.maximum_tracked_runs)` (one retention limit and one definition of a finished run for both) and the `ClaudeModelClient(provider, settings.retries, events, budget_ledger)`.<br>6. Builds the prompt library (`prompt_directories` + `default_prompt_directory()`).<br>7. Builds the tool registry (built-ins + `tool_modules`).<br>8. Builds the skill catalogue.<br>Exposes `settings`, `dependencies: AgentDependencies` (holding the provided tool configurations), `checkpointer`, `metrics: MetricsRegistry`, `validate_agent_tree(settings)` (the function above with this runtime's registry, provided configurations and catalogue) and `build_agent(settings, *, nested: bool = False)` (validates the tree, then builds; top-level agents get the runtime's checkpointer, `nested=True` agents, such as workflow nodes, get `None` and inherit the workflow's). Callers build their own `RunSettings` (overrides, run label and tags; the run budget is `settings.run_budget`). `__aexit__` closes everything it opened in reverse order, even when a step fails; the provider stays open for its owner. Agents receive the `ModelClient` through `AgentDependencies` and never see the provider. |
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
- `emit_output_rules`: call the emit tool once, alone, after reading every tool result
- `tool_use_rules`: self-healing advice, "read tool errors and fix the arguments"
- `skills_index`: lists the skills and says to call `load_skill` before relying on one

Prompt rules: concise, general rules, not brittle if-else lists; no dates and no ids, so
the prompts stay cache-stable; `prompt_versions.json` is recorded with the versioning CLI.

## Known limits (v1)

- **No automatic context management** (R-F21, deferred). Threads are append-only and
  grow without bound. A thread whose request no longer fits the context window is
  rejected by the API with a 400 and fails with `ModelRequestInvalidError`: the API
  gives no stable signal for this cause, so the error carries the API message and a
  hint that lists an over-long conversation among the causes (models.md). A generation
  that fills the window while the model writes stops with
  `model_context_window_exceeded` and fails with `ModelContextWindowExceededError`.
  Either way the remedy is a new thread or shorter inputs. The agents README documents
  this.
- **Usage after a resume.** Metrics are in-process, and a resume is a new run (new run
  identifier, new invocation ids). After a crash and resume, `AgentResult.usage` covers
  only the calls made since the resume; `own_usage` comes from checkpointed state and is
  unaffected. The run budget likewise starts afresh.

## Tests (WP7/WP8)

**Unit tests:** routing tables; reducers; each node driven directly with a fake
`ModelClient` (the one sanctioned test double, a scripted Protocol implementation, used
**only** in node unit tests); tail closing in `prepare_turn`; the emit-alone, several-emits
and failure-count rules; empty responses; fallback pinning; transcript rendering; task
input (template fields, the subset rule); settings validators (`kind`, prompt template
names and emit tool names required; the derived tool name length);
`validate_unique_agent_names` across trees; `validate_agent_tree` failures (bad tool
config with its YAML context, a `configuration: null` binding without a provided
configuration, missing skill, a tool schema that cannot be strict under
`strict_tool_schemas`); `HarnessRuntimeSettings()` valid with no provider; a strict
output model (tuple and enum fields) accepting JSON emit arguments, and a lax one
rejecting `"3"` for an `int`; a subagent raising a non-`HarnessError` surfacing as
`DelegationError` with the cause chained.

**Integration tests** run the real agents through real graphs against `FakeClaudeServer`
(protocol validation **on**) with the real SDK, on the `anthropic` surface (the layers
above `models` are provider-blind). One `HarnessRuntime` smoke test runs on
`bedrock_mantle` and one on `bedrock_runtime`. They cover:
- **The ReAct loop and output repair:** a happy path with tools; invalid emit, then
  repair; no tool call, then a reminder, then emit; an empty response, then a reminder;
  an emit alongside other tools (the emit gets the "call alone" error, all results land
  in one user message, the next lone emit is accepted); consecutive tool failures
  reaching the limit; max model calls; refusal mapping and fallback pinning for the
  rest of the turn (on a Bedrock surface too, where the wire id differs from the neutral
  id); the run budget stopping a supervisor tree.
- **`StructuredCompletion`:** an invalid emit then a repair, accepted by the validating
  server.
- **Gating:** the gate rejecting, then a revision, then finalize without a second gate
  (the journal shows exactly one verifier request); the gate approving; a `.gate`
  override changing the verifier's effort on the wire.
- **Supervision:** a supervisor with a ReAct subagent and with a gated subagent;
  recoverable delegation failure becoming an error result; a non-recoverable one
  (`ModelAuthenticationError`) propagating at once; nested `thread_id` constancy (the
  run context captured inside a tool); structured input via the delegation schema; a
  supervisor resume after a crash in its second delegation (the first is not re-run).
- **History integrity:** thinking blocks sent back byte-identical; cache markers on every
  request; with an `AsyncSqliteSaver` in `tmp_path`, a second turn on the same thread
  after each raising path (tool failure limit, invalid emit limit, missing emit limit,
  gate error, model error, iteration limit) is accepted by the validating server.
- **Usage:** `AgentResult.usage` of a supervisor equals the sum of every
  `ModelCallCompleted` in its invocation; a subagent delegated to twice in one run
  reports each delegation's usage separately; a subagent invocation that failed with a
  recoverable error still counts in the supervisor's usage; `own_usage` excludes the
  gate and subagents.
- **Workflow integration:** an agent used as a node in a tiny parent workflow, using
  `agent_workflow_node`.
- **Provider ownership:** `HarnessRuntime` leaves the injected provider open on exit.
