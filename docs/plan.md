# Build plan: base-harness

`base-harness` is a reusable, production-ready agent library in vanilla LangGraph, for
Claude models on Amazon Bedrock. It is the second stage of the long-term plan in
`../READ_ME_BEFORE_WORKING.md`, built from scratch as its own repository.

Read this file and `docs/architecture.md` before changing anything. Module contracts live
in `docs/contracts/`, one file per package.

---

## 1. Goal

Ship three packages in one uv workspace:

| Package | Import name | What it is | May import |
|---|---|---|---|
| `base-harness` (root) | `base_harness` | The library: agents, tools, prompts, skills, structured output, model client, observability, checkpointing, config | third-party only |
| `base-harness-graphs` (`graphs/`) | `harness_graphs` | Example three-stage workflow plus a Click CLI | `base_harness` |
| `base-harness-evals` (`evals/`) | `harness_evals` | Configurable AI-as-a-judge eval CLI | `base_harness` (it loads targets by import string) |

Nothing imports `harness_evals`. The library never imports `harness_graphs`. An
architecture test enforces both rules, so the library ships without the other two.

**The agents are building blocks for LangGraph workflows, not only chatbots** (user,
2026-12-14).
- Every agent, the supervisor included, ends each run with structured output validated
  by a Pydantic model named in its YAML.
- Agents may declare a Pydantic input model.
- Any agent can be dropped into a workflow as a node (`agent_workflow_node`).

Required agent classes:
1. `ReactAgent`: a ReAct loop that always ends in validated Pydantic output through an
   `emit_output` tool. It is the default subagent.
2. `GatedReactAgent`: a ReAct loop with one verifier node. The node runs automatically
   after the first valid `emit_output` call and gives feedback. The agent then revises.
   The gate runs at most once per turn, strictly.
3. `SupervisorAgent` with a ReAct subagent: a ReAct loop whose tools include delegation
   tools. Each subagent runs with its own separate state.
4. `SupervisorAgent` with a gated ReAct subagent: the same class with a `GatedReactAgent`
   injected. The two supervisor variants differ only in the injected subagent and its
   YAML. Decision D3 explains why this is one class.

## 2. Non-negotiable rules (from the brief)

- **Claude on Bedrock only.** The Anthropic SDK's Bedrock clients, never OpenAI.
- **Configuration.** Everything is configurable in YAML and validated by frozen Pydantic
  models with `extra="forbid"`. The model id and effort have no hidden defaults.
- **Design.**
  - Vanilla LangGraph: `StateGraph` plus small custom modules. No prebuilt agents and no
    LangChain chat models.
  - Composition over inheritance. All collaborators are injected. Composition roots are
    the only places that build concrete objects.
- **Every file.**
  - Every file starts with a long docstring that states the contract of what it defines.
  - Files are about 200 lines at most, ideally fewer. Directories are flat, with many
    small files per package.
- **Coding style.**
  - Verbose names, with no acronyms.
  - Explicit, spread-out code with banner comments.
  - Custom types are used liberally: `NewType` ids, frozen dataclasses and Pydantic
    models at boundaries.
- **Errors.** One central error catalogue (`base_harness.errors`). Every raised error is a
  `HarnessError` subclass with a code, a message and a hint.
- **Observability.**
  - LangChain-style, human-readable trace logs.
  - Metrics: token usage including cache tokens, tool failures, retries and gate verdicts.
  - Optional JSONL event export.
- **Runtime behaviour.**
  - Configurable checkpointers: none, memory or SQLite.
  - Async throughout.
  - Prompt caching is configurable and on by default.
  - `thread_id` stays constant for every agent in a run. `RunnableConfig` is never
    mutated: children get derived copies.
- **Robustness.**
  - Self-healing structured output, built from scratch: the agent receives readable
    validation errors and retries.
  - Self-healing tool calls: invalid arguments and tool exceptions become error tool
    results, not crashes.
- **Prompts and skills.**
  - Jinja prompt templates live in their own folders.
  - Prompt versions are recorded by a pre-commit hook, attached to commit messages as
    trailers, and logged with every run.
  - Skills work like Claude Code skills: a `SKILL.md` index in the system prompt, plus a
    `load_skill` tool.
- **Tools.** A tool library of pure functions, registered and injected per agent. Each
  tool has a typed config object that lives in the agent's YAML.
- **Testing.**
  - Many unit tests.
  - Integration tests mock only the unreachable Bedrock service: a local fake Bedrock
    server speaks the real wire protocol, so the real SDK, HTTP, graphs, SQLite and files
    all run.
- **Docs.** Ample `README.md` files throughout, written so that a future agent can keep
  contributing without breaking the established patterns.

## 3. Key decisions

| # | Decision | Reason |
|---|---|---|
| D1 | The model client uses the official `anthropic` SDK Bedrock client (Mantle Messages endpoint) behind our own `ModelClient` protocol. It does not use `langchain-aws`. | We get native prompt caching, effort, adaptive thinking, strict tools and usage fields. We own message types, with no conversion layer, and the brief asks for no heavy abstractions. |
| D2 | LangGraph state stores Anthropic-format message dicts (`MessageParam`) with an append-only reducer. History is never edited. | Preserved-thinking models reject edited history, and append-only history keeps the prompt cache prefix valid. Plain dicts also serialise cleanly in every checkpointer. |
| D3 | One `SupervisorAgent` class takes any `DelegatableAgent` (a `ReactAgent` or `GatedReactAgent`). The two required supervisor variants are two packaged YAML configs plus the example workflow. | Composition over inheritance: two near-identical classes would duplicate the loop. The difference is purely which subagent is injected. |
| D4 | Both ReAct variants are built by one graph builder. The gated variant adds the gate node and its route. No agent subclasses another. | Composition. The only difference is one node and one routing branch. |
| D5 | Structured output uses an `emit_output` tool with `tool_choice: auto`, plus a reminder when the model ends its turn without calling it. | Forced `tool_choice` returns a 400 on Claude Opus 5.5 and Sonnet 5.5. The brief asks for self-healing output built from scratch. |
| D6 | Prompt caching (default): one explicit breakpoint on the last system block, plus top-level automatic caching for the conversation tail. Tool definitions are sorted by name, and system prompts are frozen (no dates or ids). | This is the recommended agent-loop pattern. Deterministic prefixes avoid silent cache invalidation. |
| D7 | Workspace members (`graphs/`, `evals/`) instead of subpackages. | Packaging makes the import direction structural, and the library wheel builds and ships alone. |
| D8 | The fake Bedrock server ships in the library as `base_harness.testing`. It is stdlib-only, and the core library never imports it. | Downstream projects reuse it to test their own agents offline. The user requires realistic, minimally mocked tests. |
| D9 | Run-scoped overrides travel in `RunnableConfig["configurable"]` under one key, as a frozen `RunSettings`. Children get derived configs; the thread id is checked and never changed. | The brief asks for config cascading through `RunnableConfig`, with immutability and a constant `thread_id`. |
| D10 | Operator reminders (missing `emit_output`, gate feedback) are sent as user-turn text or `tool_result` content, not mid-conversation system messages. | This works on every Claude model and endpoint. Mid-conversation system messages are model-gated. |
| D11 | Default models: `anthropic.claude-opus-5-5`. Effort `xhigh` for hard roles (supervisor, gated analyst, verifier, judge) and `low` for easy roles and subagents. Every value is set in YAML. | This mirrors the user's hard/easy rule from `CLAUDE.md` and uses one model, so there is one cache namespace. |
| D12 | No live Bedrock calls without explicit user approval and AWS cost limits. Gate G6 stays `blocked` until then. | No AWS credentials are authorised (see the user's `CLAUDE.md`). |

## 4. Work packages (one commit each, in order)

`WPn` = a work package. Each one is built by an author subagent, then reviewed by a
different subagent (gate G2) before it is committed.

| WP | Commit message | Contents | Depends on |
|---|---|---|---|
| WP0 | `chore: scaffold workspace, plan and architecture` | pyproject, workspace members, tooling config, docs, CLAUDE.md, README skeleton | - |
| WP1 | `feat(core): central errors, custom types and YAML config loading` | `errors/` (incl. `recoverable_by_model`), `types/` (incl. `enumerations.py`), `config/` (incl. `FrozenMapping`, `updated_settings`) | WP0 |
| WP2 | `feat(testing): fake Bedrock server speaking the Messages wire protocol` | `testing/` (incl. protocol validation) | WP0 |
| WP3 | `feat(models): Bedrock model client with prompt caching and usage` | `models/` (incl. own retries and the run budget ledger) | WP1, WP2 (+ WP6's shared files, see below) |
| WP4 | `feat(prompts): Jinja prompt library, git-backed versioning and skills` | `prompts/`, `prompt_templates/`, `skills/`, `.githooks/` | WP1 |
| WP5 | `feat(tools): tool registry, injection, self-healing execution and tool library` | `tools/`, `tool_library/` | WP1 |
| WP6 | `feat(runtime): observability, run context cascade and checkpointers` | `observability/`, `runtime/`, `checkpointing/` | WP1 |
| WP7 | `feat(agents): structured output and ReAct / gated ReAct agents` | `structured_output/`, `agents/` (all agent settings, state, nodes, react core and gate) | WP3–WP6 |
| WP8 | `feat(agents): supervisor agent, delegation and composition root` | `agents/` (supervisor, delegation, factory), `composition/` (incl. `validate_agent_tree`) | WP7 |
| WP9 | `feat(graphs): example three-stage sales-analysis workflow and CLI` | `graphs/` (incl. `simulation.py` and the `demo` command) | WP8 |
| WP10 | `feat(evals): configurable AI-as-a-judge eval CLI` | `evals/` | WP8 (WP9 for its packaged suite) |
| WP11 | `docs: READMEs throughout, architecture tests and validation evidence` | READMEs, `tests/architecture/`, tracker | all |

Packages that touch separate files run in parallel: WP1 with WP2; WP3, WP4, WP5 and WP6
together; WP9 with WP10. WP3 and WP5 import `EventScope` (`observability/event_scope.py`),
and WP3 imports `RunBudgetSettings` (`runtime/run_budget_settings.py`) and `ModelPrice`
(`observability/trace_settings.py`), all owned by WP6. The orchestrator creates these
small files from `contracts/runtime.md` before spawning the wave, and WP6 owns them after.

## 5. Validation gates

Every gate is run by an agent that did not write the code under test.

The user requires maximum rigour, with **adversarial self-review subagents spawned
regularly**. Their job is to break things, not to approve them.

| Gate | What is verified | How |
|---|---|---|
| G0 Adversarial design review | The contracts are consistent, complete and implementable against the real SDK and LangGraph versions. There are no API-protocol violations (tool_result grouping, append-only history, forced tool choice), no layering cycles, and no gaps against the brief. | An adversarial reviewer reads every contract plus the research notes before implementation. Findings are fixed in the contracts first |
| G1 Static + unit | Lint, format, `mypy --strict` and the full suite | `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `uv run pytest` |
| G2 Adversarial review (per WP, plus one cross-package review per wave) | The code conforms to `docs/contracts/`. Tests are not vacuous: deleting a check makes a test fail. Edge cases are covered and there are no band-aids. Docstrings, naming and length follow the rules. | A reviewer subagent reads the diff and the contract, runs probes and mutants on copies, and reports findings, which are fixed before the commit |
| G3 Live example (offline) | The real `harness-graphs` CLI runs end to end in a subprocess against the fake Bedrock server. The trace log is readable, the SQLite checkpoint resumes, the thread id is constant and caching markers are on the wire. `harness-evals run` produces a report. | A validation subagent runs the commands and inspects the logs, the journal and the report |
| G4 Clean-room install | A fresh clone with `uv sync --locked` passes the suite. The library wheel builds alone, installs into a clean venv, and runs an agent against the fake server without `graphs`/`evals` installed. | A validation subagent works in a temporary directory |
| G5 Docs | A cold-start agent can find each pattern from the READMEs alone | A reviewer answers a fixed question list using only the docs |
| G6 Live Bedrock | Real-model behaviour and evals | **Blocked** until the user provides AWS credentials and cost limits (D12) |

## 6. Runbook (for a resuming session)

0. Read `.scratch/STATE.md` first (git-ignored durable state). Update it before and after
   every step: spawning or finishing an agent, a gate result, a commit, a push.
1. Read this file, `docs/architecture.md`, and the contract file for the package being
   worked on.
2. Check health: `uv sync --locked`, `uv run ruff check`, `uv run mypy`, `uv run pytest`.
3. Verify unfamiliar SDK and LangGraph APIs against the installed source in
   `.venv/Lib/site-packages`. The findings so far are in `.scratch/research/`.
4. Delegate each WP with:
   - why the work matters;
   - the exact files to create;
   - the contract file;
   - the coding rules (`docs/architecture.md` §9);
   - verification commands;
   - a stop condition;
   - an instruction **not to commit**;
   - a request for an ultra-concise worklog appended to `.scratch/wp-NN.md`.
5. Review (G2) with a different subagent. Fix findings at the root cause.
6. Commit only that WP's files and push `dev`.
7. Update §7 and §8 below.

## 7. Progress tracker

| WP | Status | Commit | Notes |
|---|---|---|---|
| WP0 | done | e99e8cc | scaffold, plan, architecture, contracts |
| WP1 | implemented; G0 delta in progress; G2 review pending | | delta: `recoverable_by_model`, two model errors, `ImmutableMapping`/`FrozenMapping`, `updated_settings`, `types/enumerations.py`, `InvocationIdentifier` + `new_invocation_identifier` |
| WP2 | implemented; G0 delta in progress; G2 review pending | | delta: protocol validation (`messages_protocol_validation.py` + 3 helper modules), `validate_protocol=True` |
| WP3–WP11 | todo | | contracts updated for G0 (2026-12-14) |

## 8. Decision log (append-only)

| Date | Decision | Reason |
|---|---|---|
| 2026-12-13 | D1–D12 adopted | See §3 |
| 2026-12-14 | Every config is a Pydantic model loaded through the shared `base_harness.config` loaders; only `config/yaml_loading.py` imports `yaml` | User instruction |
| 2026-12-14 | Every agent (including the supervisor) has a required Pydantic `output_model` and an optional `input_model`, referenced by import string in YAML; agents are workflow nodes via `agent_workflow_node` | User instruction: workflows, not just chatbots |
| 2026-12-14 | Gate G0 (adversarial design review) added; G2 reviewers are adversarial, plus one cross-package review per wave | User instruction: maximum rigour, regular adversarial self-review |
| 2026-12-14 | `anthropic[bedrock]` extra required | SigV4 signing needs botocore (research Q1) |
| 2026-12-14 | Our own one-shot refusal fallback instead of `BetaRefusalFallbackMiddleware` | The SDK middleware only wraps `client.beta.messages`; our client uses `client.messages` |
| 2026-12-14 | G0 resolutions applied to all contracts (`.scratch/g0-resolutions.md`); the rows below summarise them | G0 adversarial design review: 2 blockers, 11 major, 16 minor |
| 2026-12-14 | History integrity: `task_text` lives in `AgentState`; `prepare_turn` closes an aborted turn's unanswered `tool_use`s; `emit_output` is accepted only when called alone (no held-back result blocks); empty responses are never appended; `StructuredCompletion` answers every `tool_use` id (R-F01–F03, F05, F06, F25) | A raising node left the thread permanently invalid; input-only keys never reach nodes; an emit beside other calls skipped their results |
| 2026-12-14 | The fake server validates the Messages protocol by default and answers 400 like the API (R-F04) | Without it, history bugs passed every test |
| 2026-12-14 | `HarnessError.recoverable_by_model` decides between an error tool result and propagation, in the executor and in delegations; errors are never classified by code prefix (R-F08) | Prefix checks missed `agent.configuration_invalid` and turned expired credentials into retry loops |
| 2026-12-14 | Run budget (`RunBudgetSettings`, default 200 model calls per run) enforced in `BedrockModelClient` through a `RunBudgetLedger`; `ModelBudgetExceededError` (R-F09) | Per-agent caps multiply across supervisors, gates and fallbacks; the user requires a session budget in the one wrapper |
| 2026-12-14 | SDK clients use `max_retries=0`; `BedrockModelClient` retries 429/5xx/connection errors itself and emits `ModelCallRetried` (R-F27) | Retries are a required metric and were invisible |
| 2026-12-14 | Every event carries `EventScope{thread_id, run_identifier, agent_path}`; metrics are always on and aggregated per run and agent path; `AgentResult.usage` is cumulative (amended in the next row: per invocation), `own_usage` is the loop's; prompt versions reach logs via `AgentRunStarted` and model-call events (the prompt-rendering event is dropped) (R-F10) | Concurrent runs and nested usage could not be attributed |
| 2026-12-14 | R-F10 amendment: usage is attributed per **invocation**, not per agent path. `InvocationIdentifier` (WP1); `EventScope.invocation_path` parallel to `agent_path`; `AgentRunner` mints one per agent run; the gate runs inside its agent's invocation; `MetricsRegistry.usage_for(run_identifier, invocation_path_prefix)`; `AgentResult.usage` is exact per invocation (failed recoverable subagent invocations included). Limit: metrics are in-process, so after a resume `usage` covers only post-resume calls | Per-agent-path attribution double-counted an agent invoked twice in one run |
| 2026-12-14 | `config.FrozenMapping` for every mapping field; `config.updated_settings` replaces `model_copy(update=...)` (banned); validators raise `ValueError` only; mutable defaults use `default_factory` (R-F11, F14) | `MappingProxyType` broke dumps and deepcopy; `model_copy(update=)` skips validation; a `HarnessError` in a validator loses field paths |
| 2026-12-14 | Tools: per-tool `ToolExecutionPolicy` (delegations have no timeout and no truncation); modules export `TOOL_SPECIFICATIONS`; tool configs go through `validate_settings`; `composition.validate_agent_tree` validates a whole tree eagerly, including the streaming/endpoint check (R-F07, F14, F23, F24) | Long subagents were cancelled and their JSON cut; late, context-free config errors |
| 2026-12-14 | Refusal fallback stays per call in the client (usage of both calls counted); the agent pins the fallback model for the rest of the turn (R-F22) | The primary model would likely refuse again on the next call |
| 2026-12-14 | Override targets: an agent name or `<agent>.gate`; `AgentRuntimeOverrides.trace_verbosity` removed (R-F20) | The verifier could not be targeted; the field had no consumer |
| 2026-12-14 | All agent settings in WP7 (`agent_settings.py`, `agent_settings_union.py`), `kind` required; agent classes are not generic (`AgentResult.output_as`); `define_tool` overloads; `ArgumentsT` bound `BaseModel`; unique names across a workflow; delegation tool names capped at 64 (R-F15, F16, F26, F28) | Import cycle, union tag errors and `mypy --strict` failures |
| 2026-12-14 | Graphs: database path via `${env:HARNESS_SALES_DATABASE:-...}`; `harness_graphs.simulation` shipped with a `demo` command; eval targets are async context managers opened once per suite and report prompt labels and usage (R-F12, F13) | Tool-list overrides were infeasible; eval isolation and score-versus-prompt tracking |
| 2026-12-14 | `types/enumerations.py` (WP1) is the only home of `EffortLevel` and `TraceVerbosity`; `langchain-core` declared and upper bounds pinned (R-F17, F18) | Duplicate definitions; reliance on verified LangGraph internals |
| 2026-12-14 | Automatic context management deferred: v1 documents it as a known limit and raises `ModelContextWindowExceededError` with an actionable hint (F21) | Out of scope for v1 |
