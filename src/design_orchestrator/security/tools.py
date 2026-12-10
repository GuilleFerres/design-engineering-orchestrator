"""Generic tool catalogs and tool authorization (ADR-022).

A catalog is reviewed, versioned data that says which tools an executor integration knows, which
operation class each one has, and which resource types exist, with their scope (``local`` or
``shared``) and whether they are operative yet. A project configuration can only choose a subset
of a catalog. Knowing a tool (availability) never authorizes it: the policy does, per task.

This module names no executor, server, or tool: concrete catalogs are package data elsewhere.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..contracts.enums import ErrorCode, Operation
from ..contracts.models import ErrorDetail, Task

SCOPES = ("local", "shared")
TOOL_CLASSES = (Operation.READ, Operation.WRITE, Operation.DESTRUCTIVE)
_TOOL_ID = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_CATALOG_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_RESOURCE_TYPE = re.compile(r"^[a-z][a-z0-9_-]{0,63}$")
_VERSION = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")


class CatalogError(ValueError):
    """A catalog document is malformed or declares something unsafe."""


def rank(operation: Operation) -> int:
    """Impact rank: reads (READ, VERIFY) < WRITE < DESTRUCTIVE."""
    if operation is Operation.DESTRUCTIVE:
        return 2
    return 1 if operation is Operation.WRITE else 0


@dataclass(frozen=True)
class ResourceTypeSpec:
    type: str
    scope: str
    operative: bool


@dataclass(frozen=True)
class ToolSpec:
    tool_id: str
    operation: Operation
    resource_types: frozenset[str]
    authorizable: bool


@dataclass(frozen=True)
class ToolCatalog:
    catalog_id: str
    version: str
    resource_types: Mapping[str, ResourceTypeSpec]
    tools: Mapping[str, ToolSpec]

    @property
    def ref(self) -> tuple[str, str]:
        return (self.catalog_id, self.version)

    def knows(self, resource_type: str) -> bool:
        return resource_type in self.resource_types

    def is_shared(self, resource_type: str) -> bool:
        spec = self.resource_types.get(resource_type)
        return spec is not None and spec.scope == "shared"

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ToolCatalog:
        """Parse and check a catalog. Raises ``CatalogError`` on anything unexpected."""
        if not isinstance(data, Mapping) or set(data) != {"catalog_id", "version", "resource_types", "tools"}:
            raise CatalogError("catalog must have exactly: catalog_id, version, resource_types, tools")
        catalog_id, version = data["catalog_id"], data["version"]
        if not isinstance(catalog_id, str) or not _CATALOG_ID.match(catalog_id):
            raise CatalogError("invalid catalog_id")
        if not isinstance(version, str) or not _VERSION.match(version):
            raise CatalogError("catalog version must be MAJOR.MINOR")
        types = {name: _resource_type(name, spec) for name, spec in _mapping(data["resource_types"], "resource_types")}
        tools = {name: _tool(name, spec, types) for name, spec in _mapping(data["tools"], "tools")}
        return cls(catalog_id, version, types, tools)


def _mapping(value: Any, name: str) -> Iterable[tuple[str, Any]]:
    if not isinstance(value, Mapping) or not value:
        raise CatalogError(f"{name} must be a non-empty object")
    return value.items()


def _resource_type(name: str, spec: Any) -> ResourceTypeSpec:
    if not _RESOURCE_TYPE.match(name):
        raise CatalogError("invalid resource type name")
    if not isinstance(spec, Mapping) or set(spec) != {"scope", "operative"}:
        raise CatalogError(f"resource type {name} must have exactly: scope, operative")
    if spec["scope"] not in SCOPES or not isinstance(spec["operative"], bool):
        raise CatalogError(f"resource type {name} has an invalid scope or operative flag")
    return ResourceTypeSpec(name, spec["scope"], spec["operative"])


def _tool(name: str, spec: Any, types: Mapping[str, ResourceTypeSpec]) -> ToolSpec:
    if not _TOOL_ID.match(name):
        raise CatalogError("invalid tool id")
    if not isinstance(spec, Mapping) or set(spec) != {"operation", "resource_types", "authorizable"}:
        raise CatalogError(f"tool {name} must have exactly: operation, resource_types, authorizable")
    try:
        operation = Operation(spec["operation"])
    except ValueError:
        operation = None
    if operation not in TOOL_CLASSES:
        raise CatalogError(f"tool {name} has an invalid class; use READ, WRITE or DESTRUCTIVE")
    if not isinstance(spec["authorizable"], bool):
        raise CatalogError(f"tool {name} must state authorizable as true or false")
    if operation is Operation.DESTRUCTIVE and spec["authorizable"]:
        raise CatalogError(f"tool {name}: DESTRUCTIVE tools cannot be authorizable")
    resource_types = spec["resource_types"]
    if not isinstance(resource_types, list) or not resource_types:
        raise CatalogError(f"tool {name} must list its resource types")
    for resource_type in resource_types:
        if resource_type not in types:
            raise CatalogError(f"tool {name} uses an undeclared resource type")
        if not types[resource_type].operative:
            # Planned types exist in the catalog, but no tool may pretend to operate on them.
            raise CatalogError(f"tool {name} uses a resource type that is not operative")
    return ToolSpec(name, operation, frozenset(resource_types), spec["authorizable"])


@dataclass(frozen=True)
class ToolPolicy:
    """The catalog a project uses and the subset of its tools the project allows."""

    catalog: ToolCatalog
    allowed: frozenset[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "catalog": {"id": self.catalog.catalog_id, "version": self.catalog.version},
            "allowed": sorted(self.allowed),
        }


def check_project_tools(
    catalog: ToolCatalog, allowed: Iterable[str], allowed_operations: frozenset[Operation]
) -> list[ErrorDetail]:
    """Reject a project tool list that tries to go beyond the catalog or the project's operations."""
    problems = []
    for index, tool_id in enumerate(allowed):
        path = f"/tools/allowed/{index}"
        spec = catalog.tools.get(tool_id)
        if spec is None:
            message = f"tool {tool_id} is not in the catalog {catalog.catalog_id}"
        elif not spec.authorizable:
            message = f"tool {tool_id} is not authorizable"
        elif spec.operation not in allowed_operations:
            message = f"tool {tool_id} needs {spec.operation.value}, which is not allowed for the project"
        else:
            continue
        problems.append(ErrorDetail(ErrorCode.INVALID_CONFIG, message, path))
    return problems


def evaluate_tools(
    task: Task, tools: ToolPolicy | None, known_catalogs: Iterable[ToolCatalog] = ()
) -> ErrorDetail | None:
    """First reason to deny ``task`` under the tool rules, or None. Runs before dispatch.

    ``known_catalogs`` are all the reviewed catalogs: a resource type that belongs to one of them
    is denied unless the project configured the catalog that owns it, so leaving out ``[tools]``
    never bypasses the tool rules.
    """
    catalog = tools.catalog if tools is not None else None

    def deny(message: str, path: str, code: ErrorCode = ErrorCode.PERMISSION_DENIED) -> ErrorDetail:
        return ErrorDetail(code, message, path)

    for index, resource in enumerate(task.resources):
        if catalog is not None and catalog.knows(resource.type):
            continue
        owner = next((c for c in known_catalogs if c.knows(resource.type)), None)
        if owner is not None:
            return deny(
                f"resource type {resource.type} belongs to the tool catalog {owner.catalog_id}; "
                "the project must configure [tools] with that catalog",
                f"/resources/{index}/type",
            )

    catalog_resources = []
    if catalog is not None:
        for index, resource in enumerate(task.resources):
            spec = catalog.resource_types.get(resource.type)
            if spec is None:
                continue
            if not spec.operative:
                return deny(
                    f"resource type {resource.type} is planned but not operative",
                    f"/resources/{index}/type",
                    ErrorCode.UNSUPPORTED_OPERATION,
                )
            catalog_resources.append(resource)
        if catalog_resources and task.operation is Operation.DESTRUCTIVE:
            return deny("DESTRUCTIVE is denied on resources of a tool catalog", "/operation")
        if catalog_resources and not task.tools:
            return deny("tasks on resources of a tool catalog must name their tools", "/tools")
    if not task.tools:
        return None
    if tools is None or catalog is None:
        return deny("the task names tools but no tool catalog is configured", "/tools")
    for index, tool_id in enumerate(task.tools):
        path = f"/tools/{index}"
        spec = catalog.tools.get(tool_id)
        if spec is None:
            return deny(f"tool {tool_id} is not in the tool catalog", path)
        if not spec.authorizable:
            return deny(f"tool {tool_id} is not authorizable", path)
        if tool_id not in tools.allowed:
            return deny(f"tool {tool_id} is not allowed by the project", path)
        if rank(spec.operation) > rank(task.operation):
            return deny(
                f"tool {tool_id} ({spec.operation.value}) exceeds the task operation {task.operation.value}",
                path,
            )
        if not any(resource.type in spec.resource_types for resource in task.resources):
            return deny(f"tool {tool_id} does not apply to the task resources", path)
    for index, resource in enumerate(task.resources):
        if catalog.knows(resource.type) and not any(
            resource.type in catalog.tools[tool_id].resource_types for tool_id in task.tools
        ):
            return deny(f"no named tool applies to {resource.type}:{resource.id}", f"/resources/{index}")
    return None


def impact_of(task: Task, catalog: ToolCatalog | None) -> str:
    """Impact class computed from the operation and the scope of the resources (ADR-020)."""
    if task.operation is Operation.DESTRUCTIVE:
        return "destructive"
    if task.operation is not Operation.WRITE:
        return "read"
    if catalog is not None and any(catalog.is_shared(resource.type) for resource in task.resources):
        return "shared_write"
    return "local_write"
