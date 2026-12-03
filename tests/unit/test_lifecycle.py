"""Task state machine: allowed paths, illegal transitions, write completion guard."""

import pytest
from helpers import FakeClock

from design_orchestrator.contracts import Operation, TaskState as S
from design_orchestrator.core.lifecycle import TRANSITIONS, IllegalTransition, TaskLifecycle

HAPPY_PATH = [S.VALIDATING, S.AUTHORIZING, S.AWAITING_APPROVAL, S.DISPATCHED,
              S.VALIDATING_RESULT, S.RECORDING_EVIDENCE]


def test_every_state_has_a_transition_entry():
    assert set(TRANSITIONS) == set(S)
    for state in (S.COMPLETED, S.FAILED, S.BLOCKED, S.REQUIRES_REVIEW):
        assert TRANSITIONS[state] == frozenset()
        assert state.is_terminal


def test_read_can_complete():
    lifecycle = TaskLifecycle(FakeClock())
    lifecycle.operation = Operation.READ
    for state in HAPPY_PATH:
        lifecycle.transition(state)
    lifecycle.transition(S.COMPLETED)
    assert [entry.state for entry in lifecycle.history] == [S.RECEIVED, *HAPPY_PATH, S.COMPLETED]


@pytest.mark.parametrize("operation", [Operation.WRITE, Operation.DESTRUCTIVE])
def test_mutating_operation_cannot_complete_without_verification(operation):
    lifecycle = TaskLifecycle(FakeClock())
    lifecycle.operation = operation
    for state in HAPPY_PATH:
        lifecycle.transition(state)
    with pytest.raises(IllegalTransition):
        lifecycle.transition(S.COMPLETED)
    lifecycle.transition(S.REQUIRES_REVIEW)


@pytest.mark.parametrize(
    "path",
    [
        [S.DISPATCHED],
        [S.COMPLETED],
        [S.VALIDATING, S.DISPATCHED],
        [S.VALIDATING, S.AUTHORIZING, S.VALIDATING_RESULT],
        [S.VALIDATING, S.RECORDING_EVIDENCE, S.FAILED, S.VALIDATING],
        [S.VALIDATING, S.RECORDING_EVIDENCE, S.BLOCKED, S.DISPATCHED],
    ],
)
def test_illegal_transitions_are_refused(path):
    lifecycle = TaskLifecycle(FakeClock())
    *allowed, illegal = path
    for state in allowed:
        lifecycle.transition(state)
    before = list(lifecycle.history)
    with pytest.raises(IllegalTransition):
        lifecycle.transition(illegal)
    assert lifecycle.history == before


def test_listener_sees_each_transition():
    seen = []
    lifecycle = TaskLifecycle(FakeClock(), on_transition=lambda a, b: seen.append((a, b)))
    lifecycle.transition(S.VALIDATING)
    assert seen == [(S.RECEIVED, S.VALIDATING)]


def test_completed_requires_a_known_operation():
    lifecycle = TaskLifecycle(FakeClock())
    for state in HAPPY_PATH:
        lifecycle.transition(state)
    with pytest.raises(IllegalTransition):
        lifecycle.transition(S.COMPLETED)
