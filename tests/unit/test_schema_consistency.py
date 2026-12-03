"""JSON Schemas, Python models, and enums must agree."""

from importlib import resources

import pytest
from helpers import make_approval, make_config, make_task

from design_orchestrator.adapters.mock import MockAdapter
from design_orchestrator.contracts import (
    ErrorCode,
    ErrorDetail,
    ExecutionStatus,
    Operation,
    TaskState,
    VerificationStatus,
)
from design_orchestrator.contracts.enums import TERMINAL_STATES
from design_orchestrator.contracts.models import (
    Evidence,
    ExecutionContext,
    StateEntry,
    TaskResult,
)
from design_orchestrator.contracts.schemas import SCHEMA_NAMES, load_schema, validate
from helpers import NOW


def common_def(name):
    return load_schema("common")["$defs"][name]


@pytest.mark.parametrize("name", SCHEMA_NAMES)
def test_every_schema_is_packaged_and_valid(name):
    from jsonschema import Draft202012Validator

    path = resources.files("design_orchestrator").joinpath("schemas", f"{name}.schema.json")
    assert path.is_file()
    Draft202012Validator.check_schema(load_schema(name))
    assert load_schema(name)["$id"] == f"urn:design-orchestrator:schema:{name}"


def test_enums_match_schema_enums():
    assert set(common_def("errorCode")["enum"]) == {code.value for code in ErrorCode}
    assert set(common_def("operation")["enum"]) == {op.value for op in Operation}
    result = load_schema("task-result")["properties"]
    assert set(result["status"]["enum"]) == {state.value for state in TERMINAL_STATES}
    assert set(result["execution_status"]["enum"]) == {s.value for s in ExecutionStatus}
    assert set(result["verification_status"]["enum"]) == {s.value for s in VerificationStatus}
    evidence_states = load_schema("evidence")["properties"]["states"]["items"]["properties"]["state"]["enum"]
    assert set(evidence_states) == {state.value for state in TaskState}


def assert_valid(schema, document):
    assert validate(schema, document, code=ErrorCode.INTERNAL_ERROR) == []


def test_models_serialize_to_schema_valid_documents():
    task = make_task(operation="WRITE", parameters={"k": "v"}, constraints={"timeout_seconds": 5, "rules": ["r"]})
    assert_valid("task", task.to_dict())
    assert_valid("approval", make_approval(task).to_dict())
    assert_valid("agent-capabilities", MockAdapter().capabilities().to_dict())
    context = ExecutionContext("a" * 32, "demo", task.fingerprint(), Operation.WRITE, 30, None)
    assert_valid("execution-context", context.to_dict())
    error = ErrorDetail(ErrorCode.VERIFICATION_REQUIRED, "m", "/x")
    assert_valid("error-detail", error.to_dict())
    result = TaskResult("a" * 32, None, TaskState.FAILED, ExecutionStatus.NOT_EXECUTED,
                        VerificationStatus.NOT_REQUIRED, {}, (error,), 0, None)
    assert_valid("task-result", result.to_dict())
    evidence = Evidence(run_id="a" * 32, project_id="demo", started_at=NOW, states=[StateEntry(TaskState.RECEIVED, NOW)])
    assert_valid("evidence", evidence.to_dict())


def test_effective_config_is_serializable():
    assert make_config().to_dict()["allowed_operations"] == ["READ", "VERIFY", "WRITE"]
