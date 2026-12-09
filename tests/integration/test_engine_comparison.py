"""Verification by comparison and value-free trace in evidence (ADR-021)."""

import hashlib
import json
from pathlib import Path

import pytest
from helpers import Harness, make_config, task_doc

from design_orchestrator.adapters.mock import MockAdapter
from design_orchestrator.contracts import ErrorCode, ExecutionStatus, TaskState, VerificationStatus
from design_orchestrator.contracts.models import canonical_json
from design_orchestrator.contracts.schemas import validate

EXPECTED = {"document:doc-1": {"text": "hello"}}


class ObservingAdapter(MockAdapter):
    """Mock that re-reads ``observed`` and always claims ``verified: true``."""

    def __init__(self, observed, *, verified=True, version="1.1"):
        super().__init__()
        self.observed = observed
        self.verified = verified
        self.version = version

    def execute(self, task, context):
        response = dict(super().execute(task, context))
        response["contract_version"] = self.version
        response["verified"] = self.verified
        if self.observed is not None:
            response["observed"] = self.observed
        return response


def verify_doc(**overrides):
    values = dict(contract_version="1.1", task_id="v1", operation="VERIFY", expected=EXPECTED,
                  workflow={"id": "wf-demo", "version": "1.0"})
    values.update(overrides)
    return task_doc(**values)


def run(tmp_path, adapter, document=None):
    harness = Harness(tmp_path, make_config(evidence_root=tmp_path / "evidence"), adapter=adapter)
    result = harness.submit(document or verify_doc())
    evidence = json.loads(Path(result.evidence_ref).read_text(encoding="utf-8"))
    return result, evidence


def codes(result):
    return [error.code for error in result.errors]


def test_matching_observation_completes(tmp_path):
    result, evidence = run(tmp_path, ObservingAdapter({"document:doc-1": {"text": "hello", "extra": 1}}))
    assert (result.status, result.verification_status) == (TaskState.COMPLETED, VerificationStatus.VERIFIED)
    assert evidence["contract_version"] == "1.1"
    assert evidence["trace"]["comparison"] == "MATCHED"


def test_mismatch_requires_review_even_if_executor_claims_verified(tmp_path):
    adapter = ObservingAdapter({"document:doc-1": {"text": "hullo"}})
    result, evidence = run(tmp_path, adapter)
    assert result.status is TaskState.REQUIRES_REVIEW
    assert result.verification_status is VerificationStatus.FAILED
    assert result.execution_status is ExecutionStatus.SUCCEEDED
    assert codes(result) == [ErrorCode.VERIFICATION_REQUIRED]
    assert "does not match" in result.errors[0].message
    assert evidence["trace"]["comparison"] == "MISMATCHED"
    assert len(adapter.calls) == 1  # no retry


def test_missing_key_is_a_mismatch(tmp_path):
    result, _ = run(tmp_path, ObservingAdapter({"document:doc-1": {}}))
    assert result.verification_status is VerificationStatus.FAILED


def test_match_does_not_override_a_negative_verified(tmp_path):
    result, evidence = run(tmp_path, ObservingAdapter(EXPECTED, verified=False))
    assert (result.status, result.verification_status) == (TaskState.REQUIRES_REVIEW, VerificationStatus.FAILED)
    assert evidence["trace"]["comparison"] == "MATCHED"


def test_expected_without_observed_is_an_invalid_result(tmp_path):
    result, evidence = run(tmp_path, ObservingAdapter(None))
    assert result.status is TaskState.FAILED
    assert codes(result) == [ErrorCode.INVALID_RESULT]
    assert evidence["trace"]["comparison"] == "NOT_APPLICABLE"


def test_observed_in_a_1_0_response_is_an_invalid_result(tmp_path):
    result, _ = run(tmp_path, ObservingAdapter(EXPECTED, version="1.0"))
    assert codes(result) == [ErrorCode.INVALID_RESULT]


def test_evidence_trace_has_fingerprints_not_values(tmp_path):
    _, evidence = run(tmp_path, ObservingAdapter({"document:doc-1": {"text": "hello"}}))
    trace = evidence["trace"]
    assert trace == {
        "workflow": {"id": "wf-demo", "version": "1.0"},
        "tool_catalog": None,
        "tools": [],
        "impact": "read",
        "comparison": "MATCHED",
        "expected_fingerprint": hashlib.sha256(canonical_json(EXPECTED).encode()).hexdigest(),
    }
    text = json.dumps(evidence)
    assert "hello" not in text
    assert validate("evidence", evidence, code=ErrorCode.INTERNAL_ERROR) == []


@pytest.mark.parametrize("document", [task_doc(), task_doc(operation="VERIFY", task_id="v0")])
def test_1_0_tasks_keep_1_0_evidence_without_trace(tmp_path, document):
    result, evidence = run(tmp_path, MockAdapter(), document)
    assert evidence["contract_version"] == "1.0" and "trace" not in evidence
    assert result.status is TaskState.COMPLETED


def test_mismatch_with_a_negative_verified_adds_no_notice(tmp_path):
    # ADR-021: the notice explains a claim of 'verified: true' that the comparison contradicts.
    result, evidence = run(tmp_path, ObservingAdapter({"document:doc-1": {"text": "hullo"}}, verified=False))
    assert (result.status, result.verification_status) == (TaskState.REQUIRES_REVIEW, VerificationStatus.FAILED)
    assert codes(result) == []
    assert evidence["trace"]["comparison"] == "MISMATCHED"
