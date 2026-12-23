# Contracts: `agents/` (WP-N4) and `composition/` (WP-N5)

Read `docs/blueprint.md` §1 first. Implement exactly this. Nothing else.

**The brief's four agents, with one engine:**

| Brief | Built as |
|---|---|
| ReAct with structured output | `ReactAgent` |
| Gated ReAct | `GatedReactAgent`: the same loop plus one gate node. The verifier is **one single model call** with structured output (L10). |
| Supervisor with a ReAct subagent | `SupervisorAgent(subagents=[a ReactAgent])` |
| Supervisor with a gated subagent | `SupervisorAgent(subagents=[a GatedReactAgent])` |

All three classes wrap one `AgentLoop` (composition, not inheritance). A subagent is a
separate compiled graph with its own `AgentState` (L4). Every agent ends with output
validated by its Pydantic `output_model`, which is injected in code (L9).

`agents/` is layer 5. It imports every lower package and `langgraph`.

Conventions for every module below:
- every event's `occurred_at` is `time.time()`; durations use `time.perf_counter()`;
- `context` is `read_run_context(config)`, and every event's scope is `scope_of(context)`;
- previews go through `parts.dependencies.events.preview(...)`;
- the calls of a message are `tool_calls_in_message(message)`.

Types edit in this WP (`~`): `types/messages.user_tool_results_message` loses its unused
`trailing_text` parameter (nothing in the design passes it). Update
`tests/unit/types/test_types_messages.py` to match: delete the trailing-text test and the
parametrisation of the empty-results test.

---

## The loop

```
START → call_model → execute_tools ─┬─ output set ────────→ END
              ↑                     ├─ candidate set ─────→ gate ─┬─ approved → END
              └─────────────────────┴─ otherwise ─────────────────┴─ rejected → call_model
```

### `agent_state.py` (+, target 50 lines)
```python
class AgentState(TypedDict):          # plain JSON values only
    messages: Annotated[list[ConversationMessage], operator.add]   # append-only
    model_call_count: int
    usage: TokenUsageDict             # this invocation's own model calls
    candidate_output: dict[str, object] | None   # accepted emit awaiting the gate
    gate_has_run: bool
    output: dict[str, object] | None  # the final validated output (JSON)

def initial_agent_state(task: str) -> AgentState
    # messages=[user_text_message(task)], model_call_count=0, usage=TokenUsage().to_dict(),
    # candidate_output=None, gate_has_run=False, output=None
```

### `agent_settings.py` (+, target 70 lines)
```python
class AgentSettings(HarnessSettings):
    name: AgentNameField = Field(description="Unique agent name; also the RunSettings override key.")
    description: str = Field(min_length=1, description="What the agent does; used in its prompt and in delegation tool text.")
    model: ModelSettings = Field(description="The agent's model settings.")
    system_prompt: PromptName = Field(description="Template name of the system prompt.")
    prompt_variables: FrozenMapping[str, str] = Field(default_factory=ImmutableMapping, description="Extra static template variables.")
    tools: tuple[ToolBindingSettings, ...] = Field(default=(), description="Registered tools bound to this agent.")
    skills: tuple[SkillName, ...] = Field(default=(), description="Skills selected from the skills directory.")
    max_model_calls: int = Field(default=20, ge=1, description="Model calls per invocation; bounds self-healing too.")

class GateSettings(HarnessSettings):
    model: ModelSettings = Field(description="The model settings of the single verifier call.")
    system_prompt: PromptName = Field(description="Template of the verifier's system prompt.")
    review_prompt: PromptName = Field(description="Template of the verifier's one user message.")
    transcript_max_characters: int = Field(default=40000, ge=1000, description="Transcript length shown to the verifier.")
```

### `agent_result.py` (+, target 40 lines)
`@dataclass(frozen=True, slots=True) class AgentResult[OutputT: BaseModel]`, with fields:
- `agent_name: AgentName`;
- `output: OutputT`;
- `output_json: dict[str, object]`;
- `usage: TokenUsage` (own calls only; per-run totals are in `MetricsRegistry`);
- `model_call_count: int`;
- `prompt_version_labels: tuple[str, ...]` (the system prompt's, then the gate's);
- `git_commit: str | None`.

### `agent_protocol.py` (+, target 30 lines)
```python
class Agent(Protocol):
    @property
    def name(self) -> AgentName: ...
    @property
    def description(self) -> str: ...
    async def run(self, task: str, config: RunnableConfig) -> AgentResult[Any]: ...
```

### `agent_dependencies.py` (+, target 40 lines)
`@dataclass(frozen=True, slots=True) class AgentDependencies`, with fields:
- `model_client: ClaudeModelClient`;
- `prompts: PromptLibrary`;
- `tool_registry: ToolRegistry`;
- `provided_tool_configurations: Mapping[ToolName, BaseModel]`;
- `skills: Mapping[SkillName, Skill]`;
- `events: EventDispatcher`;
- `git_commit: str | None` (the application's commit).

### `emit_output.py` (+, target 40 lines)
- `EMIT_OUTPUT_TOOL_NAME: Final = ToolName("emit_output")`.
- `emit_output_tool_parameter(output_model) -> ToolParam` is `tool_parameter_for(EMIT_OUTPUT_TOOL_NAME, EMIT_OUTPUT_DESCRIPTION, output_model)`.
- `EMIT_OUTPUT_DESCRIPTION = "Submit your final answer. Call this alone, exactly once, when the task is complete. The arguments must match the schema exactly."`.

### `gate.py` (+, target 40 lines)
- `class GateVerdict(HarnessDataModel)`, with fields:
  - `approved: bool = Field(description="True only if the output fully completes the task.")`;
  - `feedback: str = Field(description="Concrete fixes when not approved; may be empty when approved.")`.
- `@dataclass(frozen=True, slots=True) class Gate{settings: GateSettings, system_prompt: RenderedPrompt}`.
  - `GatedReactAgent` builds it.
  - `system_prompt` is rendered once, with the reviewed agent's `agent_name` and
    `description`.

### `transcript.py` (+, target 70 lines)
`render_transcript(messages: Sequence[ConversationMessage], *, max_characters: int) -> str`
writes one line per block, joined with `"\n"`:
- a message whose content is a string gives one `USER: <text>` or `ASSISTANT: <text>` line;
- a `text` block gives `USER: <text>` or `ASSISTANT: <text>`, by the message's role;
- a `tool_use` block gives `TOOL CALL <name> <json.dumps(input, sort_keys=True)>`;
- a `tool_result` block gives `TOOL RESULT: <content>`, or `TOOL RESULT (error): <content>`
  when `is_error` is true (the library's tool results always hold string content);
- `thinking` and `redacted_thinking` blocks are skipped. When the result is longer than `max_characters`, it keeps
the **last** `max_characters` characters, prefixed with
`"[earlier transcript truncated]\n"`.

### `loop_parts.py` (+, target 40 lines)
`@dataclass(frozen=True, slots=True) class LoopParts` holds what the nodes need:
- `settings: AgentSettings`;
- `output_model: type[BaseModel]`;
- `system_prompt: RenderedPrompt`;
- `tools: Mapping[ToolName, AgentTool]`;
- `tool_parameters: tuple[ToolParam, ...]`;
- `gate: Gate | None`;
- `dependencies: AgentDependencies`.

Plus two helpers:
- `scope_of(context: RunContext) -> EventScope` returns
  `EventScope(context.thread_id, context.run_identifier, context.agent_path)`;
- `effective_max_model_calls(settings: AgentSettings, context: RunContext) -> int` returns
  the run's `max_model_calls` override for this agent if it is not `None`, otherwise
  `settings.max_model_calls`. It is the only place that decides the call cap.

Every node builder returns `Callable[..., Awaitable[dict[str, object]]]`: LangGraph's
`add_node` protocols name their parameters, so mypy rejects a positional `Callable`.

### `model_node.py` (+, target 80 lines)
`build_model_node(parts) -> async node(state: AgentState, config: RunnableConfig) -> dict`
does these steps in order:
1. `context = read_run_context(config)` and
   `overrides = context.run_settings.overrides_for(parts.settings.name)`.
2. `max_calls = effective_max_model_calls(parts.settings, context)`. If `state["model_call_count"] >= max_calls`, raise
   `AgentIterationLimitError(f"{name} reached its cap of {max_calls} model calls.", hint="Raise max_model_calls, or simplify the task.")`.
3. `model_settings = parts.settings.model.model_copy(update=<model_identifier and effort from overrides, each only if not None>)`.
4. `response = await parts.dependencies.model_client.call(ModelRequest(scope_of(context), model_settings, parts.system_prompt.text, tuple(state["messages"]), parts.tool_parameters, context.budget))`.
5. Return `{"model_call_count": +1, "usage": (TokenUsage.from_dict(state["usage"]) + response.usage).to_dict()}`.
   Add `"messages": [response.message]` **only if** its content is not empty: an empty
   assistant message is never appended.

### `tools_node.py` (+, target 120 lines)
Fixed texts:
- `REMINDER_TEXT = "You have not called emit_output. Call emit_output alone with your final answer."`;
- `EMIT_ALONE_TEXT = "emit_output must be called alone, after you have read the other tool results."`;
- `ACCEPTED_TEXT = "Output accepted."`.

`build_tools_node(parts) -> async node(state, config) -> dict` decides on the last
message:
1. The last message is not an assistant message (the empty response was not appended),
   or it has no tool calls: return `{"messages": [user_text_message(REMINDER_TEXT)]}`.
2. `emit_output` appears together with other calls, or more than once:
   - run the other calls with `execute_tool_calls`;
   - answer each emit call with `tool_result_block(id, EMIT_ALONE_TEXT, is_error=True)`;
   - return one user message holding all the results, in the original call order.
3. Exactly one `emit_output`, alone: `validate_tool_arguments(arguments, parts.output_model)`.
   - Invalid (feedback string): emit `StructuredOutputRejected(feedback_preview=preview(feedback))`,
     and return one user message with `tool_result_block(id, feedback, is_error=True)`.
   - Valid: `output_json = model.model_dump(mode="json", by_alias=True, round_trip=True)`, the
     form the same model accepts back (aliases kept, computed fields left out), and emit
     `StructuredOutputAccepted(output_model_name=parts.output_model.__name__)`. Then:
     - if `parts.gate` is set and `not state["gate_has_run"]`, return
       `{"candidate_output": output_json}`;
     - otherwise return
       `{"messages": [user_tool_results_message([tool_result_block(id, ACCEPTED_TEXT, is_error=False)])], "output": output_json}`.
4. Otherwise: `blocks = await execute_tool_calls(calls, parts.tools, config=config, events=..., scope=scope_of(context))`,
   and return `{"messages": [user_tool_results_message(blocks)]}`.

### `gate_node.py` (+, target 80 lines)
`build_gate_node(parts) -> async node(state, config) -> dict` does these steps in order:
1. `emit_call` is the single `emit_output` call of the last message; `task` is
   `text_of_message(state["messages"][0])`.
2. `review = prompts.render(gate.settings.review_prompt, {"task": task, "transcript": render_transcript(state["messages"], max_characters=gate.settings.transcript_max_characters), "candidate_output_json": json.dumps(state["candidate_output"], indent=2, sort_keys=True)})`.
3. **One single model call**, with no tools and no loop:
   ```python
   ModelRequest(scope_of(context), gate.settings.model, gate.system_prompt.text,
                (user_text_message(review.text),), (), context.budget,
                output_schema=GateVerdict.model_json_schema())
   ```
   sent with `model_client.call`. Run overrides do not apply to the gate.
4. `verdict = GateVerdict.model_validate_json(text_of_message(response.message), strict=True)`.
   A `ValidationError` raises `ModelResponseInvalidError("The gate verdict did not match its schema.")`
   from it. This should not happen: structured outputs constrain the reply to the
   schema.
5. Emit `GateVerdictIssued(approved=verdict.approved, feedback_preview=preview(verdict.feedback))`.
6. The update always includes:
   - `"usage": (TokenUsage.from_dict(state["usage"]) + response.usage).to_dict()`;
   - `"candidate_output": None`;
   - `"gate_has_run": True`.
   The gate call does not count towards `max_model_calls`.
7. `result_text` is `ACCEPTED_TEXT` if approved (and the update adds
   `"output": state["candidate_output"]`); if rejected it is
   `f"A reviewer rejected this output. Feedback: {verdict.feedback}\nRevise your work and call emit_output again."`.
8. In both cases the update adds
   `"messages": [user_tool_results_message([tool_result_block(emit_call.tool_call_identifier, result_text, is_error=not verdict.approved)])]`.

### `graph_builder.py` (+, target 70 lines)
- Node names: `CALL_MODEL = "call_model"`, `EXECUTE_TOOLS = "execute_tools"`,
  `GATE = "gate"`.
- `route_after_tools(state) -> str`: `END` if `output` is not None; `GATE` if
  `candidate_output` is not None; otherwise `CALL_MODEL`.
- `route_after_gate(state) -> str`: `END` if `output` is not None, otherwise
  `CALL_MODEL`.
- `build_agent_graph(parts) -> CompiledStateGraph`: `StateGraph(AgentState)`, with the
  edges in the diagram. The gate node and its route exist only when `parts.gate` is set.
  It compiles with `checkpointer=None` (a nested agent uses the parent's saver) and
  `name=parts.settings.name`.
- `recursion_limit_for(max_model_calls: int) -> int` returns `3 * max_model_calls + 5`.
  This is a backstop only: the call cap raises first.

### `agent_loop.py` (+, target 150 lines)
```python
class AgentLoop[OutputT: BaseModel]:
    def __init__(self, *, settings: AgentSettings, agent_kind: Literal["react", "gated_react", "supervisor"],
                 output_model: type[OutputT], dependencies: AgentDependencies,
                 extra_tools: Sequence[AgentTool] = (), gate: Gate | None = None) -> None
    async def run(self, task: str, config: RunnableConfig) -> AgentResult[OutputT]
```
The constructor builds everything once:
1. `bind_tools(settings.tools, registry, provided_configurations=...)`.
2. The selected skills come from `dependencies.skills`, in `settings.skills` order. An
   unknown name raises
   `SkillNotFoundError(f"Agent {settings.name} selects the unknown skill '{name}'.", details={"available_skills": ", ".join(sorted(dependencies.skills))})`.
   If any are selected, add `LoadSkillTool(skills)`.
3. Add `extra_tools`. A repeated name raises
   `DuplicateToolError(f"Agent {settings.name} has two tools named '{name}'.")`; a tool
   named `emit_output` raises
   `DuplicateToolError(f"The tool name '{EMIT_OUTPUT_TOOL_NAME}' is reserved for the output.")`.
4. `tool_parameters` is the tools' parameters sorted by name, then
   `emit_output_tool_parameter(output_model)` last.
5. `system_prompt = prompts.render(settings.system_prompt, {**settings.prompt_variables, "agent_name": settings.name, "description": settings.description, "skills_index": skills_index_text(skills)})`.
6. `self._graph = build_agent_graph(LoopParts(...))`.

`run` does these steps in order:
1. `max_calls = effective_max_model_calls(settings, read_run_context(config))`.
2. `child = child_runnable_config(config, agent_name=settings.name, recursion_limit=recursion_limit_for(max_calls))`,
   then `scope = scope_of(read_run_context(child))`.
3. It emits `AgentRunStarted`, with:
   - `agent_kind`;
   - `task_preview=events.preview(task)`;
   - `prompt_version_labels`: the system prompt's label, then for a gated agent the gate's
     `system_prompt.version_label` and `prompts.version_label(gate.settings.review_prompt)`;
   - `git_commit=dependencies.git_commit`;
   - `run_label=context.run_settings.run_label` and `run_tags=context.run_settings.tags`.
4. `final` starts as `initial_agent_state(task)` and becomes each state of
   `self._graph.astream(final, child, stream_mode="values")` in turn, then
   `output = output_model.model_validate_json(json.dumps(final["output"]), strict=True)`, in
   one `try`. Any exception, a cancellation included, is re-raised unchanged.
5. A `finally` emits the one `AgentRunFinished`: `outcome`, `final`'s call count and usage,
   the duration from just before the stream, and `error_code`: `None` on success,
   `str(error.error_code)` for a `HarnessError`, otherwise `type(error).__name__`. The call
   that ended a failed run, even a billed one such as a refusal, is not in `final`: its own
   model-call event has its usage.
6. It returns `AgentResult(name, output, final["output"], TokenUsage.from_dict(final["usage"]), final["model_call_count"], <the labels of step 3>, dependencies.git_commit)`.

### The three agent classes (+, each target 50 lines)
Each has `name`, `description` and `run`, and delegates to its `AgentLoop`.
- `react_agent.py`: `ReactAgent[OutputT](settings: AgentSettings, *, output_model, dependencies)`.
- `gated_react_agent.py`: `GatedReactAgent[OutputT](settings, gate_settings: GateSettings, *, output_model, dependencies)`.
  It builds
  `Gate(gate_settings, prompts.render(gate_settings.system_prompt, {"agent_name": settings.name, "description": settings.description}))`
  and passes it to the loop.
- `supervisor_agent.py`: `SupervisorAgent[OutputT](settings, *, subagents: Sequence[Agent], output_model, dependencies)`.
  An empty `subagents` raises
  `ConfigurationError("A supervisor needs at least one subagent.")`. It passes
  `extra_tools=[DelegationTool(s) for s in subagents]`.

### `delegation_tool.py` (+, target 70 lines)
`class DelegationTool` implements `AgentTool`.
- `__init__(subagent: Agent)`. The name is
  `validate_tool_name(f"delegate_to_{subagent.name}")`, which raises `ConfigurationError`
  for a name over 64 characters.
- The parameter is
  `tool_parameter_for(name, f"Delegate a task to the {subagent.name} subagent: {subagent.description}", DelegateArguments)`,
  where `DelegateArguments(HarnessDataModel){task: str = Field(min_length=1, description="The complete, self-contained task.")}`.
- `invoke(arguments, config)`:
  1. Invalid arguments give the feedback outcome.
  2. It runs `result = await subagent.run(task, config)`. The subagent derives its own
     child config: the same `thread_id`, its own state.
  3. A `HarnessError` with `recoverable_by_model` gives
     `outcome_for_recoverable_error(error)`. Every other exception propagates.
  4. Success gives `ToolOutcome(json.dumps(result.output_json, sort_keys=True), is_error=False)`.

### `workflow_node.py` (+, target 50 lines)
`agent_workflow_node[StateT](agent: Agent, *, task_from_state: Callable[[StateT], str], update_from_result: Callable[[AgentResult[Any]], dict[str, object]]) -> Callable[..., Awaitable[dict[str, object]]]`
(typed like the node builders, so `add_node` accepts it).
The node runs `agent.run(task_from_state(state), config)` and returns
`update_from_result(result)`.

### `__init__.py` (+)
Re-exports exactly: `AgentSettings`, `GateSettings`, `AgentResult`, `Agent`,
`AgentDependencies`, `GateVerdict`, `ReactAgent`, `GatedReactAgent`, `SupervisorAgent`,
`DelegationTool` and `agent_workflow_node`. Everything else is imported from its module.

### Library templates (WP-N4 adds these to `prompt_templates/` and runs `base-harness-prompts record`)

`react_agent_system.md.j2`:
```
You are {{ agent_name }}. {{ description }}

Work step by step and use your tools when they help. When the task is complete, call the
emit_output tool exactly once, alone, with your final answer. Its arguments must match its
schema exactly. Never give the final answer as plain text.
{% if skills_index %}

{{ skills_index }}
{% endif %}
```
`gate_verifier_system.md.j2`:
```
You are a strict reviewer of the work of {{ agent_name }}, whose job is: {{ description }}

Decide whether the candidate output fully and correctly completes the task, judged against
the transcript. Approve only if it does. Otherwise give short, concrete feedback the author
can act on. Reply with the verdict JSON only.
```
`gate_review.md.j2`:
```
# Task given to the agent
{{ task }}

# Transcript of the agent's work
{{ transcript }}

# Candidate output
{{ candidate_output_json }}
```

### Tests (all against `FakeClaudeServer` with the real SDK, on the anthropic surface)

| File | Tests |
|---|---|
| `unit/agents/test_agents_transcript.py` | 1: the block rendering, plus truncation keeping the tail. |
| `integration/agents/conftest.py` | Shared fixtures: the dependencies opener on the fake server, the recorded events, the root config and the settings factory. |
| `integration/agents/test_agents_react.py` | 6: emit on the first call; an invalid emit then a valid one (feedback is an `is_error` result in the journal, and the usage of both calls is summed); a text-only or an empty reply (parametrised), then the reminder, then emit; a tool call then emit (one results message; the agent selects one skill and the tool call is `load_skill`, so the test checks the skills index in the system prompt, `load_skill` in the tool list and the skill body in the `tool_result`: the end-to-end test of skills); emit alongside a tool (emit-alone error); the call cap raises `AgentIterationLimitError`. |
| `integration/agents/test_agents_cancellation.py` | 1: a run cancelled during its second call finishes as failed, with the first call's usage. |
| `integration/agents/test_agents_gated.py` | 2, with the verifier routed by its system-prompt marker and answering `text_reply(<verdict JSON>)`: (1) approved on the first review, where the verifier request has no tools, one user message, `output_config.format` set, the gate's own model id and the exact review text; (2) rejected, then a text reply, then the revised emit goes straight to END, so the gate ran exactly once. |
| `integration/agents/test_agents_supervisor.py` | 3: a subagent refusal, which is not recoverable, ends the whole run; a delegation returns the subagent JSON as a tool result, and the subagent's requests never contain the supervisor's messages; a subagent `AgentIterationLimitError` becomes an error tool result, and the subagent's failed `AgentRunFinished` carries its code and the usage of its calls. |
| `integration/agents/test_agents_supervisor_gated.py` | 1: a supervisor over a `GatedReactAgent` (the brief's fourth agent): the exact ordered events with their agent paths `(supervisor,)` and `(supervisor, subagent)`, all on one `thread_id`. |
| `integration/agents/test_agents_output_round_trip.py` | 1: an output model with an aliased and a computed field survives emit, state and the final validation. |
| `integration/agents/test_agents_workflow_node.py` | 1: a two-node parent graph with an SQLite checkpointer runs two agents and stores their outputs. |
| `integration/agents/test_agents_overrides.py` | 1: `RunSettings` overrides change the model id, the effort and the call cap of one agent only. |

---

## composition/ (WP-N5, layer 6): the reusable composition root

### `runtime_settings.py` (+, target 50 lines)
```python
class RuntimeSettings(HarnessSettings):
    observability: ObservabilitySettings = Field(default_factory=ObservabilitySettings, description="Trace and export settings.")
    logging: LoggingSettings = Field(default_factory=LoggingSettings, description="Process logging.")
    checkpointer: CheckpointerSettings = Field(description="Which saver the workflow uses.")  # required
    run_budget: RunBudgetSettings = Field(description="Per-run caps (cost safety).")  # required
    recursion_limit: int = Field(default=200, ge=1, description="Root graph recursion limit.")
```

### `harness.py` (+, target 120 lines)
```python
@dataclass(frozen=True, slots=True)
class Harness:
    settings: RuntimeSettings
    metrics: MetricsRegistry
    checkpointer: BaseCheckpointSaver[str] | None
    agent_dependencies: AgentDependencies
    def root_config(self, *, thread_id: ThreadId, run_settings: RunSettings) -> RunnableConfig
        # build_root_runnable_config(thread_id=..., run_settings=..., budget_settings=settings.run_budget, recursion_limit=settings.recursion_limit)

@asynccontextmanager
async def open_harness(settings: RuntimeSettings, provider_settings: ProviderSettings, *,
                       tool_definitions: Sequence[ToolDefinition],
                       provided_tool_configurations: Mapping[ToolName, BaseModel],
                       prompt_directories: Sequence[Path],
                       skills_directory: Path | None,
                       git_commit: str | None) -> AsyncIterator[Harness]
```
`open_harness` does these steps in order, inside one `AsyncExitStack`:
1. `configure_logging(settings.logging)`.
2. `metrics = MetricsRegistry()`.
3. The sinks are
   `[TraceLoggingSink(settings.observability.trace_verbosity), MetricsSink(metrics)]`, plus
   `JsonlEventSink(settings.observability.jsonl_event_path)` when that path is set, with
   `stack.callback(sink.close)`.
4. `events = EventDispatcher(sinks, max_preview_characters=settings.observability.max_preview_characters)`.
5. `provider = await stack.enter_async_context(build_model_provider(provider_settings))`
   (the provider is its own async context manager).
6. `checkpointer = await stack.enter_async_context(open_checkpointer(settings.checkpointer))`.
7. It builds `AgentDependencies`, with:
   - `ClaudeModelClient(provider, events)`;
   - `PromptLibrary([*prompt_directories, default_prompt_directory()])`;
   - `ToolRegistry([*LIBRARY_TOOLS, *tool_definitions])`;
   - the provided configurations;
   - `load_skill_catalogue(skills_directory)`, or an empty `ImmutableMapping` when it is
     `None`;
   - `events` and `git_commit`.
8. It yields the `Harness`.

### `__init__.py` (+)
Re-exports `RuntimeSettings`, `Harness` and `open_harness`.

### Tests
`integration/composition/test_composition_harness.py` has 1 test: `open_harness` against
`FakeClaudeServer` (anthropic settings with the fake `base_url`) runs a `ReactAgent` under
`root_config`, `metrics.finish_run(run_id)` reports its usage, and the JSONL file set in the
settings holds the run's events. The configured run budget stops a second model call, and
the provider's SDK client is closed once the block ends.

`open_harness` configures process logging, so every test that calls it uses the fixture
`restored_logging`. It moves unchanged from `test_observability_logging_configuration.py` to
the root `conftest.py` (not autouse there), its one owner.
