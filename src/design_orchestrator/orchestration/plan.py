"""Plan contract: an ordered, sequential list of tasks written by an orchestrator (ADR-018).

A plan grants no permission. Parsing checks the structure only; authorization of each task is
done by the engine policy, and ``PlanRunner.check_plan`` previews it without executing anything.

Plan errors reuse ``INVALID_TASK`` (a plan is a container of tasks) so the shared error-code
enumeration, and therefore every contract version, stays unchanged.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..contracts.enums import ErrorCode
from ..contracts.models import ErrorDetail, Task, canonical_json, parse_timestamp
from ..contracts.parsing import ParseOutcome, check_document, parse_task


@dataclass(frozen=True)
class PlanStep:
    step_id: str
    task: Task
    depends_on: tuple[str, ...]
    expected_result: str
    success_criteria: tuple[str, ...]
    requires_approval: bool


@dataclass(frozen=True)
class Plan:
    plan_id: str
    project_id: str
    objective: str
    created_at: datetime
    steps: tuple[PlanStep, ...]
    stop_conditions: tuple[str, ...]
    fingerprint: str

    def step(self, step_id: str) -> PlanStep | None:
        return next((step for step in self.steps if step.step_id == step_id), None)

    def index(self, step_id: str) -> int:
        return next(i for i, step in enumerate(self.steps) if step.step_id == step_id)


def plan_fingerprint(document: Mapping[str, Any]) -> str:
    """SHA-256 of the canonical plan document. Any change to the plan changes it."""
    return hashlib.sha256(canonical_json(document).encode("utf-8")).hexdigest()


def _invalid(message: str, path: str) -> ErrorDetail:
    return ErrorDetail(ErrorCode.INVALID_TASK, message, path)


def parse_plan(document: Any) -> ParseOutcome[Plan]:
    """Validate the plan schema, every task, identifiers, and dependency order."""
    errors = check_document(document, "plan", ErrorCode.INVALID_TASK)
    if errors:
        return ParseOutcome(None, tuple(errors))

    problems: list[ErrorDetail] = []
    if ".." in document["plan_id"]:
        # The plan id names a directory under the evidence root.
        problems.append(_invalid("plan_id must not contain '..'", "/plan_id"))
    steps: list[PlanStep] = []
    seen_steps: set[str] = set()
    seen_tasks: set[str] = set()
    for index, raw in enumerate(document["steps"]):
        path = f"/steps/{index}"
        parsed = parse_task(raw["task"])
        if not parsed.ok:
            problems.extend(
                _invalid(error.message, f"{path}/task{error.path or ''}") for error in parsed.errors
            )
            continue
        task = parsed.value
        assert task is not None
        step_id = raw["step_id"]
        if step_id in seen_steps:
            problems.append(_invalid("duplicate step_id", f"{path}/step_id"))
        if task.task_id in seen_tasks:
            problems.append(_invalid("duplicate task_id in the plan", f"{path}/task/task_id"))
        if task.project_id != document["project_id"]:
            problems.append(_invalid("task project_id differs from the plan project_id", f"{path}/task/project_id"))
        for dep in raw["depends_on"]:
            if dep == step_id:
                problems.append(_invalid("a step cannot depend on itself", f"{path}/depends_on"))
            elif dep not in seen_steps:
                # Only earlier steps may be referenced: cycles and forward edges are impossible.
                problems.append(_invalid("depends_on must reference an earlier step", f"{path}/depends_on"))
        seen_steps.add(step_id)
        seen_tasks.add(task.task_id)
        steps.append(
            PlanStep(
                step_id=step_id,
                task=task,
                depends_on=tuple(raw["depends_on"]),
                expected_result=raw["expected_result"],
                success_criteria=tuple(raw["success_criteria"]),
                requires_approval=raw["requires_approval"],
            )
        )
    try:
        created_at = parse_timestamp(document["created_at"])
    except ValueError:
        problems.append(_invalid("invalid timestamp", "/created_at"))
    if problems:
        return ParseOutcome(None, tuple(problems))
    return ParseOutcome(
        Plan(
            plan_id=document["plan_id"],
            project_id=document["project_id"],
            objective=document["objective"],
            created_at=created_at,
            steps=tuple(steps),
            stop_conditions=tuple(document["stop_conditions"]),
            fingerprint=plan_fingerprint(document),
        ),
        (),
    )
