"""Approval binding: task, fingerprint, project, operation, resources, expiry, single use."""

from datetime import timedelta

import pytest
from helpers import NOW, make_approval, make_task

from design_orchestrator.contracts import ErrorCode
from design_orchestrator.security.approvals import InMemoryApprovalProvider, check_approval

WRITE = make_task(operation="WRITE")


def rejected(approval, task=WRITE, now=NOW):
    problem = check_approval(approval, task, now)
    assert problem is not None and problem.code is ErrorCode.INVALID_APPROVAL
    return problem.message


def test_matching_unexpired_approval_is_accepted():
    assert check_approval(make_approval(WRITE), WRITE, NOW) is None


def test_approval_for_another_task_is_rejected():
    other = make_task(operation="WRITE", task_id="task-2")
    assert "another task" in rejected(make_approval(other))


def test_approval_of_modified_task_is_rejected():
    modified = make_task(operation="WRITE", objective="Something else entirely.")
    assert "changed" in rejected(make_approval(WRITE), modified)


@pytest.mark.parametrize(
    "override",
    [
        {"project_id": "other"},
        {"operation": "DESTRUCTIVE"},
        {"resources": [{"type": "document", "id": "doc-2"}]},
    ],
)
def test_binding_mismatches_are_rejected(override):
    rejected(make_approval(WRITE, **override))


def test_expired_and_not_yet_valid_approvals_are_rejected():
    approval = make_approval(WRITE)
    assert "expired" in rejected(approval, now=approval.expires_at)
    assert "expired" in rejected(approval, now=NOW + timedelta(days=1))
    assert "future" in rejected(approval, now=approval.approved_at - timedelta(seconds=1))


def test_expiry_must_follow_approval_time():
    approval = make_approval(WRITE, expires_at="2026-12-01T09:00:00Z", approved_at="2026-12-01T09:00:00Z")
    assert "expiry" in rejected(approval)


def test_in_memory_provider_is_single_use_and_keyed_by_task():
    approval = make_approval(WRITE)
    provider = InMemoryApprovalProvider([approval])
    assert provider.find("task-1") == approval
    assert provider.find("task-2") is None
    assert provider.consume(approval.approval_id) is True
    assert provider.consume(approval.approval_id) is False
    with pytest.raises(ValueError):
        provider.add(make_approval(WRITE, approval_id="appr-2"))
