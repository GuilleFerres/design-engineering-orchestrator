"""Bounded execution of one external process (see ADR-013).

This is the only module of the package allowed to start processes. It is **not a sandbox**: it
controls how a process is started, how long it runs, and how much output is read, but not what
the process does with the permissions of the user who runs it.

Guarantees, on every platform:

* commands are argument lists; ``shell=True`` is never used;
* the executable must be an absolute path to an existing executable file;
* the working directory must be an absolute path to an existing directory;
* the environment is exactly the mapping given (nothing is inherited implicitly);
* stdin is closed; stdout and stderr are read concurrently by two threads, so a process that
  fills one pipe while the other is idle cannot deadlock the runner;
* at most ``max_*_bytes`` are kept per stream; exceeding a limit stops the process;
* the timeout is enforced by the runner, and cancellation via ``threading.Event`` is honoured;
* the process is run once: there are no retries.

Termination of descendants:

* POSIX: the process starts in a new session (``start_new_session``); on timeout, cancellation,
  or output overflow the whole process group receives SIGTERM and, after a short grace period,
  SIGKILL. Descendants that create their own session escape the group (documented limitation).
* Windows: the process starts in a new process group and only the direct child is killed;
  descendants may survive (documented limitation; Job Objects are planned for phase 5).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import IO, Protocol

READ_CHUNK_BYTES = 64 * 1024
POLL_INTERVAL_SECONDS = 0.02
TERMINATE_GRACE_SECONDS = 2.0
READER_JOIN_SECONDS = 2.0
MAX_OUTPUT_LIMIT_BYTES = 64 * 1024 * 1024


class ProcessSpecError(ValueError):
    """The request is unsafe or invalid; no process was started."""


class ProcessOutcome(str, Enum):
    EXITED = "EXITED"
    TIMED_OUT = "TIMED_OUT"
    CANCELLED = "CANCELLED"
    OUTPUT_LIMIT_EXCEEDED = "OUTPUT_LIMIT_EXCEEDED"
    START_FAILED = "START_FAILED"


@dataclass(frozen=True)
class ProcessRequest:
    argv: tuple[str, ...]
    cwd: Path
    env: Mapping[str, str]
    timeout_seconds: float
    max_stdout_bytes: int
    max_stderr_bytes: int

    def __post_init__(self) -> None:
        validate_request(self)


@dataclass(frozen=True)
class ProcessResult:
    outcome: ProcessOutcome
    returncode: int | None
    stdout: bytes
    stderr: bytes
    stdout_exceeded: bool = False
    stderr_exceeded: bool = False
    duration_seconds: float = 0.0
    start_error: str | None = None


class ProcessRunner(Protocol):
    """Runs one validated request. Implementations must never retry."""

    def run(
        self, request: ProcessRequest, cancel: threading.Event | None = None
    ) -> ProcessResult: ...


def validate_executable(path: str) -> Path:
    """Return ``path`` if it is an absolute path to an executable regular file."""
    if not isinstance(path, str) or not path or "\x00" in path:
        raise ProcessSpecError("executable must be a non-empty string")
    candidate = Path(path)
    if not candidate.is_absolute():
        raise ProcessSpecError("executable must be an absolute path")
    if not candidate.is_file():
        raise ProcessSpecError("executable does not exist or is not a file")
    if not os.access(candidate, os.X_OK):
        raise ProcessSpecError("executable is not executable")
    return candidate


def validate_request(request: ProcessRequest) -> None:
    if not isinstance(request.argv, tuple) or not request.argv:
        raise ProcessSpecError("argv must be a non-empty tuple")
    if not all(isinstance(arg, str) and "\x00" not in arg for arg in request.argv):
        raise ProcessSpecError("every argument must be a string without NUL bytes")
    validate_executable(request.argv[0])
    cwd = request.cwd
    if not isinstance(cwd, Path) or not cwd.is_absolute():
        raise ProcessSpecError("working directory must be an absolute path")
    if not cwd.is_dir():
        raise ProcessSpecError("working directory does not exist")
    for key, value in request.env.items():
        if not isinstance(key, str) or not isinstance(value, str) or "=" in key or not key:
            raise ProcessSpecError("environment must map names to string values")
    if not 0 < request.timeout_seconds <= 3600:
        raise ProcessSpecError("timeout must be between 0 and 3600 seconds")
    for name in ("max_stdout_bytes", "max_stderr_bytes"):
        limit = getattr(request, name)
        if not isinstance(limit, int) or not 0 < limit <= MAX_OUTPUT_LIMIT_BYTES:
            raise ProcessSpecError(f"{name} must be between 1 and {MAX_OUTPUT_LIMIT_BYTES}")


@dataclass
class _Capture:
    limit: int
    overflow: threading.Event
    chunks: list[bytes] = field(default_factory=list)
    size: int = 0
    exceeded: bool = False

    def feed(self, data: bytes) -> None:
        room = self.limit - self.size
        if room > 0:
            kept = data[:room]
            self.chunks.append(kept)
            self.size += len(kept)
        if len(data) > max(room, 0):
            # Keep draining (discarding) so the writer never blocks, and ask for termination.
            self.exceeded = True
            self.overflow.set()

    def value(self) -> bytes:
        return b"".join(self.chunks)


def _drain(stream: IO[bytes], capture: _Capture) -> None:
    try:
        while True:
            data = stream.read1(READ_CHUNK_BYTES)  # type: ignore[attr-defined]
            if not data:
                break
            capture.feed(data)
    except (OSError, ValueError):
        pass
    finally:
        try:
            stream.close()
        except OSError:
            pass


class SubprocessRunner:
    """``ProcessRunner`` built on ``subprocess.Popen`` (standard library only)."""

    def __init__(self, *, monotonic=time.monotonic, grace_seconds: float = TERMINATE_GRACE_SECONDS):
        self._monotonic = monotonic
        self._grace = grace_seconds

    def run(self, request: ProcessRequest, cancel: threading.Event | None = None) -> ProcessResult:
        validate_request(request)
        started = self._monotonic()
        if cancel is not None and cancel.is_set():
            # Cancelled before start: no process is created at all.
            return ProcessResult(ProcessOutcome.CANCELLED, None, b"", b"")
        kwargs: dict = {}
        if os.name == "posix":
            kwargs["start_new_session"] = True
        else:  # pragma: no cover - exercised only on Windows
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        try:
            process = subprocess.Popen(  # noqa: S603 - argv list, shell=False, validated executable
                list(request.argv),
                cwd=str(request.cwd),
                env=dict(request.env),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                close_fds=True,
                **kwargs,
            )
        except OSError as exc:
            return ProcessResult(
                ProcessOutcome.START_FAILED,
                None,
                b"",
                b"",
                duration_seconds=self._monotonic() - started,
                start_error=type(exc).__name__,
            )

        overflow = threading.Event()
        out = _Capture(request.max_stdout_bytes, overflow)
        err = _Capture(request.max_stderr_bytes, overflow)
        readers = [
            threading.Thread(target=_drain, args=(process.stdout, out), daemon=True),
            threading.Thread(target=_drain, args=(process.stderr, err), daemon=True),
        ]
        for reader in readers:
            reader.start()

        outcome = ProcessOutcome.EXITED
        deadline = started + request.timeout_seconds
        while process.poll() is None:
            if overflow.is_set():
                outcome = ProcessOutcome.OUTPUT_LIMIT_EXCEEDED
            elif cancel is not None and cancel.is_set():
                outcome = ProcessOutcome.CANCELLED
            elif self._monotonic() >= deadline:
                outcome = ProcessOutcome.TIMED_OUT
            if outcome is not ProcessOutcome.EXITED:
                self._terminate(process)
                break
            time.sleep(POLL_INTERVAL_SECONDS)

        if os.name == "posix":
            # The direct child may have exited while descendants still hold the pipes.
            _signal_group(process.pid, signal.SIGKILL)
        for reader in readers:
            reader.join(READER_JOIN_SECONDS)
        if outcome is ProcessOutcome.EXITED and overflow.is_set():
            outcome = ProcessOutcome.OUTPUT_LIMIT_EXCEEDED
        return ProcessResult(
            outcome=outcome,
            returncode=process.returncode,
            stdout=out.value(),
            stderr=err.value(),
            stdout_exceeded=out.exceeded,
            stderr_exceeded=err.exceeded,
            duration_seconds=self._monotonic() - started,
        )

    def _terminate(self, process: subprocess.Popen) -> None:
        if os.name == "posix":
            _signal_group(process.pid, signal.SIGTERM)
        else:  # pragma: no cover - Windows: only the direct child is terminated
            process.terminate()
        try:
            process.wait(self._grace)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                _signal_group(process.pid, signal.SIGKILL)
            else:  # pragma: no cover
                process.kill()
            process.wait()


def _signal_group(pid: int, signum: int) -> None:
    try:
        os.killpg(pid, signum)
    except (ProcessLookupError, PermissionError):
        pass


def minimal_environment(
    names: Sequence[str], source: Mapping[str, str] | None = None, extra: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Copy only ``names`` from ``source`` (default ``os.environ``), plus fixed ``extra`` values."""
    environ = os.environ if source is None else source
    env = {name: environ[name] for name in names if name in environ}
    env.update(extra or {})
    return env


PLATFORM_NOTES = {
    "posix": "process group terminated (SIGTERM, then SIGKILL)",
    "nt": "only the direct child is terminated; descendants may survive",
}


def platform_note() -> str:
    return PLATFORM_NOTES.get(os.name, f"unsupported platform {sys.platform}: direct child only")
