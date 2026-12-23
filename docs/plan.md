# Build plan: base-harness

`base-harness` is a reusable, production-ready agent library in vanilla LangGraph, for
Claude models through the Anthropic API or Amazon Bedrock, chosen by the injected
`ModelProvider`. It is the second stage of the long-term plan in
`../READ_ME_BEFORE_WORKING.md`, built from scratch as its own repository.

Read this file and `docs/architecture.md` before changing anything. Module contracts live
in `docs/contracts/`, one file per package.

---

## Design principles

0. **Lean and deliberate (user, 2026-12-21; overrides any urge to add).** This is an
   elegant, simple set of extensible building blocks for agentic systems. Every line of
   code has a cost and must be justified. Every module, class, function, setting, event,
   error code and test must trace to a requirement in the brief
   (`../READ_ME_BEFORE_WORKING.md`, second stage) or to one of these principles. No
   "good idea fairy": no bell or whistle is added because it might be useful, and
   nothing grows during implementation or review without a stated justification.
   Before planning, writing, reviewing or accepting any building block, ask **the big 3
   questions**:
   1. **Worth it?** Is this part really worth the lines of code it takes, or is it fluff
      the user did not ask for?
   2. **Fit?** How does it fit with the other parts? Is there one clear owner, with no
      overlap and no duplicated responsibility?
   3. **Elegant?** Is this the most elegant, reusable, simple and readable way to build
      it?
   If any answer is weak, cut it or simplify it. Do not overcorrect, though. The custom
   observability system, the custom types, and prompt versioning and templating stay,
   because the brief asks for them. Each of their parts must still be deliberate and as
   small as it can be.
1. **Simple, rigid edges that fail fast.** Every configuration boundary (config files,
   frontmatter, tool configurations, eval suites and datasets) is validated by a strict
   Pydantic model with no type conversion. A missing, unknown or wrongly typed input
   fails at once, with its source, field path and an actionable hint. Nothing is
   guessed, coerced or skipped. Model-facing inputs (tool arguments, emitted output) are
   validated against their schemas too, and failures go back to the model as readable
   feedback (self-healing).
2. **No silent defaults.** A default is defined once, explicitly, on its settings-model
   field, with its meaning documented; nothing else restates or overrides it. A field
   with no universally correct value (provider kind, model ids, Bedrock region, prompts,
   output models, tool names, file paths) is required. `None` has one documented
   meaning per field.
3. **No environment interpolation and no type conversion.** One named file is loaded by
   one pipeline into one model. Values are never pulled from the environment, converted,
   merged from layers or override files, or inferred. Values that exist only at run time
   (a database path on the command line) are passed by the composition root as typed
   values. Credentials are secrets, not configuration: they come only from each
   provider's credential chain.
4. **Flexibility lives in the architecture.** Dependency injection, protocols,
   composition and small modules with rigid, traceable contracts make providers, model
   clients, tools, prompts and agents swappable. Flexibility never means lenient inputs.
5. **Lean tests; validation stays paramount.** One sharp test per behaviour or contract
   clause, with no duplicate coverage. The fake server is feature-complete. Every work
   package has an end-to-end integration test against the fake server with the real SDK,
   because the system must work the first time it runs.

---

## 1. Goal

Ship three packages in one uv workspace:

| Package | Import name | What it is | May import |
|---|---|---|---|
| `base-harness` (root) | `base_harness` | The library: agents, tools, prompts, skills, structured output, model providers, model client, observability, checkpointing, config | third-party only |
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

- **Claude through the Anthropic API or Amazon Bedrock**, chosen by the injected
  `ModelProvider` and reached through the official `anthropic` SDK clients; never OpenAI.
- **No live calls to either provider** without explicit user approval and cost limits.
- **Configuration.** Everything is configurable in YAML and validated by strict, frozen
  Pydantic models with `extra="forbid"`, through the one `base_harness.config` pipeline
  (design principles 1–3). Every CLI command names its configuration explicitly (a file
  or a packaged config by name). The model id and effort have no hidden defaults.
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
  - Prompt versions are recorded in a committed manifest by `base-harness-prompts record`,
    checked read-only by the pre-commit hook and a test, and logged with every run.
  - Skills work like Claude Code skills: a `SKILL.md` index in the system prompt, plus a
    `load_skill` tool.
- **Tools.** A tool library of pure functions, registered and injected per agent. Each
  tool has a typed config object that lives in the agent's YAML.
- **Testing.**
  - Unit tests for every contract clause, kept lean: one sharp test per behaviour, no
    duplicate coverage (user, 2026-12-15).
  - Integration tests mock only the unreachable provider services: a local fake Claude
    server speaks the real wire protocols of the Anthropic API, Bedrock Mantle and
    bedrock-runtime, so the real SDK, authentication, HTTP, graphs, SQLite and files all
    run. A root test fixture keeps every test away from real hosts and credentials.
- **Docs.** Ample `README.md` files throughout, written so that a future agent can keep
  contributing without breaking the established patterns.

## 3. Key decisions

| # | Decision | Reason |
|---|---|---|
| D1 | The model client uses the official `anthropic` SDK clients (`AsyncAnthropic`, `AsyncAnthropicBedrockMantle`, `AsyncAnthropicBedrock`) behind an injected `ModelProvider` (`providers/`, layer 2), called only by `models.ClaudeModelClient`. It does not use `langchain-anthropic` or `langchain-aws`. | The three clients share one `messages` resource, so the providers differ only in construction and credentials, wire model ids, exceptions and prices. We get native prompt caching, effort, adaptive thinking, strict tools and usage fields on both providers, own the message types with no conversion layer, and keep abstractions light. |
| D2 | LangGraph state stores Anthropic-format message dicts (`MessageParam`) with an append-only reducer. History is never edited. | Preserved-thinking models reject edited history, and append-only history keeps the prompt cache prefix valid. Plain dicts also serialise cleanly in every checkpointer. |
| D3 | One `SupervisorAgent` class takes any `DelegatableAgent` (a `ReactAgent` or `GatedReactAgent`). The two required supervisor variants are two packaged YAML configs plus the example workflow. | Composition over inheritance: two near-identical classes would duplicate the loop. The difference is purely which subagent is injected. |
| D4 | Both ReAct variants are built by one graph builder. The gated variant adds the gate node and its route. No agent subclasses another. | Composition. The only difference is one node and one routing branch. |
| D5 | Structured output uses an `emit_output` tool with `tool_choice: auto`, plus a reminder when the model ends its turn without calling it. | Forced `tool_choice` returns a 400 on Claude Opus 5.5 and Sonnet 5.5. The brief asks for self-healing output built from scratch. |
| D6 | Prompt caching (default): one explicit breakpoint on the last system block, plus one on the last block of the last message, which moves with the conversation (never the top-level field: bedrock-runtime answers it with a 400). Tool definitions are sorted by name, and system prompts are frozen (no dates or ids). | This is the recommended agent-loop pattern. Deterministic prefixes avoid silent cache invalidation. |
| D7 | Workspace members (`graphs/`, `evals/`) instead of subpackages. | Packaging makes the import direction structural, and the library wheel builds and ships alone. |
| D8 | The fake Claude server ships in the library as `base_harness.testing`. It is stdlib-only, and the core library never imports it. | Downstream projects reuse it to test their own agents offline. The user requires realistic, minimally mocked tests. |
| D9 | Run-scoped overrides travel in `RunnableConfig["configurable"]` under one key, as a frozen `RunSettings`. Children get derived configs; the thread id is checked and never changed. | The brief asks for config cascading through `RunnableConfig`, with immutability and a constant `thread_id`. |
| D10 | Operator reminders (missing `emit_output`, gate feedback) are sent as user-turn text or `tool_result` content, not mid-conversation system messages. | This works on every Claude model and endpoint. Mid-conversation system messages are model-gated. |
| D11 | Models in the packaged configs: `claude-opus-5-5` (a neutral id). Effort `xhigh` for hard roles (supervisor, gated analyst, verifier, judge) and `low` for easy roles and subagents. Model id and effort are required settings with no default, so every value is written in YAML. | This mirrors the user's hard/easy rule from `CLAUDE.md` and uses one model, so there is one cache namespace. |
| D12 | No live calls to either provider without explicit user approval and cost limits. Gate G6 stays `blocked` until then. | No live credentials are authorised for this library (see the user's `CLAUDE.md`). |
| D13 | Neutral model identifiers everywhere outside `providers/`: `ModelIdentifierField`, an allow-list (`^[a-z0-9]+(-[a-z0-9]+)*$`) on every neutral-id field. A response's identity is the neutral id that was requested, never `message.model`. | Wire ids differ per provider (`anthropic.` prefixes, inference profiles, ARNs); one agent YAML must run on either provider, and fallback pinning, metrics and prices must not leak wire ids. |
| D14 | The refusal fallback is client-side on every provider. | Bedrock has no server-side `fallbacks`; one mechanism behaves the same everywhere. |
| D15 | No default provider. The provider is injected, already opened, into `HarnessRuntime.open`; runtime settings have no provider field; CLIs that call a model require `--provider anthropic\|bedrock` or `--provider-config PATH`. | One source of truth, no ownership flag, and no silent spend on an unintended provider. |
| D16 | Prices live with the provider (`PriceTable` from its settings). Prices are copied into a provider config from the provider's pricing page, and a cost cap without a price for the model fails before the call is made. Observability is price-free; callers price usage with `provider.price_table`. | Prices differ per provider and per Bedrock inference profile; the cost cap must use the prices of the provider that serves the calls. |
| D17 | A provider's SDK client lives exactly as long as its `async with` scope, created in `__aenter__` and bound to that event loop; `messages()` refuses use when not open, closed or on another loop. | Reusing an SDK client across event loops or after close fails with retryable connection errors that burn retries and budget. |
| D18 | The test safety net: a root autouse session fixture applies `applied_fake_credentials()` (dummy keys, tripwire base URLs on a closed local port, removed tokens, profiles and federation variables, nonexistent AWS config files) with an isolated Anthropic config directory. | A missing `base_url` means a real host, and developer machines hold real keys and profiles; no test may make a billed call or send real tokens. |

## 4. Work packages (one commit each, in order)

> **Superseded on 2026-12-21.** The remaining work follows `docs/blueprint.md` §4. The cuts
> to the landed code are L1–L5, and the new packages are N1–N7, each specified file by file
> in `docs/contracts/`. The table below is kept as history.

`WPn` = a work package. Each one is built by an author subagent, then reviewed by a
different subagent (gate G2) before it is committed.

| WP | Commit message | Contents | Depends on |
|---|---|---|---|
| WP0 | `chore: scaffold workspace, plan and architecture` | pyproject, workspace members, tooling config, docs, CLAUDE.md, README skeleton | - |
| WP1 | `feat(core): central errors, custom types and YAML config loading` | `errors/` (incl. `recoverable_by_model`), `types/` (incl. `enumerations.py`), `config/` (incl. `FrozenMapping`, `updated_settings`) | WP0 |
| WP2 | `feat(testing): fake Claude server speaking the Messages wire protocols` | `testing/` (incl. protocol validation, the three surfaces and AWS eventstream), the root `conftest.py` safety net | WP0 |
| WP3 | `feat(models): model providers and the Claude model client with prompt caching and usage` | `providers/` (`contracts/providers.md`: Anthropic API and Bedrock providers, prices, presets) and `models/` (`contracts/models.md`: own retries and the run budget ledger) | WP1, WP2; `models/` also WP6 |
| WP4 | `feat(prompts): Jinja prompt library, git-backed versioning and skills` | `prompts/`, `prompt_templates/`, `skills/`, `.githooks/` | WP1; `skills/` also WP5 |
| WP5 | `feat(tools): tool registry, injection, self-healing execution and tool library` | `tools/`, `tool_library/` | WP1, WP6 |
| WP6 | `feat(runtime): observability, run context cascade and checkpointers` | `observability/`, `runtime/`, `checkpointing/` | WP1 |
| WP7 | `feat(agents): structured output and ReAct / gated ReAct agents` | `structured_output/`, `agents/` (all agent settings, state, nodes, react core and gate) | WP3–WP6 |
| WP8 | `feat(agents): supervisor agent, delegation and composition root` | `agents/` (supervisor, delegation, factory), `composition/` (incl. `validate_agent_tree`) | WP7 |
| WP9 | `feat(graphs): example three-stage sales-analysis workflow and CLI` | `graphs/` (incl. `simulation.py` and the `demo` command) | WP8 |
| WP10 | `feat(evals): configurable AI-as-a-judge eval CLI` | `evals/` | WP8 (WP9 for its packaged suite) |
| WP11 | `docs: READMEs throughout, architecture tests and validation evidence` | READMEs, `tests/architecture/`, tracker | all |

Authors are scheduled in waves that follow the import layers (architecture §1), so every
author builds on landed code and never on stubs. A work package that spans two layers has
one author per part and is committed once, when both parts have passed G2:

| Wave | Runs in parallel | Layer |
|---|---|---|
| A | WP1 ∥ WP2 | 0–1, testing |
| B | WP6 (observability, runtime, checkpointing) ∥ WP3 part 1 (`providers/`) ∥ WP4 part 1 (`prompts/`, `prompt_templates/`, `.githooks/`) | 2, and 3 for prompts (needs only layers 0–1) |
| C | WP3 part 2 (`models/`) ∥ WP5 (`tools/`, `tool_library/`) | 3 |
| D | WP4 part 2 (`skills/`) | 4 |
| E | WP7, then WP8 | 4–6 |
| F | WP9 ∥ WP10, then WP11 | members, docs |

Each wave ends with a cross-package adversarial review of its packages before the next wave
starts.

## 5. Validation gates

Every gate is run by an agent that did not write the code under test.

The user requires maximum rigour, with **adversarial self-review subagents spawned
regularly**. Their job is to break things, not to approve them. Reviews are
proportionate: one adversarial review plus one verification round per work package.

| Gate | What is verified | How |
|---|---|---|
| G0 Adversarial design review | The contracts are consistent, complete and implementable against the real SDK and LangGraph versions. There are no API-protocol violations (tool_result grouping, append-only history, forced tool choice), no layering cycles, and no gaps against the brief. | An adversarial reviewer reads every contract plus the research notes before implementation. Findings are fixed in the contracts first |
| L Lean audit (once, before wave C; then the big 3 questions inside every G0/G2) | Every landed module and every remaining contract traces to the brief or a principle, and passes the big 3 questions. Bloat is cut deliberately, without overcorrecting: keep custom observability, custom types, prompt templating and versioning, each at its leanest. | A requirements trace: brief requirement → building block → files. Every part with no trace, or with a weak big-3 answer, is cut or simplified. The orchestrator decides each cut, the contract changes first, then the code. Lines of code are reported before and after |
| G1 Static + unit | Lint, format, strict type checking and the full suite | `uv run ruff check`, `uv run ruff format --check`, `uv run python -m mypy`, `uv run python -m pytest` |
| G2 Adversarial review (per WP, plus one cross-package review per wave) | **The big 3 questions first (principle 0)**: each part is worth its lines, fits with one owner, and is built as simply as possible. Reviewers report bloat and simplifications as findings, and never propose new features. Then the code conforms to `docs/contracts/`. Edges are rigid: bad inputs fail fast with a field path and hint, and no default is defined twice. Tests are lean and not vacuous: deleting a check makes a test fail. Edge cases are covered and there are no band-aids. Docstrings, naming and length follow the rules. | One reviewer subagent reads the diff and the contract and runs probes. It runs mutants on copies **only where it doubts a test**. It reports findings, including any deviation from the blueprint (extra or missing parts). After the fixes, one verification round confirms them before the commit |
| G3 Live example (offline) | The real `harness-graphs` CLI runs end to end in a subprocess against the fake Claude server, with an explicit `--config` or `--packaged-config`, `--database` and `--provider-config` on the Anthropic API surface, and a smoke run on each Bedrock surface. The trace log is readable, the SQLite checkpoint resumes, the thread id is constant and caching markers are on the wire. `harness-evals run` produces a report. | A validation subagent runs the commands and inspects the logs, the journal and the report |
| G4 Clean-room install | A fresh clone with `uv sync --locked` passes the suite. The library wheel builds alone, installs into a clean venv, and runs an agent against the fake server without `graphs`/`evals` installed. | A validation subagent works in a temporary directory |
| G5 Docs | A cold-start agent can find each pattern from the READMEs alone | A reviewer answers a fixed question list using only the docs |
| G6 Live smoke | A live smoke run on **one** provider: real-model behaviour and evals, and a check that Bedrock responses carry the `request-id` header (F19) | `BASE_HARNESS_LIVE_TESTS=1 uv run python -m pytest -m live` in its own process (the root `conftest.py` then deselects every other test and does not apply the safety net). Needs the user's approval, credentials, verified prices and a cost cap (D12). First live run passed on 2026-12-23 (§8); the evals and Bedrock have not run live |

## 6. Runbook (for a resuming session)

0. Read `.scratch/STATE.md` first (git-ignored durable state). Update it before and after
   every step: spawning or finishing an agent, a gate result, a commit, a push.
1. Read this file, `docs/architecture.md`, and the contract file for the package being
   worked on.
2. Check health: `uv sync --locked`, `uv run ruff check`, `uv run python -m mypy`,
   `uv run python -m pytest`. Tests run inside the root `conftest.py` safety net; never
   weaken it, and never run live tests without the user's approval.
3. Verify unfamiliar SDK and LangGraph APIs against the installed source in
   `.venv/Lib/site-packages`. The findings so far are in `.scratch/research/`.
4. Delegate each WP with:
   - why the work matters;
   - the exact files to create;
   - the contract file (WP3 has two: `contracts/providers.md` and `contracts/models.md`);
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
| WP1 | committed, G2 done | c070ff4..6a0a36d | errors, types, config: one strict loading pipeline; TokenUsage split by cache TTL and keyword-only |
| WP2 | committed, G2 done | d89642f..cbfdfe7 | `FakeClaudeServer` (three surfaces), `applied_fake_credentials`, root `conftest.py` safety net |
| WP3 part 1 | committed, G2 done | 8e1e11f..ab6aa0c | `providers/`: Anthropic and Bedrock providers, credential preflight, prices per cache-write category |
| WP4 part 1 | committed, G2 done | b8310e8..10aea67 | `prompts/`, `.githooks/`: explicit `record` plus a read-only `check` (no commit-mutating hooks) |
| WP6 | committed, G2 done | 8200ad7..a71426b | `observability/`, `runtime/`, `checkpointing/`. **Flagged by the user as bloated**: in the lean audit |
| Architecture tests | committed | 8bd162b | `tests/architecture/` (layers, yaml isolation, ≤200 lines, docstrings) |
| Wave B cross-review | done, fixes committed | 55c6ef4, 5a9362d | `.scratch/wave-b-cross-review.md` |
| **Lean audit (L)** | done; user corrections applied | | Result: the rigid `docs/blueprint.md` plus rewritten contracts |
| **Blueprint L1–L5, N1–N7** | approved 2026-12-21 (the verifier is one structured-output call) | | See `docs/blueprint.md` §4 for the order |
| L3a runtime, checkpointing | committed, G2 done | 87e3c9a, 26602b4 | `RunContext`, `RunBudgetLedger`, `patch_config`; LangGraph savers |
| L5 testing | committed, G2 done | 160fcf4 | stdlib `ThreadingHTTPServer`; 4293 → 1750 lines |
| L4 observability | committed, G2 done | 25428c9 | 2216 → about 1570 lines |
| L3b providers | committed, G2 done | 752eca6 | clients built in `__init__`, closed in `__aexit__` |
| L2 prompts | committed, G2 done | 5dd5d2a | Jinja loaders, git-tied versions, hook over explicit directories; worktree-safe |
| L1 errors, config | committed, G2 done | 5c2ef45 | 26 codes; load-and-crash; `hide_input_in_errors` |
| N2 tools, tool_library | committed, G2 done | 0b4833d | pure-function tools; strict arguments; read-only SQLite (attach limit 0); `ToolCallCompleted.error_code` deleted |
| N3 skills | committed, G2 done | bfb196f | SKILL.md catalogue, `load_skill` tool, `LOAD_SKILL_TOOL_NAME`, utf-8-sig |
| N1 models | committed, G2 done | 5f7660e | `ClaudeModelClient.call`; usage recorded after the completed event; TTL-correct cache writes |
| Whole-library review of L1–L5 | done, fixes committed | this commit's two parents | unpriced calls refused before paying; API key kept out of tracebacks; uncalled code cut; metrics covered |
| N4 agents, library templates | committed, G2 done | this commit | the four agents; one call-cap rule; output stored in the form its model accepts back |
| N5 composition | committed; G2 done | 48817ac, then the review fixes | `open_harness`, `RuntimeSettings` |
| N6 graphs | committed; G2 done | 35423b9, then the review fixes | the example workflow and its CLI |
| N7 evals | committed; G2 done | 1bd964b, then the review fixes | suite, judge, runner and CLI |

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
| 2026-12-14 | D1 superseded: the official SDK clients sit behind an injected `ModelProvider` (`providers/`, layer 2); the Anthropic API and Amazon Bedrock are interchangeable by dependency injection (provider redesign v2, `.scratch/provider-redesign.md`, G0-R findings F01–F19) | User requirement: either Bedrock or the Anthropic API, as if the library had always been built around a provider seam |
| 2026-12-14 | D13 adopted: neutral model ids with an allow-list on every neutral-id field; response identity from the request (F01, F09) | Wire ids leaked into fallback pinning, metrics and prices on Bedrock |
| 2026-12-14 | D14 adopted: client-side refusal fallback on every provider | Bedrock has no server-side `fallbacks` |
| 2026-12-14 | D15 adopted: no default provider; provider injected into `HarnessRuntime.open`; CLIs require `--provider` or `--provider-config`; `--bedrock-base-url` and `HarnessRuntimeSettings.connection` removed (F03) | Three sources of truth and an ownership flag; a required settings field broke defaults |
| 2026-12-14 | D16 adopted: prices per provider (`PriceTable`); `ObservabilitySettings.model_prices` and `MetricsSnapshot.estimated_cost` removed (F07) | Bedrock prices differ; the cost cap must use the serving provider's prices |
| 2026-12-14 | D17 adopted: provider lifecycle is the `async with` scope, bound to one event loop (F04, F15) | Cross-loop reuse and use after close burned retries silently |
| 2026-12-14 | D18 adopted: root autouse safety net with tripwire base URLs and an isolated config directory (F06, F13) | Opt-in fake credentials allowed billed calls and profile leaks |
| 2026-12-14 | Fake server serves bedrock-runtime streaming as AWS eventstream; `ProviderCapabilities` and the endpoint/streaming check are not part of the design (F05) | Streaming works on every provider; only the old fake lacked it |
| 2026-12-14 | `anthropic[bedrock]` stays mandatory for every user (F18) | One install path; no raw `ModuleNotFoundError` branch |
| 2026-12-14 | Documented commands use module invocation: `uv run python -m mypy`, `uv run python -m pytest` | Works everywhere without launcher executables |
| 2026-12-15 | G0-R2 resolutions (R2-01–R2-08): live tests run in their own process (`-m live`, no safety net, other tests deselected); the fake `anthropic` surface accepts `x-api-key` or Bearer; the safety net scrubs every credential-chain variable of botocore and the SDK; 408 and 409 are retryable like the SDK, `APIResponseValidationError` → `ModelResponseInvalidError`; workspace composition roots may import `providers`; the demo passes the fake server's region explicitly; presets ship empty price tables; per-endpoint Bedrock bearer variables documented | Adversarial pass on the redesign contract diff (`.scratch/g0r-provider-review.md`, G0-R2) |
| 2026-12-15 | Authors run in layer-ordered waves (§4 table); a package spanning two layers has one author per part and one commit; no orchestrator-written stub files | `models/` and `tools/` need WP6's events and dispatcher, not just three small files; stubs would put authors on unlanded code |
| 2026-12-15 | S1, the config pipeline: one rigid path, `load_settings(path, model)` (UTF-8 read → strict `SafeLoader` that only rejects duplicate keys, anchors, aliases, the merge key and non-standard tags → mapping root → JSON-compatible data → strict JSON-mode validation → frozen model) plus `validate_settings` for parsed data. Deleted: `${env:}` interpolation and every `environment=` parameter, `yaml_core_schema.py`, `deep_merge.py`, override and layered loading, `load_packaged_settings`, `parse_settings_text`, the sequence loaders and `EnvironmentVariableMissingError`. `HarnessSettings`/`HarnessDataModel` are strict; `updated_settings` replaces top-level fields only; `FrozenMapping` validates from a `dict` (or its own `ImmutableMapping`) only; `TraceVerbosity` is `silent`/`summary`/`full`; eval datasets are a `{cases: [...]}` mapping document | User steer (`.scratch/rigid-edges-steer.md`): rigid edges, no interpolation, no type conversion; one file is one model |
| 2026-12-15 | S1, defaults: a default is defined once, explicitly, as `Field(default=..., description=...)` on its settings-model field; nothing else restates or overrides it (no CLI option defaults, no `value or fallback`, no second constant, no packaged YAML repeating it). Required: provider `kind`, model ids, Bedrock `aws_region` (no `AWS_REGION` fallback), prompt template names, output models, tool names (emit tool names included) and file paths. `None` defaults have one documented meaning | User clarification: "config models can declare defaults, so long as they are consistently defined in one place only and nicely explicit" |
| 2026-12-15 | S1, explicit selection: every CLI command names its config (`--config PATH` or `--packaged-config NAME`, `--provider NAME` or `--provider-config PATH`, `--suite PATH`); `export-config` commands write packaged configs to files. Run-time values are typed values from the composition root: the graphs CLI requires `--database PATH` and passes the sqlite tools' typed configuration as `provided_tool_configurations` (bindings write `configuration: null`). **R-F12 (`${env:HARNESS_SALES_DATABASE:-...}`) superseded** | No implicit config fallbacks; interpolation is gone |
| 2026-12-15 | The run budget is runtime configuration: `HarnessRuntimeSettings.run_budget`, held and enforced by the `RunBudgetLedger`. `RunSettings.budget`, `ModelRequest.budget`, the `budget` parameter of `StructuredCompletion.complete` and `HarnessRuntime.build_run_settings` removed | `RunSettings.budget = None` meant "the runtime default" or "no cap" depending on whether `build_run_settings` had run: a silent fallback with two meanings |
| 2026-12-15 | S2: fail fast everywhere. Missing inputs, unknown keys, wrong types, missing files, missing prices under a cost cap, and unknown agent or tool names raise at once with the field path and a hint; nothing is guessed, coerced, defaulted or skipped; errors never echo secrets | User steer: silent defaults cause unpredictable, hard-to-trace behaviour |
| 2026-12-15 | S3: lean tests. The fake server is feature-complete (three surfaces, protocol validation, eventstream): no new protocol rules or features unless a later WP cannot be tested without them. One test per behaviour or contract clause; parametrise only where inputs vary; no duplicate unit/integration coverage; every WP keeps an end-to-end test against `FakeClaudeServer` with the real SDK. G2 is one adversarial review plus one verification round, with at least 5 mutants on the riskiest logic | User steer: the testing system was over the top; validation stays paramount |
| 2026-12-15 | S4: flexibility lives in the architecture (dependency injection, protocols, composition, small modules with rigid contracts), never in lenient inputs | User steer |
| 2026-12-16 | Prompt versioning: explicit record plus a read-only check; no commit-mutating hooks. `base-harness-prompts record` plans against `HEAD`'s committed manifest only and writes the working tree only (entries never removed); `check` / `check --staged` (the pre-commit hook) are read-only; `prepare-commit-msg` and `Prompt-Version` trailers deleted; a repository test catches stale manifests from commits that skip hooks | G2 prompts review (`.scratch/g2-wp04-prompts-review.md`): hooks that stage manifests or add trailers cannot be made reliable across merge, rebase, cherry-pick, revert, amend and partial commits; user steer: simple, rigid, reliable |
| 2026-12-21 | Principle 0, lean and deliberate: every part must trace to the brief and pass the big 3 questions (worth its lines? fits with one owner? most elegant, reusable, simple and readable?). A one-off lean audit (gate L) runs before wave C on the landed code and every remaining contract, cutting bloat deliberately without overcorrecting; the big 3 questions then run inside every G0/G2 | User steer: the system had grown well beyond the brief (observability named as an example); lines of code come at a cost |
| 2026-12-21 | Blueprint (`docs/blueprint.md` §1, L1–L16): keep the error catalogue and process-level metrics; config is load-and-crash (`yaml.safe_load` plus strict Pydantic, raw errors); one 6-field `AgentState` per agent, one task per invocation; one `max_model_calls` cap; SDK retries, no fallback, no simulation; out-of-the-box modules where simpler (stdlib HTTP server, Jinja loaders and meta, `patch_config`, LangGraph savers, Pydantic schemas); explicit composition, no factory; the verifier and the judges are `ReactAgent`s; sequential tools; a per-run ledger in `RunContext`; prompts without frontmatter, checked on the working tree; one library tool; providers without lifecycle states. Contracts rewritten as rigid per-file specifications | User review of the lean audit: the audit went too far on the catalogue and metrics, but the config fault tolerance, the multi-state lifecycles and the simulation mode were bloat. Root cause of the sprawl: subagents decided implementations, so the plan must be rigid and detailed, with no room for improvisation |
| 2026-12-23 | READMEs: the root one holds the file map and design patterns, `src/base_harness/README.md` maps the packages, and a package has its own README only where a contributor adds something (agents, tools, prompts, skills, providers, observability, tests). They give orientation and steps; `docs/contracts/` alone holds exact APIs | The brief asks for ample READMEs a future agent can work from; repeating the contracts would create a second source of truth |
| 2026-12-23 | First live run: `harness-graphs run` on the Anthropic API, `claude-sonnet-5-6` agents with a `claude-haiku-5-5` subagent, under a $0.50 cap. Correct answer at the first attempt: 9 calls, $0.032, prompt cache read, gate approved | User approval of sparing live runs on Sonnet and Haiku; requests were checked against the API docs and rehearsed on the fake server first |
| 2026-12-23 | Example and evals configs moved to `claude-sonnet-5-6`, with `claude-haiku-5-5` for `sql_analyst`. Live on the Anthropic API, first attempt: `harness-graphs run` correct (9 calls, $0.036); `harness-evals run` 3 of 3 passed with scores 4, 4, 5 (32 calls, $0.083) | User request |
| 2026-12-23 | Conversation caching moved from the top-level `cache_control` field to the last message block, and `bedrock.yaml` to the runtime endpoint with `global.anthropic.` ids | The docs say bedrock-runtime answers the top-level field with a 400, and list Sonnet 5.6 on bedrock-runtime only. The fake server had accepted the field; it now rejects it there. A captured real Anthropic stream decodes identically on all three fake surfaces. No live Bedrock call has been made |
| 2026-12-23 | Three gaps against the brief are closed, with no new files, classes, settings or CLI options: (A) a failed agent run reports the calls and tokens it used; (B) prompt versions and the git commit are metadata of every `AgentResult` and eval report; (C) `run_suite` takes any workflow as one async function, and only the evals `cli.py` knows the sales workflow | User request after auditing the slimmed library against the brief. Out of scope: tool timeouts, parallel tools, fallback models, a resume command. Adversarial review: no high-severity finding; 5 of 7 findings fixed |
