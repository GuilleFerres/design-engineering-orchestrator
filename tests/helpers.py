"""Shared, deterministic test helpers. No network, no real agents, no files outside tmp.

Imported by tests as ``helpers`` (``tests`` is on ``pythonpath``)."""

from __future__ import annotations

import copy
import itertools
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from design_orchestrator.adapters.mock import MockAdapter
from design_orchestrator.adapters.registry import AdapterRegistry
from design_orchestrator.contracts import Operation, Resource, ResourceRule, Task
from design_orchestrator.contracts.models import EffectiveConfig, format_timestamp
from design_orchestrator.contracts.parsing import parse_task
from design_orchestrator.core.engine import Engine
from design_orchestrator.core.evidence import FileEvidenceStore
from design_orchestrator.security.approvals import InMemoryApprovalProvider

REPO_ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = REPO_ROOT / "examples"
NOW = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
ALL_OPS = frozenset(Operation)


class FakeClock:
    """Wall clock and monotonic clock that only move when told to."""

    def __init__(self, start: datetime = NOW) -> None:
        self.now = start
        self.mono = 1000.0

    def __call__(self) -> datetime:
        return self.now

    def monotonic(self) -> float:
        return self.mono

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.mono += seconds


def task_doc(**overrides: Any) -> dict[str, Any]:
    document: dict[str, Any] = {
        "contract_version": "1.0",
        "task_id": "task-1",
        "project_id": "demo",
        "operation": "READ",
        "objective": "Read the document.",
        "adapter": "mock",
        "resources": [{"type": "document", "id": "doc-1"}],
        "created_at": "2026-12-01T09:00:00Z",
    }
    document.update(overrides)
    return document


def make_task(**overrides: Any) -> Task:
    parsed = parse_task(task_doc(**overrides))
    assert parsed.value is not None, parsed.errors
    return parsed.value


def make_config(**overrides: Any) -> EffectiveConfig:
    values: dict[str, Any] = {
        "project_id": "demo",
        "adapter": "mock",
        "timeout_seconds": 30,
        "allowed_operations": frozenset({Operation.READ, Operation.WRITE, Operation.VERIFY}),
        "widened_operations": frozenset({Operation.WRITE}),
        "resources": (
            ResourceRule("document", "doc-*", frozenset({Operation.READ, Operation.WRITE, Operation.VERIFY})),
            ResourceRule("component", "cmp-1", frozenset({Operation.READ})),
        ),
        "evidence_root": Path("/nonexistent"),
    }
    values.update(overrides)
    return EffectiveConfig(**values)


def approval_doc(task: Task, **overrides: Any) -> dict[str, Any]:
    document = {
        "contract_version": "1.0",
        "approval_id": f"appr-{task.task_id}",
        "task_id": task.task_id,
        "task_fingerprint": task.fingerprint(),
        "project_id": task.project_id,
        "operation": task.operation.value,
        "resources": [resource.to_dict() for resource in task.resources],
        "approved_by": "synthetic-reviewer",
        "approved_at": format_timestamp(NOW - timedelta(minutes=5)),
        "expires_at": format_timestamp(NOW + timedelta(hours=1)),
    }
    document.update(overrides)
    return document


def make_approval(task: Task, **overrides: Any):
    from design_orchestrator.contracts.parsing import parse_approval

    parsed = parse_approval(approval_doc(task, **overrides))
    assert parsed.value is not None, parsed.errors
    return parsed.value


class Harness:
    """Engine wired with a mock adapter, simulated approvals, and file evidence in tmp."""

    def __init__(self, tmp_path: Path, config: EffectiveConfig | None = None, adapter=None, store=None):
        self.clock = FakeClock()
        self.config = config or make_config(evidence_root=tmp_path / "evidence")
        self.adapter = adapter or MockAdapter()
        self.registry = AdapterRegistry()
        self.registry.register(self.adapter)
        self.approvals = InMemoryApprovalProvider()
        self.store = store or FileEvidenceStore(self.config.evidence_root)
        counter = itertools.count(1)
        self.engine = Engine(
            self.config,
            self.registry,
            self.approvals,
            self.store,
            clock=self.clock,
            monotonic=self.clock.monotonic,
            new_run_id=lambda: f"{next(counter):032x}",
        )

    def submit(self, document: Any):
        return self.engine.submit(copy.deepcopy(document))

    def approve(self, document: dict[str, Any], **overrides: Any) -> None:
        self.approvals.add(make_approval(make_task(**document), **overrides))


__all__ = [
    "ALL_OPS",
    "EXAMPLES",
    "NOW",
    "REPO_ROOT",
    "FakeClock",
    "Harness",
    "Resource",
    "approval_doc",
    "make_approval",
    "make_config",
    "make_task",
    "task_doc",
]
