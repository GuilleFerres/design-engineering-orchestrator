"""Typed models for the engine contracts.

Each model mirrors a JSON Schema in ``design_orchestrator/schemas``. ``from_dict`` constructors
assume the document was already validated against its schema (``contracts.schemas.validate``);
they convert, they do not re-validate.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .enums import (
    AuthorizationDecision,
    ErrorCode,
    ExecutionStatus,
    Operation,
    TaskState,
    VerificationStatus,
)
from .versioning import CONTRACT_VERSION, CONTRACT_VERSION_1_1

if TYPE_CHECKING:
    from ..security.tools import ToolCatalog, ToolPolicy

# --------------------------------------------------------------------------- time helpers


def parse_timestamp(value: str) -> datetime:
    """Parse an RFC 3339 timestamp (with offset) into an aware UTC datetime."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include an offset")
    return parsed.astimezone(timezone.utc)


def format_timestamp(value: datetime) -> str:
    """Format an aware datetime as RFC 3339 in UTC with a ``Z`` suffix."""
    if value.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def canonical_json(document: Any) -> str:
    """Deterministic JSON encoding used for fingerprints."""
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


# --------------------------------------------------------------------------- shared parts


@dataclass(frozen=True)
class Resource:
    """A generic resource affected by a task, e.g. ``{"type": "document", "id": "doc-1"}``."""

    type: str
    id: str

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Resource:
        return cls(type=data["type"], id=data["id"])

    def to_dict(self) -> dict[str, str]:
        return {"type": self.type, "id": self.id}


@dataclass(frozen=True)
class ErrorDetail:
    code: ErrorCode
    message: str
    path: str | None = None

    def to_dict(self) -> dict[str, str]:
        data = {"code": self.code.value, "message": self.message}
        if self.path is not None:
            data["path"] = self.path
        return data


# --------------------------------------------------------------------------- Task


@dataclass(frozen=True)
class TaskConstraints:
    timeout_seconds: int | None = None
    rules: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        if self.timeout_seconds is not None:
            data["timeout_seconds"] = self.timeout_seconds
        if self.rules:
            data["rules"] = list(self.rules)
        return data


@dataclass(frozen=True)
class Task:
    task_id: str
    project_id: str
    operation: Operation
    objective: str
    adapter: str
    resources: tuple[Resource, ...]
    created_at: datetime
    parameters: Mapping[str, Any] = field(default_factory=dict)
    constraints: TaskConstraints = field(default_factory=TaskConstraints)
    # Since 1.1 (ADR-021, ADR-022): absent from 1.0 documents.
    tools: tuple[str, ...] = ()
    expected: Mapping[str, Any] | None = None
    workflow: tuple[str, str] | None = None
    contract_version: str = CONTRACT_VERSION

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Task:
        constraints = data.get("constraints", {})
        workflow = data.get("workflow")
        return cls(
            contract_version=data["contract_version"],
            task_id=data["task_id"],
            project_id=data["project_id"],
            operation=Operation(data["operation"]),
            objective=data["objective"],
            adapter=data["adapter"],
            resources=tuple(Resource.from_dict(item) for item in data["resources"]),
            parameters=json.loads(json.dumps(data.get("parameters", {}))),
            constraints=TaskConstraints(
                timeout_seconds=constraints.get("timeout_seconds"),
                rules=tuple(constraints.get("rules", ())),
            ),
            created_at=parse_timestamp(data["created_at"]),
            tools=tuple(data.get("tools", ())),
            expected=json.loads(json.dumps(data["expected"])) if "expected" in data else None,
            workflow=(workflow["id"], workflow["version"]) if workflow else None,
        )

    def to_dict(self) -> dict[str, Any]:
        document = {
            "contract_version": self.contract_version,
            "task_id": self.task_id,
            "project_id": self.project_id,
            "operation": self.operation.value,
            "objective": self.objective,
            "adapter": self.adapter,
            "resources": [resource.to_dict() for resource in self.resources],
            "parameters": json.loads(json.dumps(self.parameters)),
            "constraints": self.constraints.to_dict(),
            "created_at": format_timestamp(self.created_at),
        }
        # 1.1 fields are written only when set, so 1.0 tasks keep their exact fingerprint.
        if self.tools:
            document["tools"] = list(self.tools)
        if self.expected is not None:
            document["expected"] = json.loads(json.dumps(self.expected))
        if self.workflow is not None:
            document["workflow"] = {"id": self.workflow[0], "version": self.workflow[1]}
        return document

    def fingerprint(self) -> str:
        """SHA-256 of the canonical task content. Any change to the task changes it."""
        return hashlib.sha256(canonical_json(self.to_dict()).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- adapters


@dataclass(frozen=True)
class AgentCapabilities:
    adapter_id: str
    operations: frozenset[Operation]
    resource_types: frozenset[str]
    contract_version: str = CONTRACT_VERSION

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AgentCapabilities:
        return cls(
            contract_version=data["contract_version"],
            adapter_id=data["adapter_id"],
            operations=frozenset(Operation(op) for op in data["operations"]),
            resource_types=frozenset(data["resource_types"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "adapter_id": self.adapter_id,
            "operations": sorted(op.value for op in self.operations),
            "resource_types": sorted(self.resource_types),
        }


@dataclass(frozen=True)
class ExecutionContext:
    """Information the engine hands to an adapter. Adapters must not widen it."""

    run_id: str
    project_id: str
    task_fingerprint: str
    operation: Operation
    timeout_seconds: int
    approval_id: str | None
    contract_version: str = CONTRACT_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "run_id": self.run_id,
            "project_id": self.project_id,
            "task_fingerprint": self.task_fingerprint,
            "operation": self.operation.value,
            "timeout_seconds": self.timeout_seconds,
            "approval_id": self.approval_id,
        }


# --------------------------------------------------------------------------- approvals


@dataclass(frozen=True)
class Approval:
    """Approval bound to one exact task. Simulated in phase 1 (no identity, no authentication)."""

    approval_id: str
    task_id: str
    task_fingerprint: str
    project_id: str
    operation: Operation
    resources: tuple[Resource, ...]
    approved_by: str
    approved_at: datetime
    expires_at: datetime
    contract_version: str = CONTRACT_VERSION

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Approval:
        return cls(
            contract_version=data["contract_version"],
            approval_id=data["approval_id"],
            task_id=data["task_id"],
            task_fingerprint=data["task_fingerprint"],
            project_id=data["project_id"],
            operation=Operation(data["operation"]),
            resources=tuple(Resource.from_dict(item) for item in data["resources"]),
            approved_by=data["approved_by"],
            approved_at=parse_timestamp(data["approved_at"]),
            expires_at=parse_timestamp(data["expires_at"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "approval_id": self.approval_id,
            "task_id": self.task_id,
            "task_fingerprint": self.task_fingerprint,
            "project_id": self.project_id,
            "operation": self.operation.value,
            "resources": [resource.to_dict() for resource in self.resources],
            "approved_by": self.approved_by,
            "approved_at": format_timestamp(self.approved_at),
            "expires_at": format_timestamp(self.expires_at),
        }


# --------------------------------------------------------------------------- results


@dataclass(frozen=True)
class TaskResult:
    run_id: str
    task_id: str | None
    status: TaskState
    execution_status: ExecutionStatus
    verification_status: VerificationStatus
    data: Mapping[str, Any]
    errors: tuple[ErrorDetail, ...]
    duration_ms: int
    evidence_ref: str | None
    contract_version: str = CONTRACT_VERSION

    @property
    def requires_verification(self) -> bool:
        return self.verification_status is VerificationStatus.PENDING

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_version": self.contract_version,
            "task_id": self.task_id,
            "run_id": self.run_id,
            "status": self.status.value,
            "execution_status": self.execution_status.value,
            "verification_status": self.verification_status.value,
            "requires_verification": self.requires_verification,
            "data": dict(self.data),
            "errors": [error.to_dict() for error in self.errors],
            "duration_ms": self.duration_ms,
            "evidence_ref": self.evidence_ref,
        }


# --------------------------------------------------------------------------- evidence


@dataclass(frozen=True)
class StateEntry:
    state: TaskState
    at: datetime

    def to_dict(self) -> dict[str, str]:
        return {"state": self.state.value, "at": format_timestamp(self.at)}


@dataclass
class Evidence:
    """Allowlisted record of one run. Built progressively by the engine.

    Only the fields declared here are ever persisted: objectives, parameters, constraint rules,
    adapter data, and adapter messages are deliberately absent (see ADR-009).
    """

    run_id: str
    project_id: str
    started_at: datetime
    task_id: str | None = None
    task_fingerprint: str | None = None
    operation: Operation | None = None
    adapter: str | None = None
    resources: tuple[Resource, ...] = ()
    finished_at: datetime | None = None
    duration_ms: int | None = None
    states: list[StateEntry] = field(default_factory=list)
    decision: AuthorizationDecision = AuthorizationDecision.NOT_EVALUATED
    requires_approval: bool = False
    approval_id: str | None = None
    widened_operations: frozenset[Operation] = frozenset()
    result_status: TaskState | None = None
    execution_status: ExecutionStatus = ExecutionStatus.NOT_EXECUTED
    verification_status: VerificationStatus = VerificationStatus.NOT_REQUIRED
    errors: list[ErrorDetail] = field(default_factory=list)
    # Since 1.1 (ADR-021): workflow, tools, impact and comparison outcome; never values.
    trace: dict[str, Any] | None = None
    contract_version: str = CONTRACT_VERSION

    def to_dict(self) -> dict[str, Any]:
        result = None
        if self.result_status is not None:
            result = {
                "status": self.result_status.value,
                "execution_status": self.execution_status.value,
                "verification_status": self.verification_status.value,
                "error_codes": [error.code.value for error in self.errors],
            }
        document = {
            "contract_version": self.contract_version if self.trace is None else CONTRACT_VERSION_1_1,
            "run_id": self.run_id,
            "project_id": self.project_id,
            "task_id": self.task_id,
            "task_fingerprint": self.task_fingerprint,
            "operation": self.operation.value if self.operation else None,
            "adapter": self.adapter,
            "resources": [resource.to_dict() for resource in self.resources],
            "started_at": format_timestamp(self.started_at),
            "finished_at": format_timestamp(self.finished_at) if self.finished_at else None,
            "duration_ms": self.duration_ms,
            "states": [entry.to_dict() for entry in self.states],
            "authorization": {
                "decision": self.decision.value,
                "requires_approval": self.requires_approval,
                "approval_id": self.approval_id,
                "widened_operations": sorted(op.value for op in self.widened_operations),
            },
            "result": result,
            "errors": [error.to_dict() for error in self.errors],
        }
        if self.trace is not None:
            document["trace"] = json.loads(json.dumps(self.trace))
        return document


# --------------------------------------------------------------------------- configuration


@dataclass(frozen=True)
class ResourceRule:
    """Authorizes operations on resources of one type whose id matches exactly or by prefix."""

    type: str
    id: str
    operations: frozenset[Operation]

    def matches(self, resource: Resource) -> bool:
        if resource.type != self.type:
            return False
        if self.id.endswith("*"):
            return resource.id.startswith(self.id[:-1])
        return resource.id == self.id

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "id": self.id,
            "operations": sorted(op.value for op in self.operations),
        }


@dataclass(frozen=True)
class ProjectConfig:
    """Per-project configuration as written in the project's TOML file."""

    project_id: str
    adapter: str
    resources: tuple[ResourceRule, ...]
    timeout_seconds: int | None = None
    allowed_operations: frozenset[Operation] | None = None
    widen_operations: frozenset[Operation] = frozenset()
    evidence_root: str | None = None
    # Since 1.1 (ADR-022): the tool catalog the project uses and the subset it allows.
    tool_catalog: str | None = None
    allowed_tools: tuple[str, ...] = ()
    contract_version: str = CONTRACT_VERSION

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ProjectConfig:
        execution = data["execution"]
        policy = data["policy"]
        allowed = policy.get("allowed_operations")
        tools = data.get("tools")
        return cls(
            contract_version=data["contract_version"],
            project_id=data["project_id"],
            adapter=execution["adapter"],
            timeout_seconds=execution.get("timeout_seconds"),
            allowed_operations=None
            if allowed is None
            else frozenset(Operation(op) for op in allowed),
            widen_operations=frozenset(
                Operation(op) for op in policy.get("widen_operations", ())
            ),
            resources=tuple(
                ResourceRule(
                    type=rule["type"],
                    id=rule["id"],
                    operations=frozenset(Operation(op) for op in rule["operations"]),
                )
                for rule in policy["resources"]
            ),
            evidence_root=data.get("evidence", {}).get("root"),
            tool_catalog=tools["catalog"] if tools else None,
            allowed_tools=tuple(tools["allowed"]) if tools else (),
        )


@dataclass(frozen=True)
class GlobalConfig:
    """Global layer: built-in defaults, optionally overridden by a user-level TOML file."""

    timeout_seconds: int
    allowed_operations: frozenset[Operation]
    evidence_root: Path


@dataclass(frozen=True)
class EffectiveConfig:
    """Configuration the engine actually enforces after merging all layers."""

    project_id: str
    adapter: str
    timeout_seconds: int
    allowed_operations: frozenset[Operation]
    widened_operations: frozenset[Operation]
    resources: tuple[ResourceRule, ...]
    evidence_root: Path
    tools: ToolPolicy | None = None
    # Every reviewed catalog the composition root knows: their resource types are denied unless
    # the project configures the catalog that owns them (ADR-022, deny by default).
    known_catalogs: tuple[ToolCatalog, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        document = {
            "project_id": self.project_id,
            "adapter": self.adapter,
            "timeout_seconds": self.timeout_seconds,
            "allowed_operations": sorted(op.value for op in self.allowed_operations),
            "widened_operations": sorted(op.value for op in self.widened_operations),
            "resources": [rule.to_dict() for rule in self.resources],
            "evidence_root": str(self.evidence_root),
        }
        if self.tools is not None:
            document["tools"] = self.tools.to_dict()
        return document
