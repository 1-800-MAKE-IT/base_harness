# Agents

One engine, `AgentLoop`, runs every agent: call the model, run its tools, repeat until it calls
`emit_output` with valid arguments. `docs/architecture.md` section 2 draws the loop.

## Add an agent to a workflow

1. Write its output as a `HarnessDataModel`. Its schema is what the model must fill in.
2. Add an `AgentSettings` field to the workflow's settings, and its values to the YAML:

   ```yaml
   sql_analyst:
     name: sql_analyst
     description: Answers one data question with read-only SQL on the sales database.
     model: {model_identifier: claude-opus-5-5}
     system_prompt: sql_analyst_system
     tools: [{name: sqlite_query}]
     skills: [sql-style]
   ```

3. Construct it in the composition root:

   ```python
   sql_analyst = ReactAgent(
       settings.sql_analyst, output_model=SqlFindings, dependencies=dependencies
   )
   analyst = SupervisorAgent(
       settings.analyst, subagents=[sql_analyst], output_model=Analysis, dependencies=dependencies
   )
   ```

4. Embed it in a graph with `agent_workflow_node`, or call `await agent.run(task, config)`
   with a config from `harness.root_config(...)`.

The agent type and its subagents are chosen in code, never in YAML. A supervisor sees only a
subagent's output, and a subagent sees only its task. A `description` is read by models: it goes
into the agent's own prompt and into its supervisor's delegation tool.

Exact API: `docs/contracts/agents.md`.
