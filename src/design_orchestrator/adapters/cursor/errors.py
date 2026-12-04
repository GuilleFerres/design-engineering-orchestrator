"""Cursor-specific failure reasons and their mapping to the engine's ``ErrorCode``.

Messages are fixed strings chosen here. Raw executor text (which may contain account data,
dates, or project content) is only *classified*, never copied into a message.
"""

from __future__ import annotations

import re
from enum import Enum

from ...contracts.enums import ErrorCode
from ..base import AdapterError


class CursorFailure(str, Enum):
    NOT_INSTALLED = "not_installed"
    UNAUTHORIZED_EXECUTABLE = "unauthorized_executable"
    AUTHENTICATION_REQUIRED = "authentication_required"
    USAGE_LIMIT = "usage_limit"
    MODEL_UNAVAILABLE = "model_unavailable"
    PERMISSION_DENIED = "permission_denied"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"
    PROCESS_FAILED = "process_failed"
    OUTPUT_LIMIT_EXCEEDED = "output_limit_exceeded"
    INVALID_JSON = "invalid_json"
    INCOMPATIBLE_FORMAT = "incompatible_format"
    INVALID_RESULT = "invalid_result"
    UNSUPPORTED_OPERATION = "unsupported_operation"
    PARAMETER_OVERRIDE_REJECTED = "parameter_override_rejected"
    PROMPT_TOO_LARGE = "prompt_too_large"
    REAL_EXECUTION_BLOCKED = "real_execution_blocked"
    UNKNOWN = "unknown"


_CODES = {
    CursorFailure.USAGE_LIMIT: ErrorCode.USAGE_LIMIT,
    CursorFailure.TIMEOUT: ErrorCode.EXECUTION_TIMEOUT,
    CursorFailure.OUTPUT_LIMIT_EXCEEDED: ErrorCode.INVALID_RESULT,
    CursorFailure.INVALID_JSON: ErrorCode.INVALID_RESULT,
    CursorFailure.INCOMPATIBLE_FORMAT: ErrorCode.INVALID_RESULT,
    CursorFailure.INVALID_RESULT: ErrorCode.INVALID_RESULT,
}

MESSAGES = {
    CursorFailure.NOT_INSTALLED: "Cursor CLI executable not found",
    CursorFailure.UNAUTHORIZED_EXECUTABLE: "executable is not an authorized Cursor CLI executable",
    CursorFailure.AUTHENTICATION_REQUIRED: "Cursor CLI is not authenticated",
    CursorFailure.USAGE_LIMIT: "Cursor usage limit reached; no retry, model change, or on-demand usage was attempted",
    CursorFailure.MODEL_UNAVAILABLE: "requested model is not available",
    CursorFailure.PERMISSION_DENIED: "Cursor CLI reported a permission error",
    CursorFailure.TIMEOUT: "Cursor CLI exceeded the time limit and was terminated",
    CursorFailure.CANCELLED: "Cursor CLI execution was cancelled",
    CursorFailure.PROCESS_FAILED: "Cursor CLI process failed",
    CursorFailure.OUTPUT_LIMIT_EXCEEDED: "Cursor CLI output exceeded the configured limit",
    CursorFailure.INVALID_JSON: "Cursor CLI output is not valid JSON",
    CursorFailure.INCOMPATIBLE_FORMAT: "Cursor CLI output does not match the supported format",
    CursorFailure.INVALID_RESULT: "executor result does not satisfy the response contract",
    CursorFailure.UNSUPPORTED_OPERATION: "operation is not supported by the Cursor adapter",
    CursorFailure.PARAMETER_OVERRIDE_REJECTED: "task parameters may not change the executor invocation",
    CursorFailure.PROMPT_TOO_LARGE: "task content exceeds the maximum instruction size; nothing was executed",
    CursorFailure.REAL_EXECUTION_BLOCKED: "real Cursor CLI execution is blocked in this phase",
    CursorFailure.UNKNOWN: "Cursor CLI failed for an unknown reason",
}

# Order matters: the first match wins. Patterns only classify; matched text is never reported.
_TEXT_RULES: tuple[tuple[CursorFailure, re.Pattern[str]], ...] = (
    (
        CursorFailure.USAGE_LIMIT,
        re.compile(
            r"usage limit|usage-limit|quota (?:exceeded|exhausted|reached)|"
            r"on-demand usage|rate limit exceeded|too many requests|"
            r"\b(?:http|status|status code|error code)\W{0,3}429\b",
            re.I,
        ),
    ),
    (
        CursorFailure.AUTHENTICATION_REQUIRED,
        re.compile(
            r"not (?:logged in|authenticated)|authentication (?:required|failed)|"
            r"(?:please|run)\W+(?:agent |cursor-agent )?login|unauthenticated|"
            r"invalid api key|\b(?:http|status|status code|error code)\W{0,3}401\b",
            re.I,
        ),
    ),
    (
        CursorFailure.MODEL_UNAVAILABLE,
        re.compile(
            r"(?:unknown|invalid|unsupported|unavailable) model|"
            r"\bmodel\b(?![.\w/-])[^\n]{0,80}\b(?:not found|not available|unavailable|not supported|does not exist)",
            re.I,
        ),
    ),
    (
        CursorFailure.PERMISSION_DENIED,
        re.compile(
            r"permission denied|\bEACCES\b|operation not permitted|\bforbidden\b|"
            r"\b(?:http|status|status code|error code)\W{0,3}403\b",
            re.I,
        ),
    ),
)


def classify_text(text: str) -> CursorFailure:
    """Classify executor error text. Unknown text is ``UNKNOWN``, never guessed further."""
    for failure, pattern in _TEXT_RULES:
        if pattern.search(text):
            return failure
    return CursorFailure.UNKNOWN


def error_code(failure: CursorFailure) -> ErrorCode:
    return _CODES.get(failure, ErrorCode.EXECUTION_FAILED)


class CursorError(Exception):
    """Internal, classified failure; converted to ``AdapterError`` at the adapter boundary."""

    def __init__(self, failure: CursorFailure) -> None:
        super().__init__(failure.value)
        self.failure = failure

    def to_adapter_error(self) -> AdapterError:
        return AdapterError(
            error_code(self.failure), f"[cursor.{self.failure.value}] {MESSAGES[self.failure]}"
        )
