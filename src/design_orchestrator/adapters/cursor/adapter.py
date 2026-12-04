"""``CursorAdapter``: delegates READ and VERIFY tasks to Cursor CLI through a ``ProcessRunner``.

The adapter makes no strategic decision: it builds one fixed invocation from the provider
configuration, runs it once, and normalizes the result. It never retries, never changes model,
account, or provider, and never declares WRITE or DESTRUCTIVE capabilities in this phase.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ...contracts.enums import Operation
from ...contracts.models import AgentCapabilities, ExecutionContext, Task
from ..process import (
    ProcessRequest,
    ProcessResult,
    ProcessRunner,
    ProcessSpecError,
    minimal_environment,
    validate_executable,
)
from .config import AUTHORIZED_EXECUTABLE_NAMES, CursorConfig
from .errors import CursorError, CursorFailure
from .parser import CursorOutputParser
from .prompt import build_prompt

ADAPTER_ID = "cursor"
SUPPORTED_OPERATIONS = frozenset({Operation.READ, Operation.VERIFY})
DEFAULT_RESOURCE_TYPES = ("document", "file")
# Flags that must never appear in an invocation, whatever the configuration says.
FORBIDDEN_FLAGS = frozenset(
    {
        "-f",
        "--force",
        "--yolo",
        "--approve-mcps",
        "--trust",
        "--auto-review",
        "--resume",
        "--continue",
        "--api-key",
        "-H",
        "--header",
        "-e",
        "--endpoint",
        "-w",
        "--worktree",
        "--add-dir",
        "--plugin-dir",
    }
)
# Task parameters that look like attempts to steer the invocation are rejected outright.
RESERVED_PARAMETERS = frozenset(
    {
        "executable",
        "argv",
        "args",
        "arguments",
        "flags",
        "options",
        "command",
        "model",
        "mode",
        "sandbox",
        "force",
        "timeout",
        "timeout_seconds",
        "cwd",
        "workspace",
        "working_directory",
        "env",
        "environment",
        "output_format",
        "max_stdout_bytes",
        "max_stderr_bytes",
        "tools",
        "mcp",
        "session",
        "resume",
    }
)
# Fixed environment values; NO_OPEN_BROWSER is documented by ``agent login --help``.
FIXED_ENVIRONMENT = {"NO_OPEN_BROWSER": "1"}


def build_command(config: CursorConfig, prompt: str) -> tuple[str, ...]:
    """Fixed argument list. The prompt is the single positional argument and comes last."""
    if prompt.startswith("-"):
        raise ValueError("prompt may not start with '-'")
    argv = [
        config.executable,
        "--print",
        "--output-format",
        config.output_format,
        "--mode",
        config.mode,
        "--sandbox",
        config.sandbox,
        "--workspace",
        str(config.working_directory),
    ]
    if config.model is not None:
        argv += ["--model", config.model]
    argv.append(prompt)
    if FORBIDDEN_FLAGS.intersection(argv[:-1]):
        raise ValueError("forbidden flag in invocation")
    return tuple(argv)


def check_executable(path: str) -> None:
    """Raise ``CursorError`` unless ``path`` is an authorized, existing executable."""
    candidate = Path(path)
    if not candidate.is_absolute() or candidate.name not in AUTHORIZED_EXECUTABLE_NAMES:
        raise CursorError(CursorFailure.UNAUTHORIZED_EXECUTABLE)
    if not candidate.exists():
        raise CursorError(CursorFailure.NOT_INSTALLED)
    if not candidate.is_file():
        raise CursorError(CursorFailure.UNAUTHORIZED_EXECUTABLE)


class BlockedProcessRunner:
    """Runner that never starts a process. Used wherever real execution is not authorized."""

    def __init__(self) -> None:
        self.attempts = 0

    def run(self, request: ProcessRequest, cancel: threading.Event | None = None) -> ProcessResult:
        self.attempts += 1
        raise CursorError(CursorFailure.REAL_EXECUTION_BLOCKED)


class CursorAdapter:
    def __init__(
        self,
        config: CursorConfig,
        runner: ProcessRunner,
        *,
        adapter_id: str = ADAPTER_ID,
        resource_types: Iterable[str] = DEFAULT_RESOURCE_TYPES,
        environ: Mapping[str, str] | None = None,
        cancel: threading.Event | None = None,
        parser: CursorOutputParser | None = None,
    ) -> None:
        self._config = config
        self._runner = runner
        self._adapter_id = adapter_id
        self._capabilities = AgentCapabilities(
            adapter_id=adapter_id,
            operations=SUPPORTED_OPERATIONS,
            resource_types=frozenset(resource_types),
        )
        self._environ = environ
        self._cancel = cancel
        self._parser = parser or CursorOutputParser()

    @property
    def adapter_id(self) -> str:
        return self._adapter_id

    @property
    def config(self) -> CursorConfig:
        return self._config

    def capabilities(self) -> AgentCapabilities:
        return self._capabilities

    def execute(self, task: Task, context: ExecutionContext) -> Mapping[str, Any]:
        try:
            return self._execute(task, context)
        except CursorError as exc:
            raise exc.to_adapter_error() from None

    def _execute(self, task: Task, context: ExecutionContext) -> Mapping[str, Any]:
        # Defense in depth: the policy engine should already have blocked these.
        if task.operation not in SUPPORTED_OPERATIONS or context.operation is not task.operation:
            raise CursorError(CursorFailure.UNSUPPORTED_OPERATION)
        if RESERVED_PARAMETERS.intersection(task.parameters):
            raise CursorError(CursorFailure.PARAMETER_OVERRIDE_REJECTED)

        config = self._config
        check_executable(config.executable)
        try:
            prompt = build_prompt(task, context)
        except ValueError:
            raise CursorError(CursorFailure.PROMPT_TOO_LARGE) from None
        request = self.build_request(task, context, prompt)
        result = self._runner.run(request, self._cancel)  # exactly once: no retries
        return self._parser.parse(result, task, context)

    def build_request(self, task: Task, context: ExecutionContext, prompt: str) -> ProcessRequest:
        config = self._config
        # The engine's limit always wins: the task can only shorten it, never extend it.
        timeout = min(config.timeout_seconds, context.timeout_seconds)
        try:
            validate_executable(config.executable)
        except ProcessSpecError:
            raise CursorError(CursorFailure.UNAUTHORIZED_EXECUTABLE) from None
        try:
            return ProcessRequest(
                argv=build_command(config, prompt),
                cwd=config.working_directory,
                env=minimal_environment(config.env_passthrough, self._environ, FIXED_ENVIRONMENT),
                timeout_seconds=timeout,
                max_stdout_bytes=config.max_stdout_bytes,
                max_stderr_bytes=config.max_stderr_bytes,
            )
        except ProcessSpecError:
            # e.g. the working directory disappeared after the configuration was loaded
            raise CursorError(CursorFailure.PROCESS_FAILED) from None
