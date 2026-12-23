# Skills

A skill is a set of instructions the model loads only when it needs them. Its name and description
are listed in the agent's system prompt; the `load_skill` tool returns the body.

## Add a skill

1. Create `<skills directory>/<skill-name>/SKILL.md`:

   ```
   ---
   name: sql-style
   description: SQLite query style for the sales database.
   ---
   - Name the columns you select; never use SELECT *.
   ```

2. Pass the directory to `open_harness(skills_directory=...)`.
3. Select the skill in an agent's YAML: `skills: [sql-style]`. The agent's system prompt template
   must print `skills_index`, as `react_agent_system.md.j2` does.

Exact API: `docs/contracts/prompts.md`.
