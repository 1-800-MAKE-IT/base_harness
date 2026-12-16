"""The library's default Jinja prompt templates, shipped as package data.

Contract
--------
This package holds data only and defines no Python names:
- root prompt templates ``<name>.md.j2`` directly in this directory, each with
  frontmatter (``name`` equal to the file stem, ``description``, ``inputs``);
- fragments in ``fragments/``, pulled in by root templates with ``{% include %}``;
- ``prompt_versions.json``, the version manifest, written only by
  ``base-harness-prompts record``, never by hand (the pre-commit hook and a repository
  test check that it is current).

``base_harness.prompts.default_prompt_directory()`` locates this directory through
``importlib.resources.files``, and ``PromptLibrary`` searches it after the application's
own prompt directories. The templates themselves are written by the agents work package
(``docs/contracts/agents.md``, "Prompt templates shipped in ...").

This package does NOT import anything, and nothing may import names from it.
"""
