# Principles, requirements and checks

`base-harness` is a reusable, production-ready agent library in vanilla LangGraph, for Claude
models through the Anthropic API or Amazon Bedrock. This page says what it must be, and how a
change is checked. The build is finished; its work packages and dated decision log are in git
(`git show fcf658c:docs/plan.md`).

## Design principles

0. **Lean and deliberate (user, 2026-12-21; overrides any urge to add).** This is an
   elegant, simple set of extensible building blocks for agentic systems. Every line of
   code has a cost and must be justified. Every module, class, function, setting, event,
   error code and test must trace to a requirement (below) or to one of these principles. No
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
   fails at once, with the raw error and its field path. Nothing is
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

## Requirements

**Three packages in one uv workspace.** The library `base_harness`; `graphs/`, an example
three-stage workflow with a Click CLI; and `evals/`, a configurable AI-as-a-judge CLI. The library
imports neither, and ships without them.

**Agents** are building blocks for LangGraph workflows, not only chatbots. Every one, supervisors
included, ends in output validated by a Pydantic model:
1. a ReAct agent;
2. a gated ReAct agent: one verifier call after the first valid output, at most once;
3. a supervisor with a ReAct subagent, which has its own separate state;
4. a supervisor with a gated subagent.

**Building blocks**
- Vanilla LangGraph: `StateGraph` plus small modules. No prebuilt agents.
- Everything configurable in YAML, through strict, frozen Pydantic models.
- Self-healing tool calls and structured output: a mistake the model can fix goes back to it as
  readable feedback.
- Pure-function tools, each with a typed configuration in the agent's YAML.
- Jinja prompts in their own folders, versioned and logged with every run. Skills in the style of
  Claude Code.
- Readable trace logs; metrics for tokens, cache, cost, failures and gate verdicts; JSONL export.
- One central error catalogue.
- Checkpointers: none, memory or SQLite. Async throughout. Prompt caching on by default.
- A constant `thread_id` per run, and a `RunnableConfig` that is never mutated.

**Safety**
- Claude only, through either provider; never OpenAI.
- No live call without the user's approval and a cost limit. Every test runs offline against the
  fake Claude server, behind the root `conftest.py` safety net.

**Code** follows `docs/architecture.md` §9.

---

## Checking a change

| Check | How |
|---|---|
| Static checks and tests | `uv run ruff check`, `uv run ruff format --check`, `uv run python -m mypy`, `uv run python -m pytest` |
| Adversarial review, after each large piece of work | A reviewer who did not write the code tries to break it: the big 3 questions first, then the contract, then correctness. Findings are fixed at their root cause |
| Example, offline | The graphs and evals CLI tests run end to end against the fake server |
| Clean install | A fresh clone passes with `uv sync --locked`; the library wheel installs and runs an agent alone |
| Live run | One small run on one provider, only with the user's approval, credentials, verified prices and a cost cap. If it fails, stop and find the cause before another |
