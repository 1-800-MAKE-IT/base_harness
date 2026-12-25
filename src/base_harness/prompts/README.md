# Prompts and prompt versions

A prompt is a Jinja file, `<name>.md.j2`, in a prompts directory. Shared pieces live in that
directory's `fragments/` and are pulled in with `{% include "fragments/<file>.md.j2" %}`. The
application's directories are searched before the library's `prompt_templates/`, so a file with the
same name replaces the library's. A variable that is not supplied raises an error.

## Add or change a prompt

1. Edit the template.
2. Record its new version, then commit the template and `prompt_versions.json` together:

   ```
   uv run base-harness-prompts record <prompts directory>
   ```

3. A new prompts directory must also be added to the `check` line in `.githooks/pre-commit`.

The version goes up when the template or one of its fragments changes. The pre-commit hook refuses
a commit whose versions are out of date. At run time the trace and the JSONL file carry a label
such as `react_agent_system@v3#abcdef123456`, with `+dirty` when the files differ from the record.

Exact API: `docs/contracts/prompts.md`.
