"""JSON contracts between the orchestrator, the engine, and adapters.

Every contract has a JSON Schema in ``design_orchestrator/schemas`` and a typed model here.
See ``docs/architecture/contracts.md``.
"""

from .enums import (
    AdapterOutcome,
    AuthorizationDecision,
    ErrorCode,
    ExecutionStatus,
    Operation,
    TaskState,
    VerificationStatus,
)
from .models import (
    AgentCapabilities,
    Approval,
    EffectiveConfig,
    ErrorDetail,
    Evidence,
    ExecutionContext,
    GlobalConfig,
    ProjectConfig,
    Resource,
    ResourceRule,
    StateEntry,
    Task,
    TaskConstraints,
    TaskResult,
    format_timestamp,
    parse_timestamp,
)
from .versioning import CONTRACT_VERSION, check_contract_version

__all__ = [
    "CONTRACT_VERSION",
    "AdapterOutcome",
    "AgentCapabilities",
    "Approval",
    "AuthorizationDecision",
    "EffectiveConfig",
    "ErrorCode",
    "ErrorDetail",
    "Evidence",
    "ExecutionContext",
    "ExecutionStatus",
    "GlobalConfig",
    "Operation",
    "ProjectConfig",
    "Resource",
    "ResourceRule",
    "StateEntry",
    "Task",
    "TaskConstraints",
    "TaskResult",
    "TaskState",
    "VerificationStatus",
    "check_contract_version",
    "format_timestamp",
    "parse_timestamp",
]
