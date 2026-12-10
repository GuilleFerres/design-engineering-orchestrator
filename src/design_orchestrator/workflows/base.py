"""Generic workflow model: a named, versioned, deterministic plan generator (ADR-020).

A workflow validates its inputs and returns a ``plan`` document. It grants no permission, runs
nothing, and keeps no state: the plan goes through ``validate-plan`` and the engine like any other.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..contracts.models import canonical_json, format_timestamp

IMPACTS = ("read", "local_write", "shared_write")
_TASK_VERSION = "1.1"


class WorkflowInputError(ValueError):
    """The workflow is unknown or its inputs are invalid. No plan was produced."""


@dataclass(frozen=True)
class WorkflowInput:
    name: str
    description: str
    required: bool = True
    pattern: str | None = None  # full-match regular expression for string inputs
    scalar: bool = False  # accepts str, int, float or bool instead of a string
    max_length: int = 2000

    def check(self, value: Any) -> Any:
        if self.scalar and isinstance(value, (bool, int, float)):
            if isinstance(value, float) and not math.isfinite(value):
                raise WorkflowInputError(f"input {self.name} must be a finite number")
            return value
        if not isinstance(value, str) or not 1 <= len(value) <= self.max_length:
            kind = "a scalar" if self.scalar else "a string"
            raise WorkflowInputError(f"input {self.name} must be {kind} of 1-{self.max_length} characters")
        if self.pattern is not None and not re.fullmatch(self.pattern, value):
            raise WorkflowInputError(f"input {self.name} has an invalid format")
        return value

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "required": self.required}


@dataclass(frozen=True)
class StepSpec:
    step_id: str
    operation: str
    objective: str
    resources: tuple[dict[str, str], ...]
    tools: tuple[str, ...]
    expected_result: str
    success_criteria: tuple[str, ...]
    depends_on: tuple[str, ...] = ()
    parameters: Mapping[str, Any] | None = None
    expected: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class Workflow:
    workflow_id: str
    version: str
    summary: str
    impact: str
    inputs: tuple[WorkflowInput, ...]
    steps: Callable[[Mapping[str, Any]], list[StepSpec]]
    objective: Callable[[Mapping[str, Any]], str]
    stop_conditions: tuple[str, ...] = ()
    check: Callable[[Mapping[str, Any]], None] | None = None

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.workflow_id,
            "version": self.version,
            "summary": self.summary,
            "impact": self.impact,
            "inputs": [item.to_dict() for item in self.inputs],
        }

    def validate_inputs(self, inputs: Mapping[str, Any]) -> dict[str, Any]:
        known = {item.name: item for item in self.inputs}
        for name in inputs:
            if name not in known:
                raise WorkflowInputError(f"unknown input: {name}")
        values: dict[str, Any] = {}
        for item in self.inputs:
            if item.name not in inputs:
                if item.required:
                    raise WorkflowInputError(f"missing input: {item.name}")
                continue
            values[item.name] = item.check(inputs[item.name])
        if self.check is not None:
            self.check(values)
        return values

    def build(self, inputs: Mapping[str, Any], *, project_id: str, adapter: str, now: datetime) -> dict[str, Any]:
        values = self.validate_inputs(inputs)
        digest = hashlib.sha256(
            canonical_json([self.workflow_id, self.version, project_id, adapter, values]).encode("utf-8")
        ).hexdigest()
        plan_id = f"{self.workflow_id}-{digest[:12]}"
        created_at = format_timestamp(now)
        steps = []
        for spec in self.steps(values):
            task: dict[str, Any] = {
                "contract_version": _TASK_VERSION,
                "task_id": f"{plan_id}-{spec.step_id}",
                "project_id": project_id,
                "operation": spec.operation,
                "objective": spec.objective,
                "adapter": adapter,
                "resources": [dict(r) for r in spec.resources],
                "tools": list(spec.tools),
                "workflow": {"id": self.workflow_id, "version": self.version},
                "created_at": created_at,
            }
            if spec.parameters is not None:
                task["parameters"] = dict(spec.parameters)
            if spec.expected is not None:
                task["expected"] = dict(spec.expected)
            steps.append(
                {
                    "step_id": spec.step_id,
                    "task": task,
                    "depends_on": list(spec.depends_on),
                    "expected_result": spec.expected_result,
                    "success_criteria": list(spec.success_criteria),
                    # Mirrors the engine rule; the engine still decides (ADR-018).
                    "requires_approval": spec.operation in ("WRITE", "DESTRUCTIVE"),
                }
            )
        return {
            "contract_version": "1.0",
            "plan_id": plan_id,
            "project_id": project_id,
            "objective": self.objective(values),
            "created_at": created_at,
            "steps": steps,
            "stop_conditions": list(self.stop_conditions),
        }
