"""Assertion-style errors raised by the fake Claude test support.

Contract
--------
``base_harness.testing`` is shipped test support, so its failures are test failures.
Every error defined here subclasses the built-in ``AssertionError``: pytest reports
them as assertion failures, and they can never be mistaken for library ``HarnessError``s.

Public names
------------
- ``FakeClaudeError``: base class for every error raised by ``base_harness.testing``.
- ``ScriptExhaustedError``: a ``ScriptedPolicy`` received more requests than it has
  scripted responses. The server reports it as HTTP 500 and flags it in the journal.
- ``UnmatchedRequestError``: a ``RuleBasedPolicy`` or ``RoutedPolicy`` found no rule,
  route or fallback for a request.
- ``InvalidSimulationError``: a builder, policy or server option was given (or a policy
  returned) something that cannot become a valid simulated response.
- ``EmptyJournalError``: ``RequestJournal.last()`` was called before any request arrived.
- ``ServerNotStartedError``: a ``FakeClaudeServer`` address was read before ``start()``.

Invariants
----------
- The classes carry no extra state: the message passed to the constructor is the
  whole explanation, written to tell the test author what to change.

This module defines no behaviour beyond the classes and imports nothing.
"""


class FakeClaudeError(AssertionError):
    """Base class for every error raised by ``base_harness.testing``."""


class ScriptExhaustedError(FakeClaudeError):
    """A scripted policy ran out of responses before the requests stopped."""


class UnmatchedRequestError(FakeClaudeError):
    """No rule, route or fallback of a policy matched the incoming request."""


class InvalidSimulationError(FakeClaudeError):
    """A simulated response, error or option is malformed."""


class EmptyJournalError(FakeClaudeError):
    """The request journal was asked for its last request while empty."""


class ServerNotStartedError(FakeClaudeError):
    """The fake server was used before it was started."""
