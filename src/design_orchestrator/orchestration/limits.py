"""Orchestration limits: a separate TOML file, ``orchestration.toml`` (ADR-018).

Limits can only narrow what the project configuration allows; they never widen it.
DESTRUCTIVE is always refused for orchestrated plans in this phase. Without a limits file, the
documented built-in defaults apply.

Example::

    config_version = "1.0"
    project_id = "demo-docs"

    [limits]
    max_tasks = 5
    max_steps = 10
    max_duration_seconds = 900
    allowed_operations = ["READ", "WRITE", "VERIFY"]
    resources = [{ type = "document", id = "doc-*" }]

    [approvals]
    ttl_seconds = 900
"""

from __future__ import annotations

import hashlib
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..contracts.enums import ErrorCode, Operation
from ..contracts.models import EffectiveConfig, ErrorDetail, Resource, ResourceRule, canonical_json

LIMITS_CONFIG_VERSION = "1.0"
DEFAULT_MAX_TASKS = 10
DEFAULT_MAX_STEPS = 20
DEFAULT_MAX_DURATION_SECONDS = 1800
DEFAULT_APPROVAL_TTL_SECONDS = 900
HARD_MAX_TASKS = 50
HARD_MAX_STEPS = 200
HARD_MAX_DURATION_SECONDS = 24 * 3600
HARD_MAX_APPROVAL_TTL_SECONDS = 24 * 3600
NEVER_ORCHESTRATED = frozenset({Operation.DESTRUCTIVE})

_TOP_KEYS = {"config_version", "project_id", "limits", "approvals"}
_LIMIT_KEYS = {"max_tasks", "max_steps", "max_duration_seconds", "allowed_operations", "resources"}
_APPROVAL_KEYS = {"ttl_seconds"}


class LimitsError(Exception):
    def __init__(self, errors: list[ErrorDetail]) -> None:
        self.errors = tuple(errors)
        super().__init__("; ".join(error.message for error in self.errors))


@dataclass(frozen=True)
class OrchestrationLimits:
    max_tasks: int
    max_steps: int
    max_duration_seconds: int
    allowed_operations: frozenset[Operation]
    resources: tuple[ResourceRule, ...] | None
    approval_ttl_seconds: int
    source: str

    def resource_allowed(self, resource: Resource) -> bool:
        if self.resources is None:
            return True
        return any(rule.matches(resource) for rule in self.resources)

    def fingerprint(self) -> str:
        """SHA-256 of the effective limits (not of where they came from)."""
        values = self.to_dict()
        values.pop("source")
        return hashlib.sha256(canonical_json(values).encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_tasks": self.max_tasks,
            "max_steps": self.max_steps,
            "max_duration_seconds": self.max_duration_seconds,
            "allowed_operations": sorted(op.value for op in self.allowed_operations),
            "resources": None
            if self.resources is None
            else [{"type": rule.type, "id": rule.id} for rule in self.resources],
            "approval_ttl_seconds": self.approval_ttl_seconds,
            "source": self.source,
        }


def default_limits(config: EffectiveConfig) -> OrchestrationLimits:
    return OrchestrationLimits(
        max_tasks=DEFAULT_MAX_TASKS,
        max_steps=DEFAULT_MAX_STEPS,
        max_duration_seconds=DEFAULT_MAX_DURATION_SECONDS,
        allowed_operations=config.allowed_operations - NEVER_ORCHESTRATED,
        resources=None,
        approval_ttl_seconds=DEFAULT_APPROVAL_TTL_SECONDS,
        source="built-in defaults",
    )


def _error(message: str, path: str) -> ErrorDetail:
    return ErrorDetail(ErrorCode.INVALID_CONFIG, message, path)


def _int(table: Mapping[str, Any], key: str, default: int, ceiling: int, path: str, errors: list) -> int:
    value = table.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= ceiling:
        errors.append(_error(f"{key} must be an integer between 1 and {ceiling}", f"{path}/{key}"))
        return default
    return value


def parse_limits(data: Mapping[str, Any], config: EffectiveConfig, source: str) -> OrchestrationLimits:
    """Validate a parsed limits document against the effective project configuration."""
    errors: list[ErrorDetail] = []
    unknown = set(data) - _TOP_KEYS
    if unknown:
        errors.append(_error("unknown field(s): " + ", ".join(sorted(unknown)), "/"))
    if data.get("config_version") != LIMITS_CONFIG_VERSION:
        errors.append(_error(f"config_version must be \"{LIMITS_CONFIG_VERSION}\"", "/config_version"))
    if data.get("project_id") != config.project_id:
        errors.append(_error("project_id does not match the project configuration", "/project_id"))
    limits = data.get("limits", {})
    approvals = data.get("approvals", {})
    if not isinstance(limits, Mapping) or not isinstance(approvals, Mapping):
        raise LimitsError(errors + [_error("[limits] and [approvals] must be tables", "/")])
    for name, table, keys in (("limits", limits, _LIMIT_KEYS), ("approvals", approvals, _APPROVAL_KEYS)):
        extra = set(table) - keys
        if extra:
            errors.append(_error("unknown field(s): " + ", ".join(sorted(extra)), f"/{name}"))

    max_tasks = _int(limits, "max_tasks", DEFAULT_MAX_TASKS, HARD_MAX_TASKS, "/limits", errors)
    max_steps = _int(limits, "max_steps", DEFAULT_MAX_STEPS, HARD_MAX_STEPS, "/limits", errors)
    duration = _int(
        limits, "max_duration_seconds", DEFAULT_MAX_DURATION_SECONDS, HARD_MAX_DURATION_SECONDS, "/limits", errors
    )
    ttl = _int(approvals, "ttl_seconds", DEFAULT_APPROVAL_TTL_SECONDS, HARD_MAX_APPROVAL_TTL_SECONDS, "/approvals", errors)

    allowed = config.allowed_operations - NEVER_ORCHESTRATED
    if "allowed_operations" in limits:
        raw_ops = limits["allowed_operations"]
        if not isinstance(raw_ops, list) or not all(isinstance(op, str) for op in raw_ops):
            errors.append(_error("allowed_operations must be a list of operations", "/limits/allowed_operations"))
        else:
            try:
                ops = frozenset(Operation(op) for op in raw_ops)
            except ValueError:
                errors.append(_error("allowed_operations contains an unknown operation", "/limits/allowed_operations"))
            else:
                if ops & NEVER_ORCHESTRATED:
                    errors.append(_error("DESTRUCTIVE cannot be orchestrated in this phase", "/limits/allowed_operations"))
                beyond = ops - config.allowed_operations
                if beyond:
                    # Limits only narrow; they can never enable what the project policy denies.
                    errors.append(
                        _error(
                            "allowed_operations exceed the project policy: "
                            + ", ".join(sorted(op.value for op in beyond)),
                            "/limits/allowed_operations",
                        )
                    )
                allowed = ops - NEVER_ORCHESTRATED

    resources: tuple[ResourceRule, ...] | None = None
    if "resources" in limits:
        raw_resources = limits["resources"]
        rules: list[ResourceRule] = []
        if not isinstance(raw_resources, list):
            errors.append(_error("resources must be a list of {type, id} tables", "/limits/resources"))
        else:
            for index, item in enumerate(raw_resources):
                if (
                    not isinstance(item, Mapping)
                    or set(item) != {"type", "id"}
                    or not all(isinstance(item[key], str) and item[key] for key in ("type", "id"))
                ):
                    errors.append(_error("each resource needs exactly a type and an id", f"/limits/resources/{index}"))
                    continue
                rules.append(ResourceRule(item["type"], item["id"], allowed))
        resources = tuple(rules)

    if errors:
        raise LimitsError(errors)
    return OrchestrationLimits(max_tasks, max_steps, duration, allowed, resources, ttl, source)


def load_limits(path: Path | None, config: EffectiveConfig) -> OrchestrationLimits:
    """Load ``path`` or return the built-in defaults. Never searches for a file."""
    if path is None:
        return default_limits(config)
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError:
        raise LimitsError([_error("limits file not found", "/")]) from None
    except OSError as exc:
        raise LimitsError([_error(f"cannot read limits file: {exc.strerror}", "/")]) from None
    except tomllib.TOMLDecodeError:
        raise LimitsError([_error("limits file is not valid TOML", "/")]) from None
    return parse_limits(data, config, str(path))
