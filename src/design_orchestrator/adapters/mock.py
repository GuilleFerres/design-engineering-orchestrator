"""Deterministic simulated adapter for tests, examples, and the CLI.

It performs no network calls, starts no processes, and modifies nothing: "writes" are
simulated. The scenario is chosen with ``task.parameters["mock_scenario"]``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import Enum
from typing import Any

from ..contracts.enums import ErrorCode, Operation
from ..contracts.models import AgentCapabilities, ExecutionContext, Task
from ..contracts.versioning import CONTRACT_VERSION
from .base import AdapterError

DEFAULT_RESOURCE_TYPES = ("document", "component", "asset")


class MockScenario(str, Enum):
    SUCCESS = "success"
    EXECUTION_ERROR = "execution_error"
    TIMEOUT = "timeout"
    USAGE_LIMIT = "usage_limit"
    INVALID_RESULT = "invalid_result"
    NEEDS_REVIEW = "needs_review"
    WRONG_TASK_ID = "wrong_task_id"
    VERIFICATION_FAILED = "verification_failed"


class MockAdapter:
    def __init__(
        self,
        adapter_id: str = "mock",
        operations: Iterable[Operation] = (Operation.READ, Operation.WRITE, Operation.VERIFY),
        resource_types: Iterable[str] = DEFAULT_RESOURCE_TYPES,
    ) -> None:
        self._adapter_id = adapter_id
        self._capabilities = AgentCapabilities(
            adapter_id=adapter_id,
            operations=frozenset(operations),
            resource_types=frozenset(resource_types),
        )
        self.calls: list[tuple[str, str]] = []

    @property
    def adapter_id(self) -> str:
        return self._adapter_id

    def capabilities(self) -> AgentCapabilities:
        return self._capabilities

    def execute(self, task: Task, context: ExecutionContext) -> Mapping[str, Any]:
        self.calls.append((task.task_id, context.run_id))
        raw = task.parameters.get("mock_scenario", MockScenario.SUCCESS.value)
        try:
            scenario = MockScenario(raw)
        except ValueError:
            raise AdapterError(ErrorCode.EXECUTION_FAILED, "unknown mock scenario") from None

        if scenario is MockScenario.TIMEOUT:
            raise AdapterError(ErrorCode.EXECUTION_TIMEOUT, "simulated timeout")
        if scenario is MockScenario.USAGE_LIMIT:
            raise AdapterError(ErrorCode.USAGE_LIMIT, "simulated usage limit reached")
        if scenario is MockScenario.INVALID_RESULT:
            return {"outcome": "DONE", "unexpected": True}

        response: dict[str, Any] = {
            "contract_version": CONTRACT_VERSION,
            "task_id": task.task_id,
            "run_id": context.run_id,
            "outcome": "SUCCEEDED",
            "data": self._data(task),
            "errors": [],
        }
        if task.operation is Operation.VERIFY:
            response["verified"] = scenario is not MockScenario.VERIFICATION_FAILED
        if scenario is MockScenario.EXECUTION_ERROR:
            response.update(
                outcome="FAILED",
                data={},
                errors=[{"code": "EXECUTION_FAILED", "message": "simulated execution error"}],
            )
        elif scenario is MockScenario.NEEDS_REVIEW:
            response["outcome"] = "NEEDS_REVIEW"
        elif scenario is MockScenario.WRONG_TASK_ID:
            response["task_id"] = task.task_id + "-other"
        return response

    @staticmethod
    def _data(task: Task) -> dict[str, Any]:
        ids = [f"{resource.type}:{resource.id}" for resource in task.resources]
        if task.operation is Operation.READ:
            return {"resources": ids, "content": "synthetic content"}
        if task.operation is Operation.VERIFY:
            return {"checked": ids}
        return {"simulated": True, "changed": ids}
