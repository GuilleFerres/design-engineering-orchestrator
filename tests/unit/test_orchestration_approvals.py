"""Approval requests and decisions: binding, expiry, and no self-approval."""

from datetime import timedelta

import pytest
from helpers import NOW
from orchestration_support import parse, plan_doc, step, task

from design_orchestrator.contracts.models import format_timestamp
from design_orchestrator.orchestration import approvals as appr
from design_orchestrator.security.approvals import check_approval

PLAN = parse(plan_doc(step("s1", task("t-write", "WRITE"))))
STEP = PLAN.step("s1")


def request(ttl=900, requested_by="orchestrator"):
    return appr.build_request(PLAN, STEP, requested_by=requested_by, now=NOW, ttl_seconds=ttl)


def test_request_shows_what_a_person_must_see():
    document = request()
    for field in ("objective", "operation", "project_id", "resources", "expected_changes", "risks",
                  "task_fingerprint", "expires_at", "plan_id", "step_id"):
        assert document[field]
    assert document["task_fingerprint"] == STEP.task.fingerprint()
    assert any("simulated" in risk for risk in document["risks"])


def test_request_id_is_bound_to_the_exact_task():
    other = parse(plan_doc(step("s1", task("t-write", "WRITE", objective="Another change."))))
    assert appr.request_id_for(STEP) != appr.request_id_for(other.step("s1"))


def test_accepted_decision_carries_an_approval_the_engine_accepts():
    decision = appr.build_decision(request(), decision=appr.APPROVED, decided_by="Ana", now=NOW)
    approval = appr.approval_from_decision(decision)
    assert approval is not None and approval.approved_by == "Ana"
    assert check_approval(approval, STEP.task, NOW + timedelta(seconds=1)) is None
    assert check_approval(approval, STEP.task, NOW + timedelta(seconds=901)) is not None


def test_rejected_decision_carries_no_approval():
    decision = appr.build_decision(request(), decision=appr.REJECTED, decided_by="Ana", now=NOW)
    assert decision["approval"] is None and appr.approval_from_decision(decision) is None


@pytest.mark.parametrize("name", ["orchestrator", " ORCHESTRATOR "])
def test_the_requester_cannot_decide_its_own_request(name):
    with pytest.raises(appr.ApprovalDecisionError):
        appr.build_decision(request(), decision=appr.APPROVED, decided_by=name, now=NOW)


def test_expired_request_cannot_be_decided():
    with pytest.raises(appr.ApprovalDecisionError):
        appr.build_decision(request(ttl=60), decision=appr.APPROVED, decided_by="Ana", now=NOW + timedelta(seconds=60))


@pytest.mark.parametrize("value", ["maybe", ""])
def test_unknown_decisions_and_empty_names_are_rejected(value):
    with pytest.raises(appr.ApprovalDecisionError):
        appr.build_decision(request(), decision=value or appr.APPROVED, decided_by=value, now=NOW)


def test_tampered_approval_in_a_decision_is_ignored():
    decision = appr.build_decision(request(), decision=appr.APPROVED, decided_by="Ana", now=NOW)
    decision["approval"]["operation"] = "TELEPORT"
    assert appr.approval_from_decision(decision) is None


def test_status():
    assert appr.approval_status(None, None) == appr.NOT_REQUESTED
    assert appr.approval_status(request(), None) == appr.PENDING
    rejected = {"decision": appr.REJECTED}
    assert appr.approval_status(request(), rejected) == appr.REJECTED
    assert format_timestamp(NOW)
