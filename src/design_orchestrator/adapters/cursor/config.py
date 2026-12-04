"""Provider configuration for the Cursor CLI adapter (see ADR-016).

It lives in its own TOML file, separate from the engine's project configuration, so the generic
contracts never name a provider. Every field is validated; unknown keys are rejected. Nothing in
a task can change these values.

Example (synthetic)::

    config_version = "1.0"

    [cursor]
    executable = "/opt/cursor/bin/agent"
    model = "auto"
    working_directory = "."
    mode = "ask"
    sandbox = "enabled"
    output_format = "json"
    timeout_seconds = 120
    max_stdout_bytes = 1048576
    max_stderr_bytes = 65536
    session_persistence = "none"

    [cursor.tools]
    allowed = []
    mcp = "deny"

    [cursor.environment]
    passthrough = ["HOME", "PATH"]
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ...contracts.enums import ErrorCode
from ...contracts.models import ErrorDetail

CONFIG_VERSION = "1.0"
AUTHORIZED_EXECUTABLE_NAMES = frozenset({"agent", "cursor-agent"})
SUPPORTED_MODES = ("ask", "plan")  # read-only modes announced by the CLI
SUPPORTED_SANDBOX = ("enabled",)
SUPPORTED_OUTPUT_FORMATS = ("json",)  # stream-json is planned (ADR-015)
SUPPORTED_SESSION_PERSISTENCE = ("none",)
SUPPORTED_MCP = ("deny",)
# Names that may be copied from the orchestrator's environment. Values are never stored.
ENVIRONMENT_ALLOWLIST = frozenset(
    {
        "HOME",
        "PATH",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TMPDIR",
        "XDG_CONFIG_HOME",
        "XDG_DATA_HOME",
        "XDG_CACHE_HOME",
        "XDG_STATE_HOME",
        "CURSOR_API_KEY",
    }
)
DEFAULT_PASSTHROUGH = ("HOME", "PATH", "LANG")
DEFAULT_TIMEOUT_SECONDS = 120
DEFAULT_MAX_STDOUT_BYTES = 1024 * 1024
DEFAULT_MAX_STDERR_BYTES = 64 * 1024
MAX_TIMEOUT_SECONDS = 3600
MAX_STDOUT_BYTES = 8 * 1024 * 1024
MAX_STDERR_BYTES = 1024 * 1024
MIN_OUTPUT_BYTES = 1024
# "auto", plain names, and the bracketed parameter form shown by ``agent --help``.
MODEL_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}(\[[A-Za-z0-9._=,-]{1,128}\])?$")

_TOP_KEYS = {"config_version", "cursor"}
_CURSOR_KEYS = {
    "executable",
    "model",
    "working_directory",
    "mode",
    "sandbox",
    "output_format",
    "timeout_seconds",
    "max_stdout_bytes",
    "max_stderr_bytes",
    "session_persistence",
    "tools",
    "environment",
}
_TOOLS_KEYS = {"allowed", "mcp"}
_ENV_KEYS = {"passthrough"}


class CursorConfigError(Exception):
    def __init__(self, errors: list[ErrorDetail]) -> None:
        self.errors = tuple(errors)
        super().__init__("; ".join(error.message for error in self.errors))


@dataclass(frozen=True)
class CursorConfig:
    executable: str
    working_directory: Path
    model: str | None = None
    mode: str = "ask"
    sandbox: str = "enabled"
    output_format: str = "json"
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
    max_stdout_bytes: int = DEFAULT_MAX_STDOUT_BYTES
    max_stderr_bytes: int = DEFAULT_MAX_STDERR_BYTES
    session_persistence: str = "none"
    allowed_tools: tuple[str, ...] = ()
    mcp: str = "deny"
    env_passthrough: tuple[str, ...] = DEFAULT_PASSTHROUGH

    def __post_init__(self) -> None:
        errors = _validate(self)
        if errors:
            raise CursorConfigError(errors)

    def to_dict(self) -> dict[str, Any]:
        """Safe summary (no environment values) for diagnostics."""
        return {
            "executable": self.executable,
            "working_directory": str(self.working_directory),
            "model": self.model,
            "mode": self.mode,
            "sandbox": self.sandbox,
            "output_format": self.output_format,
            "timeout_seconds": self.timeout_seconds,
            "max_stdout_bytes": self.max_stdout_bytes,
            "max_stderr_bytes": self.max_stderr_bytes,
            "session_persistence": self.session_persistence,
            "tools": {"allowed": list(self.allowed_tools), "mcp": self.mcp},
            "environment": {"passthrough": list(self.env_passthrough)},
        }


def _err(message: str, path: str) -> ErrorDetail:
    return ErrorDetail(ErrorCode.INVALID_CONFIG, message, path)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _validate(config: CursorConfig) -> list[ErrorDetail]:
    errors: list[ErrorDetail] = []
    exe = config.executable
    if not isinstance(exe, str) or not exe or not Path(exe).is_absolute() or "\x00" in exe:
        errors.append(_err("executable must be an absolute path", "/cursor/executable"))
    elif Path(exe).name not in AUTHORIZED_EXECUTABLE_NAMES:
        errors.append(
            _err(
                "executable must be named one of: " + ", ".join(sorted(AUTHORIZED_EXECUTABLE_NAMES)),
                "/cursor/executable",
            )
        )
    wd = config.working_directory
    if not isinstance(wd, Path) or not wd.is_absolute():
        errors.append(_err("working_directory must resolve to an absolute path", "/cursor/working_directory"))
    elif wd == Path(wd.anchor):
        errors.append(_err("working_directory may not be the filesystem root", "/cursor/working_directory"))
    if config.model is not None and (
        not isinstance(config.model, str) or not MODEL_PATTERN.match(config.model)
    ):
        errors.append(_err("model must be a model name such as 'auto'", "/cursor/model"))
    choices = (
        ("mode", SUPPORTED_MODES),
        ("sandbox", SUPPORTED_SANDBOX),
        ("output_format", SUPPORTED_OUTPUT_FORMATS),
        ("session_persistence", SUPPORTED_SESSION_PERSISTENCE),
    )
    for name, allowed in choices:
        if getattr(config, name) not in allowed:
            errors.append(_err(f"{name} must be one of: {', '.join(allowed)}", f"/cursor/{name}"))
    if config.mcp not in SUPPORTED_MCP:
        errors.append(_err("tools.mcp must be 'deny'", "/cursor/tools/mcp"))
    if config.allowed_tools:
        errors.append(
            _err(
                "tools.allowed must be empty: Cursor CLI offers no verified per-tool restriction",
                "/cursor/tools/allowed",
            )
        )
    limits = (
        ("timeout_seconds", 1, MAX_TIMEOUT_SECONDS),
        ("max_stdout_bytes", MIN_OUTPUT_BYTES, MAX_STDOUT_BYTES),
        ("max_stderr_bytes", MIN_OUTPUT_BYTES, MAX_STDERR_BYTES),
    )
    for name, low, high in limits:
        value = getattr(config, name)
        if not _is_int(value) or not low <= value <= high:
            errors.append(_err(f"{name} must be an integer between {low} and {high}", f"/cursor/{name}"))
    for name in config.env_passthrough:
        if name not in ENVIRONMENT_ALLOWLIST:
            errors.append(
                _err(f"environment variable {name!r} is not in the allowlist", "/cursor/environment/passthrough")
            )
    return errors


def _check_keys(data: Mapping[str, Any], allowed: set[str], path: str, errors: list[ErrorDetail]) -> None:
    for key in data:
        if key not in allowed:
            errors.append(_err(f"unknown key {key!r}", f"{path}/{key}"))


def _table(data: Mapping[str, Any], key: str, path: str, errors: list[ErrorDetail]) -> Mapping[str, Any]:
    value = data.get(key, {})
    if not isinstance(value, Mapping):
        errors.append(_err(f"{key} must be a table", f"{path}/{key}"))
        return {}
    return value


def _string_list(value: Any, path: str, errors: list[ErrorDetail]) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        errors.append(_err("must be a list of strings", path))
        return ()
    return tuple(value)


def parse_cursor_config(data: Any, base_dir: Path) -> CursorConfig:
    """Validate a parsed TOML document. Relative ``working_directory`` resolves from ``base_dir``."""
    errors: list[ErrorDetail] = []
    if not isinstance(data, Mapping):
        raise CursorConfigError([_err("configuration must be a table", "")])
    _check_keys(data, _TOP_KEYS, "", errors)
    if data.get("config_version") != CONFIG_VERSION:
        errors.append(_err(f"config_version must be {CONFIG_VERSION!r}", "/config_version"))
    cursor = _table(data, "cursor", "", errors)
    _check_keys(cursor, _CURSOR_KEYS, "/cursor", errors)
    tools = _table(cursor, "tools", "/cursor", errors)
    _check_keys(tools, _TOOLS_KEYS, "/cursor/tools", errors)
    environment = _table(cursor, "environment", "/cursor", errors)
    _check_keys(environment, _ENV_KEYS, "/cursor/environment", errors)
    if "executable" not in cursor:
        errors.append(_err("executable is required", "/cursor/executable"))
    for key in ("model", "mode", "sandbox", "output_format", "session_persistence", "working_directory"):
        if key in cursor and not isinstance(cursor[key], str):
            errors.append(_err(f"{key} must be a string", f"/cursor/{key}"))
    allowed_tools = _string_list(tools.get("allowed", []), "/cursor/tools/allowed", errors)
    passthrough = _string_list(
        environment.get("passthrough", list(DEFAULT_PASSTHROUGH)), "/cursor/environment/passthrough", errors
    )
    if errors:
        raise CursorConfigError(errors)

    raw_wd = Path(cursor.get("working_directory", ".")).expanduser()
    working_directory = (raw_wd if raw_wd.is_absolute() else base_dir / raw_wd).resolve()
    if not working_directory.is_dir():
        raise CursorConfigError([_err("working_directory does not exist", "/cursor/working_directory")])
    return CursorConfig(
        executable=cursor["executable"],
        working_directory=working_directory,
        model=cursor.get("model"),
        mode=cursor.get("mode", "ask"),
        sandbox=cursor.get("sandbox", "enabled"),
        output_format=cursor.get("output_format", "json"),
        timeout_seconds=cursor.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS),
        max_stdout_bytes=cursor.get("max_stdout_bytes", DEFAULT_MAX_STDOUT_BYTES),
        max_stderr_bytes=cursor.get("max_stderr_bytes", DEFAULT_MAX_STDERR_BYTES),
        session_persistence=cursor.get("session_persistence", "none"),
        allowed_tools=allowed_tools,
        mcp=tools.get("mcp", "deny"),
        env_passthrough=passthrough,
    )


def load_cursor_config(path: Path) -> CursorConfig:
    try:
        with path.open("rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError:
        raise CursorConfigError([_err(f"configuration file not found: {path}", "")]) from None
    except OSError as exc:
        raise CursorConfigError([_err(f"cannot read {path}: {exc.strerror}", "")]) from None
    except tomllib.TOMLDecodeError as exc:
        raise CursorConfigError([_err(f"invalid TOML in {path}: {exc}", "")]) from None
    return parse_cursor_config(data, path.parent.resolve())
