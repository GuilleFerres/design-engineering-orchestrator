"""Loading of the packaged JSON Schemas and value-free validation errors.

Schemas ship as package data in ``design_orchestrator/schemas``. References between them use
``urn:design-orchestrator:schema:<name>`` identifiers resolved from a local registry, so
validation never touches the network.

Error messages are built by the engine and never echo input values, because inputs may contain
secrets (see ADR-009).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from functools import cache
from importlib import resources
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from referencing import Registry, Resource

from .enums import ErrorCode
from .models import ErrorDetail

SCHEMA_NAMES = (
    "common",
    "error-detail",
    "task",
    "task-result",
    "agent-capabilities",
    "execution-context",
    "approval",
    "adapter-response",
    "evidence",
    "project-config",
    "global-config",
    "plan",
)

MAX_REPORTED_ERRORS = 20
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def schema_id(name: str) -> str:
    return f"urn:design-orchestrator:schema:{name}"


@cache
def load_schema(name: str) -> dict[str, Any]:
    """Return the packaged schema ``<name>.schema.json``."""
    if name not in SCHEMA_NAMES:
        raise KeyError(f"unknown schema: {name}")
    text = (
        resources.files("design_orchestrator")
        .joinpath("schemas", f"{name}.schema.json")
        .read_text(encoding="utf-8")
    )
    return json.loads(text)


@cache
def _registry() -> Registry:
    return Registry().with_resources(
        (schema_id(name), Resource.from_contents(load_schema(name))) for name in SCHEMA_NAMES
    )


@cache
def _validator(name: str) -> Draft202012Validator:
    schema = load_schema(name)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, registry=_registry())


def validate(name: str, document: Any, *, code: ErrorCode) -> list[ErrorDetail]:
    """Validate ``document`` against schema ``name``; return errors tagged with ``code``."""
    errors = sorted(_validator(name).iter_errors(document), key=_sort_key)
    return [_to_detail(error, code) for error in errors[:MAX_REPORTED_ERRORS]]


def _sort_key(error: ValidationError) -> tuple[str, str]:
    return (_pointer(error), str(error.validator))


def _pointer(error: ValidationError) -> str:
    return "/" + "/".join(str(part) for part in error.absolute_path)


def _to_detail(error: ValidationError, code: ErrorCode) -> ErrorDetail:
    return ErrorDetail(code=code, message=_describe(error), path=_pointer(error))


def _describe(error: ValidationError) -> str:
    """Describe a schema violation without echoing the offending value."""
    kind = error.validator
    if kind == "required":
        missing = [
            name
            for name in error.validator_value
            if isinstance(error.instance, Mapping) and name not in error.instance
        ]
        return "missing required field(s): " + ", ".join(missing)
    if kind == "additionalProperties" and isinstance(error.instance, Mapping):
        known = set(error.schema.get("properties", {}))
        unknown = sorted(_safe_name(key) for key in error.instance if key not in known)
        return "unknown field(s): " + ", ".join(unknown)
    if kind == "type":
        return f"expected type {error.validator_value}"
    if kind == "enum":
        allowed = ", ".join(str(value) for value in error.validator_value)
        return f"value not allowed; expected one of: {allowed}"
    if kind == "pattern":
        return "value does not match the required format"
    if kind == "const":
        return "value not allowed"
    return f"constraint '{kind}' not satisfied"


def _safe_name(key: Any) -> str:
    text = str(key)
    return text if _SAFE_NAME.match(text) else "<invalid field name>"
