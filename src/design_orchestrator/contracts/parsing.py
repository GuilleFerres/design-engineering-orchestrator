"""Version check + schema validation + model construction for incoming documents."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from .enums import ErrorCode
from .models import Approval, ErrorDetail, Task
from .schemas import validate
from .versioning import check_contract_version, minor_of, supported_version

T = TypeVar("T")


@dataclass(frozen=True)
class ParseOutcome(Generic[T]):
    value: T | None
    errors: tuple[ErrorDetail, ...]

    @property
    def ok(self) -> bool:
        return self.value is not None


def check_document(document: Any, schema: str, invalid_code: ErrorCode) -> list[ErrorDetail]:
    """Reject unsupported versions first, then validate the full schema.

    A well-formed but unsupported ``contract_version`` yields ``UNSUPPORTED_CONTRACT_VERSION``
    so the caller knows the document may be valid for another engine version.
    """
    if not isinstance(document, Mapping):
        return [ErrorDetail(invalid_code, "document must be a JSON object", "/")]
    if "contract_version" in document:
        version = check_contract_version(document["contract_version"], schema)
        if version.well_formed and not version.supported:
            return [
                ErrorDetail(
                    ErrorCode.UNSUPPORTED_CONTRACT_VERSION,
                    "unsupported contract_version; this engine supports up to "
                    f"{supported_version(schema)}",
                    "/contract_version",
                )
            ]
    errors = validate(schema, document, code=invalid_code)
    if not errors:
        errors = _newer_fields(document, schema, invalid_code)
    return errors


# Optional top-level fields added in 1.1 (ADR-021). A document that uses one must declare 1.1,
# so an older engine or reader never interprets it partially.
FIELDS_1_1 = {
    "task": ("tools", "expected", "workflow"),
    "adapter-response": ("observed",),
    "evidence": ("trace",),
    "project-config": ("tools",),
}


def _newer_fields(document: Mapping[str, Any], schema: str, code: ErrorCode) -> list[ErrorDetail]:
    if (minor_of(document.get("contract_version")) or 0) >= 1:
        return []
    return [
        ErrorDetail(code, f"field '{name}' requires contract_version 1.1", f"/{name}")
        for name in FIELDS_1_1.get(schema, ())
        if name in document
    ]


def parse_task(document: Any) -> ParseOutcome[Task]:
    errors = check_document(document, "task", ErrorCode.INVALID_TASK)
    if not errors and "expected" in document and document["operation"] != "VERIFY":
        errors = [ErrorDetail(ErrorCode.INVALID_TASK, "'expected' is only allowed in VERIFY tasks", "/expected")]
    if errors:
        return ParseOutcome(None, tuple(errors))
    try:
        return ParseOutcome(Task.from_dict(document), ())
    except ValueError:
        return ParseOutcome(
            None, (ErrorDetail(ErrorCode.INVALID_TASK, "invalid timestamp", "/created_at"),)
        )


def parse_approval(document: Any) -> ParseOutcome[Approval]:
    errors = check_document(document, "approval", ErrorCode.INVALID_APPROVAL)
    if errors:
        return ParseOutcome(None, tuple(errors))
    try:
        return ParseOutcome(Approval.from_dict(document), ())
    except ValueError:
        return ParseOutcome(
            None, (ErrorDetail(ErrorCode.INVALID_APPROVAL, "invalid timestamp", None),)
        )
