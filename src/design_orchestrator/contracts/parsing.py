"""Version check + schema validation + model construction for incoming documents."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

from .enums import ErrorCode
from .models import Approval, ErrorDetail, Task
from .schemas import validate
from .versioning import CONTRACT_VERSION, check_contract_version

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
        version = check_contract_version(document["contract_version"])
        if version.well_formed and not version.supported:
            return [
                ErrorDetail(
                    ErrorCode.UNSUPPORTED_CONTRACT_VERSION,
                    f"unsupported contract_version; this engine supports {CONTRACT_VERSION}",
                    "/contract_version",
                )
            ]
    return validate(schema, document, code=invalid_code)


def parse_task(document: Any) -> ParseOutcome[Task]:
    errors = check_document(document, "task", ErrorCode.INVALID_TASK)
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
