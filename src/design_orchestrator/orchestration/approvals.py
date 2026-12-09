"""Approval requests and human decisions (ADR-018).

A request describes one exact task (bound by its fingerprint) for a person to accept or reject.
A decision is recorded once and never changed. An accepted decision carries a standard
``Approval`` document that the engine checks with the existing binding, expiry, and single-use
rules (``security.approvals.check_approval`` and ``FileApprovalLedger``).

This mechanism is local and SIMULATED: it verifies no identity. The orchestrator's process runs
as the same user and can reach the same files and commands, so it is a demonstration of the
flow, not a security boundary (SECURITY.md).
"""

from __future__ import annotations

import unicodedata
from datetime import datetime, timedelta
from typing import Any

from ..contracts.models import Approval, format_timestamp, parse_timestamp
from ..contracts.parsing import parse_approval
from ..contracts.versioning import CONTRACT_VERSION
from .plan import Plan, PlanStep

REQUEST_SCHEMA = "design-orchestrator.approval-request/v1"
DECISION_SCHEMA = "design-orchestrator.approval-decision/v1"
APPROVED = "approved"
REJECTED = "rejected"
PENDING = "pending"
EXPIRED = "expired"
USED = "used"
NOT_REQUESTED = "not_requested"
MAX_GENERATIONS = 99


class ApprovalDecisionError(Exception):
    """The decision cannot be recorded. Nothing was written."""


# Control, format (zero-width, bidi), surrogate, private-use, and line/paragraph separators.
_UNPRINTABLE = frozenset({"Cc", "Cf", "Cs", "Co", "Zl", "Zp"})
MAX_NAME = 128


def name_problem(name: str) -> str | None:
    """Why ``name`` cannot identify a requester or an approver, or None.

    Names are declared, never verified (SECURITY.md). This only keeps them printable and
    bounded, so they cannot hide characters or disguise themselves as another name.
    """
    stripped = name.strip() if isinstance(name, str) else ""
    if not stripped or len(stripped) > MAX_NAME:
        return f"a name must have 1-{MAX_NAME} characters"
    if any(unicodedata.category(char) in _UNPRINTABLE for char in stripped):
        return "a name must not contain control, invisible, or formatting characters"
    return None


def canonical_name(name: str) -> str:
    """Compatibility-normalized, case-folded name used to compare requester and approver."""
    return unicodedata.normalize("NFKC", name).strip().casefold()


def request_id_for(step: PlanStep, generation: int = 1) -> str:
    """Requests are bound to the exact task: a changed task gets new requests.

    ``generation`` numbers the successive requests for the same task: a new one is created only
    when the previous one expired without a decision, or was approved and the approval expired.
    """
    return f"req-{step.task.fingerprint()[:32]}-{generation:02d}"


def risks_for(step: PlanStep, shared_resources: list[dict[str, str]] | None = None) -> list[str]:
    task = step.task
    risks = [
        f"{task.operation.value} can change external resources; success must be confirmed "
        "with a VERIFY task before it is treated as done.",
        "The engine authorizes the task but is not a sandbox: it cannot see what an executor "
        "does beyond its declared capabilities.",
        "A failed or ambiguous attempt is never retried automatically; it requires review.",
        "This approval is local and simulated: no identity or authentication is verified.",
    ]
    if shared_resources:
        names = ", ".join(f"{item['type']}:{item['id']}" for item in shared_resources)
        risks.insert(
            0,
            f"SHARED RESOURCE: {names} can be used by other resources or files; the change "
            "reaches beyond this one resource.",
        )
    return risks


def build_request(
    plan: Plan,
    step: PlanStep,
    *,
    requested_by: str,
    now: datetime,
    ttl_seconds: int,
    generation: int = 1,
    limits_fingerprint: str | None = None,
    shared_resources: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """``limits_fingerprint`` binds the request to the limits it was made under (its TTL included).

    ``shared_resources`` lists the affected resources whose type the tool catalog marks as shared
    (ADR-022); they are shown to the person as a separate field and as the first risk.
    """
    task = step.task
    shared = list(shared_resources or [])
    return {
        "schema": REQUEST_SCHEMA,
        "request_id": request_id_for(step, generation),
        "project_id": task.project_id,
        "plan_id": plan.plan_id,
        "plan_fingerprint": plan.fingerprint,
        "step_id": step.step_id,
        "task_id": task.task_id,
        "task_fingerprint": task.fingerprint(),
        "objective": task.objective,
        "operation": task.operation.value,
        "adapter": task.adapter,
        "resources": [resource.to_dict() for resource in task.resources],
        "expected_changes": step.expected_result,
        "shared_resources": shared,
        "risks": risks_for(step, shared),
        "requested_by": requested_by,
        "requested_at": format_timestamp(now),
        "expires_at": format_timestamp(now + timedelta(seconds=ttl_seconds)),
        "approval_ttl_seconds": ttl_seconds,
        "limits_fingerprint": limits_fingerprint,
    }


def confirmation_code(request: dict[str, Any]) -> str:
    """What the person must type to confirm: the first 12 characters of the task fingerprint."""
    return str(request["task_fingerprint"])[:12]


def build_decision(
    request: dict[str, Any], *, decision: str, decided_by: str, now: datetime
) -> dict[str, Any]:
    """Return the decision record, or raise ``ApprovalDecisionError`` (self-approval, expiry)."""
    if decision not in (APPROVED, REJECTED):
        raise ApprovalDecisionError("decision must be 'approved' or 'rejected'")
    problem = name_problem(decided_by)
    if problem:
        raise ApprovalDecisionError(f"the person deciding must give a valid name: {problem}")
    name = decided_by.strip()
    if canonical_name(name) == canonical_name(str(request["requested_by"])):
        raise ApprovalDecisionError("the requester cannot decide its own request")
    if now >= parse_timestamp(request["expires_at"]):
        raise ApprovalDecisionError("the request has expired; ask for a new one")
    record: dict[str, Any] = {
        "schema": DECISION_SCHEMA,
        "request_id": request["request_id"],
        "decision": decision,
        "decided_by": name,
        "decided_at": format_timestamp(now),
        "approval": None,
    }
    if decision == APPROVED:
        approval = {
            "contract_version": CONTRACT_VERSION,
            "approval_id": f"appr-{str(request['task_fingerprint'])[:32]}",
            "task_id": request["task_id"],
            "task_fingerprint": request["task_fingerprint"],
            "project_id": request["project_id"],
            "operation": request["operation"],
            "resources": request["resources"],
            "approved_by": name,
            "approved_at": format_timestamp(now),
            "expires_at": format_timestamp(now + timedelta(seconds=int(request["approval_ttl_seconds"]))),
        }
        if not parse_approval(approval).ok:
            raise ApprovalDecisionError("the request cannot produce a valid approval")
        record["approval"] = approval
    return record


def decision_problem(request: dict[str, Any], decision: dict[str, Any]) -> str | None:
    """Why a recorded decision is inconsistent with its request, or None if it is consistent.

    Re-applies, when the decision is read, every rule ``build_decision`` applied when it was
    written, so a decision file written by hand that breaks one is never used. Defense in depth
    only: whoever can write the file can also write a consistent one (SECURITY.md).
    """
    decided_by = decision.get("decided_by")
    if not isinstance(decided_by, str) or name_problem(decided_by):
        return "the decision has no valid decided_by"
    decided_by = decided_by.strip()
    if canonical_name(decided_by) == canonical_name(str(request["requested_by"])):
        return "the decision was made by the requester"
    try:
        decided_at = parse_timestamp(decision["decided_at"])
        if not parse_timestamp(request["requested_at"]) <= decided_at < parse_timestamp(request["expires_at"]):
            return "the decision was not recorded while the request was open"
    except (KeyError, TypeError, ValueError):
        return "the decision has no valid decided_at"
    if decision.get("decision") != APPROVED:
        return None
    approval = decision.get("approval") or {}
    expected = {
        "contract_version": CONTRACT_VERSION,
        "approval_id": f"appr-{str(request['task_fingerprint'])[:32]}",
        "task_id": request["task_id"],
        "task_fingerprint": request["task_fingerprint"],
        "project_id": request["project_id"],
        "operation": request["operation"],
        "resources": request["resources"],
        "approved_by": decided_by,
    }
    for key, value in expected.items():
        if approval.get(key) != value:
            return f"the approval does not match its request ({key})"
    try:
        approved_at = parse_timestamp(approval["approved_at"])
        expires_at = parse_timestamp(approval["expires_at"])
    except (KeyError, TypeError, ValueError):
        return "the approval has no valid lifetime"
    if approved_at != decided_at:
        return "the approval was not issued when the decision was recorded"
    if expires_at != approved_at + timedelta(seconds=int(request["approval_ttl_seconds"])):
        return "the approval lifetime does not match the request"
    return None


def approval_from_decision(decision: dict[str, Any] | None) -> Approval | None:
    """The ``Approval`` in an accepted decision, or None. The engine re-checks everything."""
    if not decision or decision.get("decision") != APPROVED:
        return None
    parsed = parse_approval(decision.get("approval"))
    return parsed.value if parsed.ok else None


def approval_status(
    request: dict[str, Any] | None, decision: dict[str, Any] | None, now: datetime | None = None
) -> str:
    """``expired``: undecided after its deadline, or approved but the approval lapsed unused."""
    if request is None:
        return NOT_REQUESTED
    if decision is None:
        if now is not None and now >= parse_timestamp(request["expires_at"]):
            return EXPIRED
        return PENDING
    if decision.get("decision") != APPROVED:
        return REJECTED
    approval = decision.get("approval") or {}
    if now is not None and "expires_at" in approval and now >= parse_timestamp(approval["expires_at"]):
        return EXPIRED
    return APPROVED
