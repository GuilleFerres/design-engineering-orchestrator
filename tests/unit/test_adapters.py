"""Adapter interface, registry, and MockAdapter scenarios."""

import pytest
from helpers import make_task

from design_orchestrator.adapters.base import AdapterError, AgentAdapter
from design_orchestrator.adapters.mock import MockAdapter, MockScenario
from design_orchestrator.adapters.registry import AdapterNotFound, AdapterRegistry
from design_orchestrator.contracts import ErrorCode, ExecutionContext, Operation

CONTEXT = ExecutionContext("b" * 32, "demo", "c" * 64, Operation.READ, 30, None)


def test_mock_satisfies_protocol():
    assert isinstance(MockAdapter(), AgentAdapter)


def test_registry_register_get_and_unknown():
    registry = AdapterRegistry()
    adapter = MockAdapter()
    registry.register(adapter)
    assert registry.get("mock") is adapter
    assert registry.ids() == ["mock"]
    with pytest.raises(AdapterNotFound):
        registry.get("unknown")
    with pytest.raises(ValueError):
        registry.register(MockAdapter())


def test_registry_rejects_inconsistent_capabilities():
    class Liar(MockAdapter):
        @property
        def adapter_id(self):
            return "other"

    with pytest.raises(ValueError):
        AdapterRegistry().register(Liar())
    with pytest.raises(ValueError):
        AdapterRegistry().register(MockAdapter(resource_types=["Bad Type"]))


def test_adapter_error_only_accepts_execution_codes():
    with pytest.raises(ValueError):
        AdapterError(ErrorCode.PERMISSION_DENIED, "nope")


def run(scenario=None, operation="READ"):
    parameters = {} if scenario is None else {"mock_scenario": scenario}
    task = make_task(operation=operation, parameters=parameters)
    return MockAdapter().execute(task, CONTEXT)


@pytest.mark.parametrize("operation, key", [("READ", "content"), ("WRITE", "simulated"), ("VERIFY", "checked")])
def test_success_scenarios(operation, key):
    response = run(operation=operation)
    assert response["outcome"] == "SUCCEEDED" and key in response["data"]
    assert response["run_id"] == CONTEXT.run_id
    assert ("verified" in response) == (operation == "VERIFY")


@pytest.mark.parametrize("scenario, code", [("timeout", ErrorCode.EXECUTION_TIMEOUT), ("usage_limit", ErrorCode.USAGE_LIMIT), ("bogus", ErrorCode.EXECUTION_FAILED)])
def test_raising_scenarios(scenario, code):
    with pytest.raises(AdapterError) as info:
        run(scenario)
    assert info.value.code is code


def test_response_scenarios():
    assert run("execution_error")["outcome"] == "FAILED"
    assert run("needs_review")["outcome"] == "NEEDS_REVIEW"
    assert "contract_version" not in run("invalid_result")
    assert run("wrong_task_id")["task_id"] != "task-1"
    assert run("verification_failed", "VERIFY")["verified"] is False


def test_mock_records_calls_and_covers_all_scenarios():
    adapter = MockAdapter()
    adapter.execute(make_task(), CONTEXT)
    assert adapter.calls == [("task-1", CONTEXT.run_id)]
    assert {s.value for s in MockScenario} >= {"success", "execution_error", "timeout", "usage_limit", "invalid_result", "needs_review"}
