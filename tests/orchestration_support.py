"""Test support for orchestration: plans built in memory, a fake interactive terminal.

Nothing here starts Claude, Cursor, a model, or a network connection.
"""

from __future__ import annotations

import copy
import io
import itertools
import json
from pathlib import Path
from typing import Any

from helpers import EXAMPLES, FakeClock, make_config

from design_orchestrator.adapters.mock import MockAdapter
from design_orchestrator.adapters.registry import AdapterRegistry
from design_orchestrator.orchestration import PlanRunner, default_limits, parse_plan
from design_orchestrator.orchestration.limits import OrchestrationLimits

PLANS = EXAMPLES / "orchestration" / "plans"
DOCS_CONFIG = EXAMPLES / "projects" / "demo-docs" / "design-orchestrator.toml"
DOCS_LIMITS = EXAMPLES / "projects" / "demo-docs" / "orchestration.toml"


class TTYInput(io.StringIO):
    """stdin that claims to be an interactive terminal (simulates a person typing)."""

    def isatty(self) -> bool:
        return True


def load_plan_doc(name: str) -> dict[str, Any]:
    return json.loads((PLANS / f"{name}.json").read_text(encoding="utf-8"))


def task(task_id: str, operation: str = "READ", resources=("doc-1",), **extra: Any) -> dict[str, Any]:
    document = {
        "contract_version": "1.0",
        "task_id": task_id,
        "project_id": "demo",
        "operation": operation,
        "objective": f"Synthetic {operation.lower()} task.",
        "adapter": "mock",
        "resources": [{"type": "document", "id": rid} for rid in resources],
        "created_at": "2026-12-01T09:00:00Z",
    }
    document.update(extra)
    return document


def step(step_id: str, task_doc: dict[str, Any], depends_on=(), requires_approval: bool | None = None) -> dict[str, Any]:
    if requires_approval is None:
        requires_approval = task_doc["operation"] in ("WRITE", "DESTRUCTIVE")
    return {
        "step_id": step_id,
        "task": task_doc,
        "depends_on": list(depends_on),
        "expected_result": "Synthetic expected result.",
        "success_criteria": ["The run is COMPLETED."],
        "requires_approval": requires_approval,
    }


def plan_doc(*steps: dict[str, Any], plan_id: str = "plan-1", **extra: Any) -> dict[str, Any]:
    document = {
        "contract_version": "1.0",
        "plan_id": plan_id,
        "project_id": "demo",
        "objective": "Synthetic plan.",
        "created_at": "2026-12-01T09:00:00Z",
        "steps": list(steps),
        "stop_conditions": [],
    }
    document.update(extra)
    return document


def parse(document: dict[str, Any]):
    parsed = parse_plan(copy.deepcopy(document))
    assert parsed.ok, parsed.errors
    return parsed.value


class RunnerHarness:
    """PlanRunner over the mock adapter, file evidence in tmp, and a fake clock."""

    def __init__(self, tmp_path: Path, limits: OrchestrationLimits | None = None, adapter=None, config=None):
        self.clock = FakeClock()
        self.config = config or make_config(evidence_root=tmp_path / "evidence")
        self.adapter = adapter or MockAdapter()
        self.registry = AdapterRegistry()
        self.registry.register(self.adapter)
        self.limits = limits or default_limits(self.config)
        counter = itertools.count(1)
        self.runner = PlanRunner(
            self.config,
            self.registry,
            self.limits,
            clock=self.clock,
            monotonic=self.clock.monotonic,
            new_run_id=lambda: f"{next(counter):032x}",
        )
