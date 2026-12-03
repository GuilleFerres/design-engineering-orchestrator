"""Explicit task state machine.

Every run starts in ``RECEIVED``, always passes through ``RECORDING_EVIDENCE``, and ends in one
terminal state. ``COMPLETED`` is refused for operations that mutate external state, because
their effects are not verified within the same run (see ADR-010).

Limits: state lives in memory for one run. There is no persistence and no resumption.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from ..contracts.enums import Operation, TaskState
from ..contracts.models import StateEntry

S = TaskState

TRANSITIONS: dict[TaskState, frozenset[TaskState]] = {
    S.RECEIVED: frozenset({S.VALIDATING}),
    S.VALIDATING: frozenset({S.AUTHORIZING, S.RECORDING_EVIDENCE}),
    S.AUTHORIZING: frozenset({S.AWAITING_APPROVAL, S.DISPATCHED, S.RECORDING_EVIDENCE}),
    S.AWAITING_APPROVAL: frozenset({S.DISPATCHED, S.RECORDING_EVIDENCE}),
    S.DISPATCHED: frozenset({S.VALIDATING_RESULT, S.RECORDING_EVIDENCE}),
    S.VALIDATING_RESULT: frozenset({S.RECORDING_EVIDENCE}),
    S.RECORDING_EVIDENCE: frozenset({S.COMPLETED, S.FAILED, S.BLOCKED, S.REQUIRES_REVIEW}),
    S.COMPLETED: frozenset(),
    S.FAILED: frozenset(),
    S.BLOCKED: frozenset(),
    S.REQUIRES_REVIEW: frozenset(),
}


class IllegalTransition(Exception):
    """Raised when a transition is not allowed by ``TRANSITIONS`` or by a guard."""


class TaskLifecycle:
    def __init__(
        self,
        clock: Callable[[], datetime],
        on_transition: Callable[[TaskState, TaskState], None] | None = None,
    ) -> None:
        self._clock = clock
        self.on_transition = on_transition
        self.operation: Operation | None = None
        self.history: list[StateEntry] = [StateEntry(S.RECEIVED, clock())]

    @property
    def state(self) -> TaskState:
        return self.history[-1].state

    @property
    def dispatched(self) -> bool:
        return any(entry.state is S.DISPATCHED for entry in self.history)

    def transition(self, target: TaskState) -> None:
        current = self.state
        if target not in TRANSITIONS[current]:
            raise IllegalTransition(f"{current.value} -> {target.value} is not allowed")
        if target is S.COMPLETED:
            if self.operation is None:
                raise IllegalTransition("COMPLETED requires a validated task operation")
            if self.operation.mutates_external_state:
                raise IllegalTransition(
                    f"{self.operation.value} cannot be COMPLETED without verified effects"
                )
        self.history.append(StateEntry(target, self._clock()))
        if self.on_transition is not None:
            self.on_transition(current, target)
