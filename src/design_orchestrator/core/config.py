"""Configuration loading: built-in defaults < optional global TOML < project TOML.

Precedence (see ADR-004 and docs/architecture/configuration.md):

* Operational settings (timeout, evidence root): the most specific layer wins.
* Security settings: the global layer defines a ceiling of allowed operations. A project may
  narrow it freely. Enabling an operation beyond the ceiling requires listing it in
  ``policy.widen_operations``; otherwise the configuration is rejected (no silent widening).
* Unknown keys, wrong types, and unsupported ``contract_version`` values are rejected.
* Tools (``project-config`` 1.1): a project chooses a subset of a central catalog; it can never
  add tools, enable non-authorizable ones, or exceed its allowed operations (ADR-022).
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from ..contracts.enums import ErrorCode, Operation
from ..contracts.models import EffectiveConfig, ErrorDetail, GlobalConfig, ProjectConfig
from ..contracts.parsing import check_document
from ..security.tools import ToolCatalog, ToolPolicy, check_project_tools

# Resolves a catalog id to a reviewed tool catalog, or None if unknown (ADR-022).
CatalogResolver = Callable[[str], "ToolCatalog | None"]

DEFAULT_TIMEOUT_SECONDS = 60
DEFAULT_ALLOWED_OPERATIONS = frozenset({Operation.READ, Operation.VERIFY})


class ConfigError(Exception):
    """Raised when a configuration layer is missing, unreadable, or invalid."""

    def __init__(self, errors: list[ErrorDetail] | tuple[ErrorDetail, ...]) -> None:
        self.errors = tuple(errors)
        super().__init__("; ".join(error.message for error in self.errors))


def default_evidence_root(environ: Mapping[str, str] | None = None) -> Path:
    """``$XDG_STATE_HOME/design-orchestrator/evidence`` (``~/.local/state`` when unset)."""
    env = os.environ if environ is None else environ
    state_home = env.get("XDG_STATE_HOME", "")
    base = Path(state_home) if state_home and Path(state_home).is_absolute() else None
    if base is None:
        base = Path(env.get("HOME", str(Path.home()))) / ".local" / "state"
    return base / "design-orchestrator" / "evidence"


def builtin_global_config(environ: Mapping[str, str] | None = None) -> GlobalConfig:
    return GlobalConfig(
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        allowed_operations=DEFAULT_ALLOWED_OPERATIONS,
        evidence_root=default_evidence_root(environ),
    )


def _invalid(message: str, path: str | None = None) -> ConfigError:
    return ConfigError([ErrorDetail(ErrorCode.INVALID_CONFIG, message, path)])


def read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle)
    except FileNotFoundError:
        raise _invalid(f"configuration file not found: {path}") from None
    except OSError as exc:
        raise _invalid(f"cannot read configuration file {path}: {exc.strerror}") from None
    except tomllib.TOMLDecodeError as exc:
        raise _invalid(f"invalid TOML in {path}: {exc}") from None


def _resolve_path(value: str, base_dir: Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else (base_dir / path)


def load_global_config(
    path: Path | None = None, *, environ: Mapping[str, str] | None = None
) -> GlobalConfig:
    """Built-in defaults, overridden by the optional global TOML file at ``path``."""
    defaults = builtin_global_config(environ)
    if path is None:
        return defaults
    data = read_toml(path)
    errors = check_document(data, "global-config", ErrorCode.INVALID_CONFIG)
    if errors:
        raise ConfigError(errors)
    execution = data.get("execution", {})
    policy = data.get("policy", {})
    evidence = data.get("evidence", {})
    return GlobalConfig(
        timeout_seconds=execution.get("timeout_seconds", defaults.timeout_seconds),
        allowed_operations=frozenset(Operation(op) for op in policy["allowed_operations"])
        if "allowed_operations" in policy
        else defaults.allowed_operations,
        evidence_root=_resolve_path(evidence["root"], path.parent)
        if "root" in evidence
        else defaults.evidence_root,
    )


def parse_project_config(data: Any) -> ProjectConfig:
    errors = check_document(data, "project-config", ErrorCode.INVALID_CONFIG)
    if errors:
        raise ConfigError(errors)
    return ProjectConfig.from_dict(data)


def merge(
    project: ProjectConfig,
    global_config: GlobalConfig,
    base_dir: Path,
    catalogs: CatalogResolver | None = None,
    *,
    known_catalogs: Iterable[ToolCatalog],
) -> EffectiveConfig:
    """Apply precedence rules, the no-silent-widening rule, and the tool catalog restriction."""
    names = lambda ops: ", ".join(sorted(op.value for op in ops))  # noqa: E731

    if project.widen_operations and project.allowed_operations is None:
        raise _invalid(
            "policy.widen_operations requires policy.allowed_operations", "/policy/widen_operations"
        )
    allowed = (
        project.allowed_operations
        if project.allowed_operations is not None
        else global_config.allowed_operations
    )
    not_allowed_widen = project.widen_operations - allowed
    if not_allowed_widen:
        raise _invalid(
            f"widen_operations must also be in allowed_operations: {names(not_allowed_widen)}",
            "/policy/widen_operations",
        )
    beyond_ceiling = allowed - global_config.allowed_operations
    silent = beyond_ceiling - project.widen_operations
    if silent:
        raise _invalid(
            "allowed_operations exceed the global policy without explicit widening: "
            f"{names(silent)}; list them in policy.widen_operations to enable them",
            "/policy/allowed_operations",
        )
    for index, rule in enumerate(project.resources):
        extra = rule.operations - allowed
        if extra:
            raise _invalid(
                f"resource rule grants operations not allowed for the project: {names(extra)}",
                f"/policy/resources/{index}/operations",
            )
    evidence_root = (
        _resolve_path(project.evidence_root, base_dir)
        if project.evidence_root is not None
        else global_config.evidence_root
    )
    tools = _tool_policy(project, allowed, catalogs)
    return EffectiveConfig(
        project_id=project.project_id,
        adapter=project.adapter,
        timeout_seconds=project.timeout_seconds or global_config.timeout_seconds,
        allowed_operations=allowed,
        widened_operations=beyond_ceiling,
        resources=project.resources,
        evidence_root=evidence_root,
        tools=tools,
        known_catalogs=tuple(known_catalogs),
    )


def _tool_policy(
    project: ProjectConfig, allowed: frozenset[Operation], catalogs: CatalogResolver | None
) -> ToolPolicy | None:
    if project.tool_catalog is None:
        return None
    catalog = catalogs(project.tool_catalog) if catalogs is not None else None
    if catalog is None:
        raise _invalid(f"unknown tool catalog: {project.tool_catalog}", "/tools/catalog")
    problems = check_project_tools(catalog, project.allowed_tools, allowed)
    if problems:
        raise ConfigError(problems)
    return ToolPolicy(catalog, frozenset(project.allowed_tools))


def load_config(
    project_path: Path,
    global_path: Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    catalogs: CatalogResolver | None = None,
    known_catalogs: Iterable[ToolCatalog],
) -> EffectiveConfig:
    """Load and merge the global and project layers into the configuration the engine enforces.

    ``catalogs`` resolves the tool catalog a project names; without it, naming one is invalid.
    ``known_catalogs`` are all reviewed catalogs; their resource types are denied in projects that
    do not configure the owning catalog. It has no default on purpose: a caller that forgets it
    would silently skip that rule, so it must pass the catalogs (or ``()``) explicitly.
    """
    global_config = load_global_config(global_path, environ=environ)
    project = parse_project_config(read_toml(project_path))
    return merge(project, global_config, project_path.parent, catalogs, known_catalogs=known_catalogs)
