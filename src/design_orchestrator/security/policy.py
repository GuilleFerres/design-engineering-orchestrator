"""Deterministic, deny-by-default authorization of tasks before dispatch.

The policy engine decides from the effective configuration and the adapter's declared
capabilities only. It is not a sandbox: it cannot stop an external executor from exceeding
its instructions once a task is dispatched (see SECURITY.md and ADR-010).
"""

from __future__ import annotations

from dataclasses import dataclass

from ..contracts.enums import ErrorCode
from ..contracts.models import AgentCapabilities, EffectiveConfig, ErrorDetail, Task
from .tools import evaluate_tools


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    requires_approval: bool
    errors: tuple[ErrorDetail, ...] = ()


class PolicyEngine:
    def __init__(self, config: EffectiveConfig) -> None:
        self._config = config

    def evaluate(self, task: Task, capabilities: AgentCapabilities) -> PolicyDecision:
        """Return the first denial found, or an allow decision.

        Checks, in order: project, adapter, operation permission, adapter capabilities,
        authorized resources, and the tool rules of the configured catalog (ADR-022). WRITE and
        DESTRUCTIVE always require an approval.
        """
        config = self._config
        requires_approval = task.operation.mutates_external_state

        def deny(code: ErrorCode, message: str, path: str) -> PolicyDecision:
            return PolicyDecision(False, requires_approval, (ErrorDetail(code, message, path),))

        if task.project_id != config.project_id:
            return deny(
                ErrorCode.PERMISSION_DENIED,
                "task project_id does not match the configured project",
                "/project_id",
            )
        if task.adapter != config.adapter:
            return deny(
                ErrorCode.PERMISSION_DENIED,
                "task adapter is not the adapter configured for this project",
                "/adapter",
            )
        if task.operation not in config.allowed_operations:
            return deny(
                ErrorCode.PERMISSION_DENIED,
                f"operation {task.operation.value} is not allowed for this project",
                "/operation",
            )
        if task.operation not in capabilities.operations:
            return deny(
                ErrorCode.UNSUPPORTED_OPERATION,
                f"adapter does not support operation {task.operation.value}",
                "/operation",
            )
        for index, resource in enumerate(task.resources):
            if resource.type not in capabilities.resource_types:
                return deny(
                    ErrorCode.UNSUPPORTED_OPERATION,
                    f"adapter does not support resource type {resource.type}",
                    f"/resources/{index}/type",
                )
            if not any(
                rule.matches(resource) and task.operation in rule.operations
                for rule in config.resources
            ):
                return deny(
                    ErrorCode.PERMISSION_DENIED,
                    f"resource {resource.type}:{resource.id} is not authorized for "
                    f"{task.operation.value}",
                    f"/resources/{index}",
                )
        problem = evaluate_tools(task, config.tools, config.known_catalogs)
        if problem is not None:
            return PolicyDecision(False, requires_approval, (problem,))
        return PolicyDecision(True, requires_approval)
