"""Assertion-style errors raised by the fake Claude test support.

Contract
--------
``base_harness.testing`` is test tooling, so its failures are test failures. Every error
defined here subclasses the built-in ``AssertionError``: pytest reports them as
assertion failures, and they can never be mistaken for library ``HarnessError``s.

Public names
------------
- ``FakeClaudeError``: the base class for the errors of ``base_harness.testing``.
- ``InvalidSimulationError``: a simulated message or stream frame cannot be encoded
  (an eventstream header too long for the format, a content block type the stream
  encoder cannot stream).

Invariants
----------
- The classes carry no extra state: the message is the whole explanation.
- The policies raise plain ``AssertionError``, not these classes.

This module defines no behaviour beyond the classes and imports nothing.
"""


class FakeClaudeError(AssertionError):
    """Base class for the errors raised by ``base_harness.testing``."""


class InvalidSimulationError(FakeClaudeError):
    """A simulated message or stream frame cannot be encoded."""
