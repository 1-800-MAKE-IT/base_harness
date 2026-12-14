"""Shared pytest configuration for the example graphs test suite.

Contract
--------
Holds fixtures shared by every test module under ``graphs/tests/``. Fixtures here must
be side-effect free outside ``tmp_path`` and must never contact real AWS or Bedrock
endpoints: model traffic goes to ``base_harness.testing.FakeBedrockServer`` only.
"""
