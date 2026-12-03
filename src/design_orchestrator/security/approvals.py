"""Minimal approval model.

An approval authorizes one exact task: it is bound to the task id, the task fingerprint,
the project, the operation, the affected resources, and an expiry, and it can be used once.

Approvals are looked up through an ``ApprovalProvider``; nothing inside a submitted task can
authorize it. Phase 1 ships only ``InMemoryApprovalProvider``, a simulation without identity,
authentication, or persistence. It is NOT a secure human approval mechanism.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from datetime import datetime
from typing import Protocol

from ..contracts.enums import ErrorCode
from ..contracts.models import Approval, ErrorDetail, Task


class ApprovalProvider(Protocol):
    def find(self, task_id: str) -> Approval | None:
        """Return the approval registered for ``task_id``, if any."""

    def consume(self, approval_id: str) -> bool:
        """Mark an approval as used. Return False if it was already used."""


class InMemoryApprovalProvider:
    """Simulated approvals for tests and the CLI. No identity, no authentication.

    Single use is enforced in memory and, when ``record_use`` is given (the CLI passes a
    file-based ledger), also across processes. ``record_use`` returns False for a reused id.
    """

    def __init__(
        self,
        approvals: Iterable[Approval] = (),
        record_use: Callable[[str], bool] | None = None,
    ) -> None:
        self._by_task: dict[str, Approval] = {}
        self._consumed: set[str] = set()
        self._record_use = record_use
        for approval in approvals:
            self.add(approval)

    def add(self, approval: Approval) -> None:
        if approval.task_id in self._by_task:
            raise ValueError(f"an approval for task {approval.task_id} is already registered")
        self._by_task[approval.task_id] = approval

    def find(self, task_id: str) -> Approval | None:
        return self._by_task.get(task_id)

    def consume(self, approval_id: str) -> bool:
        if approval_id in self._consumed:
            return False
        if self._record_use is not None and not self._record_use(approval_id):
            return False
        self._consumed.add(approval_id)
        return True


def check_approval(approval: Approval, task: Task, now: datetime) -> ErrorDetail | None:
    """Return why ``approval`` does not authorize ``task`` at ``now``, or None if it does."""

    def invalid(reason: str) -> ErrorDetail:
        return ErrorDetail(ErrorCode.INVALID_APPROVAL, f"approval rejected: {reason}")

    if approval.task_id != task.task_id:
        return invalid("it belongs to another task")
    if approval.task_fingerprint != task.fingerprint():
        return invalid("the task changed after it was approved")
    if approval.project_id != task.project_id:
        return invalid("project does not match")
    if approval.operation is not task.operation:
        return invalid("operation does not match")
    if set(approval.resources) != set(task.resources):
        return invalid("resources do not match")
    if approval.expires_at <= approval.approved_at:
        return invalid("expiry is not after approval time")
    if now < approval.approved_at:
        return invalid("approval time is in the future")
    if now >= approval.expires_at:
        return invalid("it has expired")
    return None
