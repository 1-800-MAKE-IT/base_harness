# Tools

A tool is a pure function `(arguments, configuration) -> str` (sync or async). The model fills in
the arguments; you supply the configuration. `tool_library/sqlite_query.py` is the example to copy.

## Add a tool

1. Write the arguments as a `HarnessDataModel` and the configuration as a `HarnessSettings`
   (or use `NoConfiguration`).
2. Write the function. Raise `ToolExecutionError` for a failure the model can fix, such as bad
   SQL: it goes back to the model. Any other exception stops the run.
3. Wrap both in a `ToolDefinition`. Its description is what the model reads.
4. Pass the definition to `open_harness(tool_definitions=[...])`. A tool every application needs
   goes in `tool_library` and `LIBRARY_TOOLS` instead.
5. Bind it by name in an agent's YAML, with its configuration if it has one:

   ```yaml
   tools:
     - name: my_tool
       configuration: {max_rows: 20}
   ```

A value known only at run time, such as a database path, goes through
`open_harness(provided_tool_configurations=...)`, and the YAML then gives only the name.

Exact API: `docs/contracts/tools.md`.
