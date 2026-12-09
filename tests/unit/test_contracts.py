"""Task / Approval contracts: validation, versioning, unknown fields, fingerprints."""

import pytest
from helpers import approval_doc, make_task, task_doc

from design_orchestrator.contracts import ErrorCode, Operation
from design_orchestrator.contracts.parsing import parse_approval, parse_task


def codes(outcome):
    return [error.code for error in outcome.errors]


def test_valid_task_parses_into_typed_model():
    outcome = parse_task(task_doc(parameters={"a": 1}, constraints={"timeout_seconds": 5}))
    assert outcome.ok
    task = outcome.value
    assert task.operation is Operation.READ
    assert task.resources[0].id == "doc-1"
    assert task.constraints.timeout_seconds == 5


@pytest.mark.parametrize("missing", ["task_id", "project_id", "operation", "objective", "adapter", "resources", "created_at", "contract_version"])
def test_missing_required_field_is_invalid(missing):
    document = task_doc()
    del document[missing]
    outcome = parse_task(document)
    assert codes(outcome) == [ErrorCode.INVALID_TASK]
    assert missing in outcome.errors[0].message


def test_unknown_field_is_rejected():
    outcome = parse_task(task_doc(surprise=True))
    assert codes(outcome) == [ErrorCode.INVALID_TASK]
    assert "unknown field(s): surprise" in outcome.errors[0].message


def test_embedded_approval_field_is_rejected():
    # An approval inside a task can never authorize it: the field is not part of the contract.
    outcome = parse_task(task_doc(approval={"approved": True}))
    assert codes(outcome) == [ErrorCode.INVALID_TASK]


def test_unknown_nested_field_is_rejected():
    outcome = parse_task(task_doc(resources=[{"type": "document", "id": "doc-1", "url": "x"}]))
    assert codes(outcome) == [ErrorCode.INVALID_TASK]


@pytest.mark.parametrize("version", ["2.0", "1.2", "0.9"])
def test_incompatible_contract_version_is_rejected(version):
    outcome = parse_task(task_doc(contract_version=version))
    assert codes(outcome) == [ErrorCode.UNSUPPORTED_CONTRACT_VERSION]


@pytest.mark.parametrize("version", ["v1", "1", 1.0, None])
def test_malformed_contract_version_is_invalid_task(version):
    assert codes(parse_task(task_doc(contract_version=version))) == [ErrorCode.INVALID_TASK]


@pytest.mark.parametrize(
    "override",
    [
        {"operation": "DELETE"},
        {"resources": []},
        {"resources": [{"type": "Document!", "id": "x"}]},
        {"project_id": "Bad Project"},
        {"created_at": "yesterday"},
        {"created_at": "2026-12-01T09:00:00"},
        {"constraints": {"timeout_seconds": 0}},
        {"constraints": {"retries": 3}},
        {"objective": ""},
    ],
)
def test_invalid_values_are_rejected(override):
    assert codes(parse_task(task_doc(**override))) == [ErrorCode.INVALID_TASK]


def test_non_object_document_is_invalid():
    assert codes(parse_task([1, 2])) == [ErrorCode.INVALID_TASK]
    assert codes(parse_task(None)) == [ErrorCode.INVALID_TASK]


def test_error_messages_never_echo_input_values():
    secret = "sk-THISISASECRETVALUE1234567890"
    outcome = parse_task(task_doc(project_id=secret, operation=secret))
    assert outcome.errors
    assert all(secret not in error.message for error in outcome.errors)


def test_fingerprint_is_stable_and_detects_any_change():
    base = make_task(parameters={"b": 2, "a": 1})
    same = make_task(parameters={"a": 1, "b": 2})
    assert base.fingerprint() == same.fingerprint()
    for change in ({"objective": "Other"}, {"parameters": {"a": 2, "b": 2}}, {"resources": [{"type": "document", "id": "doc-2"}]}):
        assert make_task(**change).fingerprint() != base.fingerprint()


def test_equivalent_timestamps_share_a_fingerprint():
    assert make_task(created_at="2026-12-01T10:00:00+01:00").fingerprint() == make_task().fingerprint()


def test_approval_contract_round_trip():
    task = make_task(operation="WRITE")
    outcome = parse_approval(approval_doc(task))
    assert outcome.ok
    assert outcome.value.to_dict() == approval_doc(task)


def test_approval_with_unknown_field_is_invalid():
    task = make_task(operation="WRITE")
    outcome = parse_approval(approval_doc(task, signature="trust-me"))
    assert codes(outcome) == [ErrorCode.INVALID_APPROVAL]
