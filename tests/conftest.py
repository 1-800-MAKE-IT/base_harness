"""Shared pytest configuration for the library test suite.

Contract
--------
Holds fixtures shared by every test module under ``tests/``. Fixtures here must be
side-effect free outside ``tmp_path`` and must never contact a real model provider
(the Anthropic API or Amazon Bedrock): model traffic goes to
``base_harness.testing.FakeClaudeServer`` only, inside the root ``conftest.py``
safety net.
Package-specific fixtures live in the conftest of the matching subdirectory.
"""
