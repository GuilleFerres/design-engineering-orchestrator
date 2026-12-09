"""Engine end to end with MockAdapter, simulated approvals, and file evidence in tmp."""

import json
from datetime import timedelta
from pathlib import Path

import pytest
from helpers import Harness, make_approval, make_config, make_task, task_doc

from design_orchestrator.adapters.mock import MockAdapter
from design_orchestrator.contracts import (
    ErrorCode,
    ExecutionStatus,
    Operation,
    ResourceRule,
    TaskState,
    VerificationStatus,
)
from design_orchestrator.core.evidence import EvidenceError, FileEvidenceStore

WRITE = task_doc(task_id="task-w", operation="WRITE", parameters={"title": "New"})
SECRET = "sk-SYNTHETICSECRET0123456789abcdef"


def codes(result):
    return [error.code for error in result.errors]


def evidence_of(result):
    return json.loads(Path(result.evidence_ref).read_text(encoding="utf-8"))


def states(document):
    return [entry["state"] for entry in document["states"]]


# --------------------------------------------------------------------------- happy paths


def test_read_completes_and_records_evidence(harness):
    result = harness.submit(task_doc())
    assert result.status is TaskState.COMPLETED
    assert result.execution_status is ExecutionStatus.SUCCEEDED
    assert result.verification_status is VerificationStatus.NOT_REQUIRED
    assert result.run_id == "0" * 31 + "1"
    assert result.data["content"] == "synthetic content"
    evidence = evidence_of(result)
    assert evidence["authorization"]["decision"] == "ALLOWED"
    assert states(evidence) == ["RECEIVED", "VALIDATING", "AUTHORIZING", "DISPATCHED",
                                "VALIDATING_RESULT", "RECORDING_EVIDENCE", "COMPLETED"]
    assert evidence["result"]["status"] == "COMPLETED"


def test_approved_write_is_dispatched_once_and_left_pending_verification(harness):
    harness.approve(WRITE)
    result = harness.submit(WRITE)
    assert result.status is TaskState.REQUIRES_REVIEW
    assert result.execution_status is ExecutionStatus.SUCCEEDED
    assert result.verification_status is VerificationStatus.PENDING
    assert result.requires_verification is True
    assert codes(result) == [ErrorCode.VERIFICATION_REQUIRED]
    assert len(harness.adapter.calls) == 1
    evidence = evidence_of(result)
    assert evidence["authorization"] == {"decision": "ALLOWED", "requires_approval": True,
                                         "approval_id": "appr-task-w", "widened_operations": ["WRITE"]}
    assert "AWAITING_APPROVAL" in states(evidence)


def test_verify_success_and_failure(harness):
    ok = harness.submit(task_doc(task_id="v1", operation="VERIFY"))
    assert (ok.status, ok.verification_status) == (TaskState.COMPLETED, VerificationStatus.VERIFIED)
    bad = harness.submit(task_doc(task_id="v2", operation="VERIFY", parameters={"mock_scenario": "verification_failed"}))
    assert (bad.status, bad.verification_status) == (TaskState.REQUIRES_REVIEW, VerificationStatus.FAILED)


# --------------------------------------------------------------------------- blocked before dispatch


@pytest.mark.parametrize(
    "document, code",
    [
        (task_doc(resources=[{"type": "document", "id": "secret-plan"}]), ErrorCode.PERMISSION_DENIED),
        (task_doc(operation="DESTRUCTIVE"), ErrorCode.PERMISSION_DENIED),
        (task_doc(project_id="other"), ErrorCode.PERMISSION_DENIED),
        (task_doc(adapter="ghost"), ErrorCode.ADAPTER_NOT_FOUND),
        (WRITE, ErrorCode.APPROVAL_REQUIRED),
    ],
)
def test_blocked_tasks_never_reach_the_adapter(harness, document, code):
    result = harness.submit(document)
    assert result.status is TaskState.BLOCKED
    assert codes(result) == [code]
    assert result.execution_status is ExecutionStatus.NOT_EXECUTED
    assert harness.adapter.calls == []
    evidence = evidence_of(result)
    assert evidence["authorization"]["decision"] == "DENIED"
    assert evidence["result"]["error_codes"] == [code.value]
    assert "DISPATCHED" not in states(evidence)


def test_unsupported_operation_is_blocked(tmp_path):
    config = make_config(
        evidence_root=tmp_path,
        allowed_operations=frozenset(Operation),
        resources=(ResourceRule("document", "doc-*", frozenset(Operation)),),
    )
    harness = Harness(tmp_path, config=config)  # mock supports READ/WRITE/VERIFY only
    document = task_doc(operation="DESTRUCTIVE")
    harness.approve(document)
    result = harness.submit(document)
    assert (result.status, codes(result)) == (TaskState.BLOCKED, [ErrorCode.UNSUPPORTED_OPERATION])
    assert harness.adapter.calls == []


def test_expired_approval_blocks(harness):
    harness.approve(WRITE)
    harness.clock.advance(timedelta(hours=2).total_seconds())
    result = harness.submit(WRITE)
    assert codes(result) == [ErrorCode.INVALID_APPROVAL]
    assert harness.adapter.calls == []


def test_approval_of_modified_task_blocks(harness):
    harness.approve(WRITE)
    tampered = dict(WRITE, parameters={"title": "Something else"})
    result = harness.submit(tampered)
    assert codes(result) == [ErrorCode.INVALID_APPROVAL]
    assert harness.adapter.calls == []


def test_approval_cannot_be_reused(harness):
    harness.approve(WRITE)
    first = harness.submit(WRITE)
    second = harness.submit(WRITE)
    assert first.status is TaskState.REQUIRES_REVIEW
    assert (second.status, codes(second)) == (TaskState.BLOCKED, [ErrorCode.INVALID_APPROVAL])
    assert len(harness.adapter.calls) == 1


def test_approval_for_another_task_does_not_authorize(harness):
    harness.approve(dict(WRITE, task_id="task-other"))
    assert codes(harness.submit(WRITE)) == [ErrorCode.APPROVAL_REQUIRED]


def test_provider_returning_foreign_approval_is_rejected(harness):
    foreign = make_approval(make_task(**dict(WRITE, task_id="task-other")))

    class Confused:
        def find(self, task_id):
            return foreign

        def consume(self, approval_id):
            return True

    harness.engine._approvals = Confused()
    assert codes(harness.submit(WRITE)) == [ErrorCode.INVALID_APPROVAL]
    assert harness.adapter.calls == []


# --------------------------------------------------------------------------- invalid input


@pytest.mark.parametrize(
    "document, code",
    [
        (task_doc(extra="x"), ErrorCode.INVALID_TASK),
        (task_doc(contract_version="9.0"), ErrorCode.UNSUPPORTED_CONTRACT_VERSION),
        (None, ErrorCode.INVALID_TASK),
    ],
)
def test_invalid_tasks_fail_with_evidence(harness, document, code):
    result = harness.submit(document)
    assert result.status is TaskState.FAILED
    assert result.task_id is None
    assert codes(result) == [code]
    evidence = evidence_of(result)
    assert evidence["task_id"] is None and evidence["operation"] is None
    assert states(evidence) == ["RECEIVED", "VALIDATING", "RECORDING_EVIDENCE", "FAILED"]
    assert harness.adapter.calls == []


# --------------------------------------------------------------------------- executor failures


@pytest.mark.parametrize(
    "scenario, code",
    [
        ("execution_error", ErrorCode.EXECUTION_FAILED),
        ("timeout", ErrorCode.EXECUTION_TIMEOUT),
        ("usage_limit", ErrorCode.USAGE_LIMIT),
        ("invalid_result", ErrorCode.INVALID_RESULT),
        ("wrong_task_id", ErrorCode.INVALID_RESULT),
    ],
)
def test_read_failures_are_normalized_and_not_retried(harness, scenario, code):
    result = harness.submit(task_doc(parameters={"mock_scenario": scenario}))
    assert result.status is TaskState.FAILED
    assert result.execution_status is ExecutionStatus.FAILED
    assert code in codes(result)
    assert result.data == {}
    assert len(harness.adapter.calls) == 1


@pytest.mark.parametrize("scenario", ["execution_error", "timeout", "invalid_result"])
def test_failed_write_requires_review_and_verification(harness, scenario):
    document = dict(WRITE, parameters={"mock_scenario": scenario})
    harness.approve(document)
    result = harness.submit(document)
    assert result.status is TaskState.REQUIRES_REVIEW
    assert result.verification_status is VerificationStatus.PENDING
    assert ErrorCode.VERIFICATION_REQUIRED in codes(result)
    assert len(harness.adapter.calls) == 1


def test_needs_review_outcome(harness):
    result = harness.submit(task_doc(parameters={"mock_scenario": "needs_review"}))
    assert result.status is TaskState.REQUIRES_REVIEW
    assert result.execution_status is ExecutionStatus.SUCCEEDED


def test_wrong_run_id_is_an_invalid_result(tmp_path):
    class WrongRun(MockAdapter):
        def execute(self, task, context):
            response = dict(super().execute(task, context))
            response["run_id"] = "f" * 32
            return response

    result = Harness(tmp_path, adapter=WrongRun()).submit(task_doc())
    assert codes(result) == [ErrorCode.INVALID_RESULT]


def test_verify_response_without_verdict_is_invalid(tmp_path):
    class NoVerdict(MockAdapter):
        def execute(self, task, context):
            response = dict(super().execute(task, context))
            response.pop("verified", None)
            return response

    result = Harness(tmp_path, adapter=NoVerdict()).submit(task_doc(operation="VERIFY"))
    assert codes(result) == [ErrorCode.INVALID_RESULT]


def test_unexpected_adapter_exception_is_contained(tmp_path):
    class Broken(MockAdapter):
        def execute(self, task, context):
            raise RuntimeError(f"boom {SECRET}")

    result = Harness(tmp_path, adapter=Broken()).submit(task_doc())
    assert result.status is TaskState.FAILED
    assert codes(result) == [ErrorCode.EXECUTION_FAILED]
    assert SECRET not in json.dumps(result.to_dict())


def test_timeout_overrun_is_detected_after_return(tmp_path):
    class Slow(MockAdapter):
        def __init__(self, clock):
            super().__init__()
            self.clock = clock

        def execute(self, task, context):
            self.clock.advance(context.timeout_seconds + 1)
            return super().execute(task, context)

    harness = Harness(tmp_path)
    slow = Slow(harness.clock)
    harness.registry._adapters["mock"] = slow
    result = harness.submit(task_doc())
    assert codes(result) == [ErrorCode.EXECUTION_TIMEOUT]


def test_task_constraint_can_only_lower_timeout(tmp_path):
    seen = []

    class Spy(MockAdapter):
        def execute(self, task, context):
            seen.append(context.timeout_seconds)
            return super().execute(task, context)

    harness = Harness(tmp_path, adapter=Spy())
    harness.submit(task_doc(task_id="t1", constraints={"timeout_seconds": 5}))
    harness.submit(task_doc(task_id="t2", constraints={"timeout_seconds": 600}))
    assert seen == [5, 30]


# --------------------------------------------------------------------------- evidence & secrets


def test_secrets_in_task_and_adapter_messages_never_reach_evidence(tmp_path):
    class Leaky(MockAdapter):
        def execute(self, task, context):
            response = dict(super().execute(task, context))
            response.update(outcome="FAILED", data={},
                            errors=[{"code": "EXECUTION_FAILED", "message": f"failed with api_key={SECRET}"}])
            return response

    harness = Harness(tmp_path, adapter=Leaky())
    document = task_doc(objective=f"Use token {SECRET}", parameters={"api_key": SECRET},
                        constraints={"rules": [f"password={SECRET}"]})
    result = harness.submit(document)
    assert SECRET not in json.dumps(result.to_dict())
    for path in (tmp_path / "evidence").rglob("*"):
        if path.is_file():
            content = path.read_text(encoding="utf-8")
            assert SECRET not in content, path
            assert "Use token" not in content


def test_events_log_records_each_transition(harness):
    result = harness.submit(task_doc())
    log = harness.config.evidence_root / "demo" / "events.jsonl"
    events = [json.loads(line) for line in log.read_text().splitlines()]
    assert [event["to"] for event in events] == states(evidence_of(result))
    assert {key for event in events for key in event} == {"ts", "run_id", "project_id", "event", "from", "to"}


class FailingStore(FileEvidenceStore):
    def __init__(self, root, fail_on):
        super().__init__(root)
        self.fail_on = fail_on
        self.writes = 0

    def write_run(self, evidence):
        self.writes += 1
        if self.writes in self.fail_on:
            raise EvidenceError("disk full")
        return super().write_run(evidence)


def test_evidence_checkpoint_failure_prevents_dispatch(tmp_path):
    store = FailingStore(tmp_path / "evidence", fail_on={1})
    harness = Harness(tmp_path, store=store)
    result = harness.submit(task_doc())
    assert result.status is TaskState.FAILED
    assert codes(result) == [ErrorCode.EVIDENCE_ERROR]
    assert harness.adapter.calls == []


def test_evidence_failure_after_dispatch_requires_review(tmp_path):
    store = FailingStore(tmp_path / "evidence", fail_on={2})
    harness = Harness(tmp_path, store=store)
    result = harness.submit(task_doc())
    assert result.status is TaskState.REQUIRES_REVIEW
    assert ErrorCode.EVIDENCE_ERROR in codes(result)
    assert result.evidence_ref is None
    assert len(harness.adapter.calls) == 1


def test_unexpected_engine_error_becomes_internal_error(harness, monkeypatch):
    def explode(*args, **kwargs):
        raise KeyError("bug")

    monkeypatch.setattr(harness.engine._policy, "evaluate", explode)
    result = harness.submit(task_doc())
    assert result.status is TaskState.FAILED
    assert codes(result) == [ErrorCode.INTERNAL_ERROR]
    assert harness.adapter.calls == []


# --------------------------------------------------------------------------- verifier regressions


@pytest.mark.parametrize("resource_id", ["doc-x/../secret", "doc-a/./b", "/doc-1", "doc-a//b", ".."])
def test_path_like_resource_ids_with_traversal_are_rejected(tmp_path, resource_id):
    config = make_config(evidence_root=tmp_path, resources=(ResourceRule("document", "*", frozenset({Operation.READ})),))
    harness = Harness(tmp_path, config=config)
    result = harness.submit(task_doc(resources=[{"type": "document", "id": resource_id}]))
    assert result.status is TaskState.FAILED and codes(result) == [ErrorCode.INVALID_TASK]
    assert harness.adapter.calls == []


def test_adapter_data_must_be_json(tmp_path):
    from datetime import datetime

    class NonJson(MockAdapter):
        def execute(self, task, context):
            response = dict(super().execute(task, context))
            response["data"] = {"when": datetime(2026, 1, 1)}
            return response

    result = Harness(tmp_path, adapter=NonJson()).submit(task_doc())
    assert codes(result) == [ErrorCode.INVALID_RESULT]
    json.dumps(result.to_dict())


def test_unrecordable_approval_use_blocks_without_dispatch(harness):
    from design_orchestrator.core.evidence import EvidenceError

    def broken_ledger(approval_id):
        raise EvidenceError("read-only filesystem")

    harness.approvals._record_use = broken_ledger
    harness.approve(WRITE)
    result = harness.submit(WRITE)
    assert (result.status, codes(result)) == (TaskState.BLOCKED, [ErrorCode.EVIDENCE_ERROR])
    assert harness.adapter.calls == []
