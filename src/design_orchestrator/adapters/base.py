"""Provider-independent adapter interface (see ADR-003)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol, runtime_checkable

from ..contracts.enums import ErrorCode
from ..contracts.models import AgentCapabilities, ExecutionContext, Task

# INVALID_RESULT lets an adapter reject executor output it cannot trust (ADR-014).
ADAPTER_ERROR_CODES = frozenset(
    {
        ErrorCode.EXECUTION_FAILED,
        ErrorCode.EXECUTION_TIMEOUT,
        ErrorCode.USAGE_LIMIT,
        ErrorCode.INVALID_RESULT,
    }
)


class AdapterError(Exception):
    """Raised by an adapter when execution fails in a way it can classify."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        if code not in ADAPTER_ERROR_CODES:
            raise ValueError(f"adapters may not raise {code.value}")
        super().__init__(message)
        self.code = code
        self.message = message


@runtime_checkable
class AgentAdapter(Protocol):
    """An executor integration.

    ``execute`` returns a raw ``AdapterResponse`` document. The engine treats it as untrusted
    data and validates it against ``adapter-response.schema.json`` before using it.
    """

    @property
    def adapter_id(self) -> str: ...

    def capabilities(self) -> AgentCapabilities: ...

    def execute(self, task: Task, context: ExecutionContext) -> Mapping[str, Any]: ...
