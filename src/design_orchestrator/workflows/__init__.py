"""Design Engineering workflows (ADR-020).

A workflow is a named, versioned, deterministic generator of plans (ADR-018): read, write with
approval, and verify by re-reading. It grants no permission and executes nothing; every task of the
plan it produces is still authorized by the engine. Tool catalogs live in ``workflows.catalogs``.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from .base import Workflow, WorkflowInputError
from .figma import WORKFLOWS

DEFAULT_ADAPTER = "figma-sim"
_BY_ID = {workflow.workflow_id: workflow for workflow in WORKFLOWS}


def list_workflows() -> list[dict[str, Any]]:
    return [_BY_ID[key].describe() for key in sorted(_BY_ID)]


def get_workflow(workflow_id: str) -> Workflow | None:
    return _BY_ID.get(workflow_id)


def build_plan(
    workflow_id: str,
    inputs: Mapping[str, Any],
    *,
    project_id: str,
    now: datetime,
    adapter: str = DEFAULT_ADAPTER,
) -> dict[str, Any]:
    """Plan document for ``workflow_id``. Raises ``WorkflowInputError`` on unknown or bad input."""
    workflow = get_workflow(workflow_id)
    if workflow is None:
        raise WorkflowInputError(f"unknown workflow: {workflow_id}")
    return workflow.build(inputs, project_id=project_id, adapter=adapter, now=now)


__all__ = ["DEFAULT_ADAPTER", "Workflow", "WorkflowInputError", "build_plan", "get_workflow", "list_workflows"]
