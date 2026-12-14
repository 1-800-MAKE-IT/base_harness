"""Shared pytest configuration for the library test suite.

Contract
--------
Holds fixtures shared by every test module under ``tests/``. Fixtures here must be
side-effect free outside ``tmp_path`` and must never contact real AWS or Bedrock
endpoints: model traffic goes to ``base_harness.testing.FakeBedrockServer`` only.
Package-specific fixtures live in the conftest of the matching subdirectory.
"""
