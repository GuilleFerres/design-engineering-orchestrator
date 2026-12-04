"""``design-orchestrator`` command-line interface.

stdout carries exactly one JSON document per command (``--help`` and ``--version`` print text);
diagnostics go to stderr. Exit codes are documented in ``docs/cli.md``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .adapters.cursor import BlockedProcessRunner, CursorAdapter, CursorConfigError, load_cursor_config
from .adapters.cursor.diagnostics import diagnose
from .adapters.mock import MockAdapter
from .adapters.process import SubprocessRunner
from .adapters.registry import AdapterRegistry
from .contracts.enums import ErrorCode, TaskState
from .contracts.models import ErrorDetail, TaskResult
from .contracts.parsing import parse_approval, parse_task
from .core.config import ConfigError, load_config
from .core.engine import Engine
from .core.evidence import FileApprovalLedger, FileEvidenceStore
from .security.approvals import InMemoryApprovalProvider

EXIT_OK = 0
EXIT_INTERNAL = 1
EXIT_USAGE = 2
EXIT_INVALID_INPUT = 3
EXIT_BLOCKED = 4
EXIT_FAILED = 5
EXIT_REQUIRES_REVIEW = 6

MAX_INPUT_BYTES = 1024 * 1024
INPUT_ERROR_CODES = {ErrorCode.INVALID_TASK, ErrorCode.UNSUPPORTED_CONTRACT_VERSION}


class InputError(Exception):
    pass


def _emit(document: dict[str, Any], stream: TextIO) -> None:
    stream.write(json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _diag(message: str, stream: TextIO) -> None:
    stream.write(f"design-orchestrator: {message}\n")


def _read_json(source: str, stdin: TextIO) -> Any:
    """Read a JSON document from a path or ``-`` (stdin). Raises InputError."""
    try:
        if source == "-":
            text = stdin.read(MAX_INPUT_BYTES + 1)
        else:
            with open(source, encoding="utf-8") as handle:
                text = handle.read(MAX_INPUT_BYTES + 1)
    except OSError as exc:
        raise InputError(f"cannot read {source}: {exc.strerror}") from None
    except UnicodeDecodeError:
        raise InputError(f"{source} is not UTF-8 text") from None
    if len(text) > MAX_INPUT_BYTES:
        raise InputError(f"{source} exceeds {MAX_INPUT_BYTES} bytes")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{source} is not valid JSON (line {exc.lineno})") from None


def _errors(errors: Sequence[ErrorDetail]) -> list[dict[str, str]]:
    return [error.to_dict() for error in errors]


# ---------------------------------------------------------------------- commands


def _cmd_validate_task(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        document = _read_json(args.task, stdin)
    except InputError as exc:
        _diag(str(exc), err)
        _emit({"valid": False, "errors": _errors([ErrorDetail(ErrorCode.INVALID_TASK, str(exc))])}, out)
        return EXIT_INVALID_INPUT
    parsed = parse_task(document)
    if not parsed.ok:
        _emit({"valid": False, "errors": _errors(parsed.errors)}, out)
        return EXIT_INVALID_INPUT
    task = parsed.value
    assert task is not None
    _emit({"valid": True, "task_id": task.task_id, "fingerprint": task.fingerprint(), "errors": []}, out)
    return EXIT_OK


def _cmd_validate_config(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        config = load_config(Path(args.config), _optional_path(args.global_config))
    except ConfigError as exc:
        _diag("configuration is invalid", err)
        _emit({"valid": False, "errors": _errors(exc.errors)}, out)
        return EXIT_INVALID_INPUT
    _emit({"valid": True, "effective_config": config.to_dict(), "errors": []}, out)
    return EXIT_OK


def _cmd_run(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        config = load_config(Path(args.config), _optional_path(args.global_config))
    except ConfigError as exc:
        _diag("configuration is invalid; nothing was executed", err)
        _emit({"errors": _errors(exc.errors)}, out)
        return EXIT_INVALID_INPUT

    if args.approvals == "-" and args.task == "-":
        _diag("the task and --approvals cannot both be read from stdin", err)
        return EXIT_USAGE

    ledger = FileApprovalLedger(config.evidence_root, config.project_id)
    approvals = InMemoryApprovalProvider(record_use=ledger.consume)
    if args.approvals:
        try:
            _load_approvals(args.approvals, approvals, stdin)
        except InputError as exc:
            _diag(f"{exc}; nothing was executed", err)
            _emit({"errors": _errors([ErrorDetail(ErrorCode.INVALID_APPROVAL, str(exc))])}, out)
            return EXIT_INVALID_INPUT
        _diag("approvals are SIMULATED: no identity or authentication is verified", err)

    try:
        document = _read_json(args.task, stdin)
    except InputError as exc:
        # The engine still records evidence for the rejected input.
        _diag(str(exc), err)
        document = None

    registry = AdapterRegistry()
    registry.register(MockAdapter())
    if args.adapter_config:
        try:
            cursor_config = load_cursor_config(Path(args.adapter_config))
        except CursorConfigError as exc:
            _diag("Cursor adapter configuration is invalid; nothing was executed", err)
            _emit({"errors": _errors(exc.errors)}, out)
            return EXIT_INVALID_INPUT
        # Real execution stays blocked: the runner never starts a process (SECURITY.md).
        registry.register(CursorAdapter(cursor_config, BlockedProcessRunner()))
        _diag("Cursor adapter registered with real execution BLOCKED", err)
    engine = Engine(config, registry, approvals, FileEvidenceStore(config.evidence_root))
    result = engine.submit(document)
    _emit(result.to_dict(), out)
    if result.evidence_ref:
        _diag(f"evidence: {result.evidence_ref}", err)
    return _exit_for(result)


def _cmd_cursor_doctor(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        cursor_config = load_cursor_config(Path(args.adapter_config))
    except CursorConfigError as exc:
        _diag("Cursor adapter configuration is invalid", err)
        _emit({"adapter": "cursor", "ok": False, "errors": _errors(exc.errors)}, out)
        return EXIT_INVALID_INPUT
    _diag("running local --version and --help only; no inference, no authentication", err)
    report = diagnose(cursor_config, SubprocessRunner())
    _emit(report.to_dict(), out)
    return EXIT_OK if report.ok else EXIT_FAILED


def _load_approvals(source: str, provider: InMemoryApprovalProvider, stdin: TextIO) -> None:
    document = _read_json(source, stdin)
    if not isinstance(document, list):
        raise InputError("approvals file must contain a JSON array")
    for index, item in enumerate(document):
        parsed = parse_approval(item)
        if not parsed.ok:
            raise InputError(f"approval {index} is invalid: {parsed.errors[0].message}")
        try:
            provider.add(parsed.value)  # type: ignore[arg-type]
        except ValueError as exc:
            raise InputError(str(exc)) from None


def _exit_for(result: TaskResult) -> int:
    codes = {error.code for error in result.errors}
    if ErrorCode.INTERNAL_ERROR in codes:
        return EXIT_INTERNAL
    if result.status is TaskState.COMPLETED:
        return EXIT_OK
    if result.status is TaskState.BLOCKED:
        return EXIT_BLOCKED
    if result.status is TaskState.REQUIRES_REVIEW:
        return EXIT_REQUIRES_REVIEW
    if codes & INPUT_ERROR_CODES:
        return EXIT_INVALID_INPUT
    return EXIT_FAILED


def _optional_path(value: str | None) -> Path | None:
    return Path(value) if value else None


# ---------------------------------------------------------------------- parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="design-orchestrator",
        description="Deterministic, agent-agnostic task engine (simulated adapter; Cursor CLI adapter "
        "registered only on request, with real execution blocked).",
        epilog="Exit codes: 0 ok, 1 internal error, 2 usage, 3 invalid input, 4 blocked, "
        "5 failed, 6 requires review.",
    )
    parser.add_argument("--version", action="version", version=f"design-orchestrator {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    validate_task = commands.add_parser("validate-task", help="validate a task document")
    validate_task.add_argument("task", nargs="?", default="-", help="task JSON file, or - for stdin")
    validate_task.set_defaults(handler=_cmd_validate_task)

    validate_config = commands.add_parser("validate-config", help="validate and merge configuration")
    validate_config.add_argument("config", help="project configuration (TOML)")
    validate_config.add_argument("--global-config", help="optional global configuration (TOML)")
    validate_config.set_defaults(handler=_cmd_validate_config)

    run = commands.add_parser("run", help="run a task through the engine")
    run.add_argument("task", nargs="?", default="-", help="task JSON file, or - for stdin")
    run.add_argument("--config", required=True, help="project configuration (TOML)")
    run.add_argument("--global-config", help="optional global configuration (TOML)")
    run.add_argument("--approvals", help="JSON array of SIMULATED approvals")
    run.add_argument(
        "--adapter-config",
        help="Cursor adapter configuration (TOML); registers the 'cursor' adapter with real "
        "execution blocked",
    )
    run.set_defaults(handler=_cmd_run)

    doctor = commands.add_parser(
        "cursor-doctor",
        help="diagnose the Cursor CLI installation (runs only --version and --help)",
    )
    doctor.add_argument("--adapter-config", required=True, help="Cursor adapter configuration (TOML)")
    doctor.set_defaults(handler=_cmd_cursor_doctor)
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    stdin: TextIO | None = None,
) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    inp = stdin or sys.stdin
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:  # argparse exits for --help, --version, and usage errors
        return int(exc.code or 0)
    try:
        return args.handler(args, out, err, inp)
    except Exception as exc:  # noqa: BLE001 - never print a traceback with possible secrets
        _diag(f"internal error ({type(exc).__name__})", err)
        return EXIT_INTERNAL


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
