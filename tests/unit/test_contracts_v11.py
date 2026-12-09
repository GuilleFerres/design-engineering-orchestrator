"""Per-contract minor versions and the 1.1 fields of task, adapter-response and evidence (ADR-021)."""

import pytest
from helpers import task_doc

from design_orchestrator.contracts import ErrorCode
from design_orchestrator.contracts.parsing import check_document, parse_task
from design_orchestrator.contracts.versioning import check_contract_version, supported_version


def codes(outcome):
    return [error.code for error in outcome.errors]


def test_each_contract_declares_its_own_supported_version():
    assert supported_version("task") == "1.1"
    assert supported_version("adapter-response") == "1.1"
    assert supported_version("evidence") == "1.1"
    assert supported_version("project-config") == "1.1"
    assert supported_version("approval") == "1.0"
    assert supported_version("plan") == "1.0"


def test_minor_version_is_checked_per_contract():
    assert check_contract_version("1.1", "task").supported
    assert not check_contract_version("1.1", "approval").supported
    assert not check_contract_version("1.2", "task").supported


def test_task_1_1_with_new_fields_parses():
    outcome = parse_task(
        task_doc(
            contract_version="1.1",
            operation="VERIFY",
            tools=["read_tool"],
            expected={"document:doc-1": {"text": "hello"}},
            workflow={"id": "wf", "version": "1.0"},
        )
    )
    assert outcome.ok
    task = outcome.value
    assert task.tools == ("read_tool",)
    assert task.expected == {"document:doc-1": {"text": "hello"}}
    assert task.workflow == ("wf", "1.0")
    assert task.to_dict()["tools"] == ["read_tool"]


def test_task_1_0_documents_still_parse_and_serialize_without_new_fields():
    task = parse_task(task_doc()).value
    assert task.tools == () and task.expected is None and task.workflow is None
    assert set(task.to_dict()) == set(task_doc()) | {"parameters", "constraints"}


@pytest.mark.parametrize(
    "field,value",
    [("tools", ["read_tool"]), ("workflow", {"id": "wf", "version": "1.0"})],
)
def test_1_1_fields_in_a_1_0_task_are_rejected(field, value):
    outcome = parse_task(task_doc(**{field: value}))
    assert codes(outcome) == [ErrorCode.INVALID_TASK]
    assert "1.1" in outcome.errors[0].message


def test_expected_is_only_allowed_in_verify_tasks():
    outcome = parse_task(task_doc(contract_version="1.1", operation="WRITE", expected={"k": 1}))
    assert codes(outcome) == [ErrorCode.INVALID_TASK]
    assert outcome.errors[0].path == "/expected"


def test_task_1_2_is_unsupported():
    assert codes(parse_task(task_doc(contract_version="1.2"))) == [ErrorCode.UNSUPPORTED_CONTRACT_VERSION]


def test_adapter_response_observed_requires_1_1():
    base = {
        "task_id": "t",
        "run_id": "0" * 32,
        "outcome": "SUCCEEDED",
        "data": {},
        "errors": [],
        "observed": {"k": 1},
    }
    assert check_document({**base, "contract_version": "1.1"}, "adapter-response", ErrorCode.INVALID_RESULT) == []
    problems = check_document({**base, "contract_version": "1.0"}, "adapter-response", ErrorCode.INVALID_RESULT)
    assert [p.code for p in problems] == [ErrorCode.INVALID_RESULT]


def test_empty_expected_is_rejected():
    outcome = parse_task(task_doc(contract_version="1.1", operation="VERIFY", expected={}))
    assert codes(outcome) == [ErrorCode.INVALID_TASK]
