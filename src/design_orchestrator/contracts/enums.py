"""Enumerations shared by every contract."""

from __future__ import annotations

from enum import Enum


class Operation(str, Enum):
    """Operation classes a task can request. Permissions are granted per class."""

    READ = "READ"
    WRITE = "WRITE"
    VERIFY = "VERIFY"
    DESTRUCTIVE = "DESTRUCTIVE"

    @property
    def mutates_external_state(self) -> bool:
        """True when the operation can change external resources (needs approval and verification)."""
        return self in (Operation.WRITE, Operation.DESTRUCTIVE)


class ErrorCode(str, Enum):
    """Normalized error codes. ``VERIFICATION_REQUIRED`` is a notice, not a failure."""

    INVALID_TASK = "INVALID_TASK"
    INVALID_CONFIG = "INVALID_CONFIG"
    UNSUPPORTED_CONTRACT_VERSION = "UNSUPPORTED_CONTRACT_VERSION"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    INVALID_APPROVAL = "INVALID_APPROVAL"
    ADAPTER_NOT_FOUND = "ADAPTER_NOT_FOUND"
    UNSUPPORTED_OPERATION = "UNSUPPORTED_OPERATION"
    EXECUTION_FAILED = "EXECUTION_FAILED"
    EXECUTION_TIMEOUT = "EXECUTION_TIMEOUT"
    USAGE_LIMIT = "USAGE_LIMIT"
    INVALID_RESULT = "INVALID_RESULT"
    VERIFICATION_REQUIRED = "VERIFICATION_REQUIRED"
    EVIDENCE_ERROR = "EVIDENCE_ERROR"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class TaskState(str, Enum):
    """Lifecycle states of one task run (see ``core.lifecycle`` for transitions)."""

    RECEIVED = "RECEIVED"
    VALIDATING = "VALIDATING"
    AUTHORIZING = "AUTHORIZING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    DISPATCHED = "DISPATCHED"
    VALIDATING_RESULT = "VALIDATING_RESULT"
    RECORDING_EVIDENCE = "RECORDING_EVIDENCE"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    REQUIRES_REVIEW = "REQUIRES_REVIEW"

    @property
    def is_terminal(self) -> bool:
        return self in TERMINAL_STATES


TERMINAL_STATES = frozenset(
    {TaskState.COMPLETED, TaskState.FAILED, TaskState.BLOCKED, TaskState.REQUIRES_REVIEW}
)


class ExecutionStatus(str, Enum):
    """Whether the adapter ran the task successfully (says nothing about external effects)."""

    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    NOT_EXECUTED = "NOT_EXECUTED"


class VerificationStatus(str, Enum):
    """Whether the external effects of the task are confirmed."""

    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"


class AdapterOutcome(str, Enum):
    """Outcome an adapter reports. Untrusted until validated by the engine."""

    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class AuthorizationDecision(str, Enum):
    ALLOWED = "ALLOWED"
    DENIED = "DENIED"
    NOT_EVALUATED = "NOT_EVALUATED"
