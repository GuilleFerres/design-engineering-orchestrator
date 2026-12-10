"""``design-orchestrator`` command-line interface.

stdout carries exactly one JSON document per command (``--help`` and ``--version`` print text);
diagnostics go to stderr. Exit codes are documented in ``docs/cli.md``.
"""

from __future__ import annotations

import argparse
import functools
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from . import __version__
from .adapters.cursor import BlockedProcessRunner, CursorAdapter, CursorConfigError, load_cursor_config
from .adapters.cursor.diagnostics import diagnose
from .adapters.figma import FigmaSimAdapter
from .adapters.mock import MockAdapter
from .adapters.process import SubprocessRunner
from .adapters.registry import AdapterRegistry
from .contracts.enums import ErrorCode, TaskState
from .contracts.models import ErrorDetail, TaskResult
from .contracts.parsing import parse_approval, parse_task
from .core.config import ConfigError, load_config
from .core.engine import Engine
from .core.evidence import EvidenceError, FileApprovalLedger, FileEvidenceStore
from .orchestration import LimitsError, PlanRunner, load_limits, parse_plan
from .orchestration.runner import REVIEW_REASONS, PlanStateError
from .orchestration import approvals as orchestration_approvals
from .orchestration.store import RUN_ID_PATTERN, RecordExists, StateCorrupt
from .security.approvals import InMemoryApprovalProvider
from .workflows import DEFAULT_ADAPTER, WorkflowInputError, build_plan, list_workflows
from .workflows.catalogs import all_catalogs, load_catalog

EXIT_OK = 0
EXIT_INTERNAL = 1
EXIT_USAGE = 2
EXIT_INVALID_INPUT = 3
EXIT_BLOCKED = 4
EXIT_FAILED = 5
EXIT_REQUIRES_REVIEW = 6

MAX_INPUT_BYTES = 1024 * 1024
_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
INPUT_ERROR_CODES = {ErrorCode.INVALID_TASK, ErrorCode.UNSUPPORTED_CONTRACT_VERSION}


class InputError(Exception):
    pass


class ConfigInputError(Exception):
    """A configuration file given on the command line is invalid. Nothing was executed."""

    def __init__(self, message: str, errors: Sequence[ErrorDetail]) -> None:
        super().__init__(message)
        self.errors = tuple(errors)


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
        config = load_config(Path(args.config), _optional_path(args.global_config), catalogs=load_catalog, known_catalogs=all_catalogs())
    except ConfigError as exc:
        _diag("configuration is invalid", err)
        _emit({"valid": False, "errors": _errors(exc.errors)}, out)
        return EXIT_INVALID_INPUT
    _emit({"valid": True, "effective_config": config.to_dict(), "errors": []}, out)
    return EXIT_OK


def _cmd_run(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        config = load_config(Path(args.config), _optional_path(args.global_config), catalogs=load_catalog, known_catalogs=all_catalogs())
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

    try:
        registry, _ = _build_registry(args, err)
    except ConfigInputError as exc:
        _diag(f"{exc}; nothing was executed", err)
        _emit({"errors": _errors(exc.errors)}, out)
        return EXIT_INVALID_INPUT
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



# ---------------------------------------------------------------------- orchestration commands
#
# Generic commands for any orchestrator (person, script, or AI agent). None of them grants a
# permission: tasks still go through the engine, which authorizes each one (ADR-017, ADR-018).

ADAPTER_EXECUTION = {
    "mock": "simulated: no process, no network, no external change",
    "cursor": "blocked: real execution is disabled; only simulations and diagnostics exist",
    "figma-sim": "simulated: a local JSON fixture stands in for a Figma file; no network, no real Figma",
}


def _state_errors(handler):
    """Answer unreadable or corrupt orchestration state with one JSON document, never a traceback.

    ``state_corrupt`` (exit 6): a record exists but is truncated, invalid, or inconsistent; a
    person must review it, nothing is skipped or rebuilt. ``state_unavailable`` (exit 1): the
    state cannot be read or written at all (permissions, I/O). Messages never carry record content.
    """

    @functools.wraps(handler)
    def wrapper(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
        try:
            return handler(args, out, err, stdin)
        except StateCorrupt as exc:
            reason, code, review = "state_corrupt", EXIT_REQUIRES_REVIEW, True
            message = str(exc)
        except EvidenceError as exc:
            reason, code, review = "state_unavailable", EXIT_INTERNAL, False
            message = str(exc)
        except Exception as exc:  # noqa: BLE001 - one JSON document, never a traceback
            reason, code, review = "internal_error", EXIT_INTERNAL, True
            message = f"internal error ({type(exc).__name__})"
        _diag(f"{reason}: {message}; nothing was executed", err)
        _emit(
            {
                "reason": reason,
                "review_required": review,
                "errors": _errors([ErrorDetail(ErrorCode.EVIDENCE_ERROR, message)]),
            },
            out,
        )
        return code

    return wrapper


def _build_registry(args: argparse.Namespace, err: TextIO) -> tuple[AdapterRegistry, list[str]]:
    """Register the simulated adapter and, on request, the Cursor adapter with execution BLOCKED."""
    registry = AdapterRegistry()
    registry.register(MockAdapter())
    ids = ["mock"]
    adapter_config = getattr(args, "adapter_config", None)
    if adapter_config:
        try:
            cursor_config = load_cursor_config(Path(adapter_config))
        except CursorConfigError as exc:
            raise ConfigInputError("Cursor adapter configuration is invalid", exc.errors) from None
        # Real execution stays blocked: the runner never starts a process (SECURITY.md).
        registry.register(CursorAdapter(cursor_config, BlockedProcessRunner()))
        ids.append("cursor")
        _diag("Cursor adapter registered with real execution BLOCKED", err)
    figma_fixture = getattr(args, "figma_fixture", None)
    if figma_fixture:
        try:
            registry.register(FigmaSimAdapter.from_file(Path(figma_fixture)))
        except ValueError as exc:
            raise ConfigInputError(
                "Figma fixture is invalid", [ErrorDetail(ErrorCode.INVALID_CONFIG, str(exc))]
            ) from None
        ids.append("figma-sim")
        _diag("figma-sim registered: SIMULATED, writes change only the local fixture file", err)
    return registry, ids


def _orchestration(args: argparse.Namespace, err: TextIO):
    """Load config, adapters, and limits. Raises ConfigInputError; never searches for files."""
    try:
        config = load_config(Path(args.config), _optional_path(args.global_config), catalogs=load_catalog, known_catalogs=all_catalogs())
    except ConfigError as exc:
        raise ConfigInputError("configuration is invalid", exc.errors) from None
    registry, ids = _build_registry(args, err)
    try:
        limits = load_limits(_optional_path(args.limits), config)
    except LimitsError as exc:
        raise ConfigInputError("orchestration limits are invalid", exc.errors) from None
    return config, registry, ids, limits


def _load_plan(source: str, stdin: TextIO):
    return parse_plan(_read_json(source, stdin))


def _invalid_input(out: TextIO, err: TextIO, message: str, errors: Sequence[ErrorDetail]) -> int:
    _diag(f"{message}; nothing was executed", err)
    _emit({"errors": _errors(errors)}, out)
    return EXIT_INVALID_INPUT


def _plan_or_exit(args, out, err, stdin):
    try:
        parsed = _load_plan(args.plan, stdin)
    except InputError as exc:
        return None, _invalid_input(out, err, str(exc), [ErrorDetail(ErrorCode.INVALID_TASK, str(exc))])
    if not parsed.ok:
        return None, _invalid_input(out, err, "plan is invalid", parsed.errors)
    return parsed.value, None


def _cmd_capabilities(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        config, registry, ids, limits = _orchestration(args, err)
    except ConfigInputError as exc:
        return _invalid_input(out, err, str(exc), exc.errors)
    adapters = []
    for adapter_id in ids:
        caps = registry.get(adapter_id).capabilities()
        adapters.append(
            {
                "adapter_id": adapter_id,
                "operations": sorted(op.value for op in caps.operations),
                "resource_types": sorted(caps.resource_types),
                "execution": ADAPTER_EXECUTION[adapter_id],
                "configured_for_project": adapter_id == config.adapter,
            }
        )
    _emit(
        {
            "project": config.to_dict(),
            "adapters": adapters,
            "orchestration_limits": limits.to_dict(),
            "approvals": "local and SIMULATED: decided by a person with decide-approval; no identity is verified",
            "evidence_root": str(config.evidence_root),
        },
        out,
    )
    return EXIT_OK


def _cmd_validate_plan(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        config, registry, _, limits = _orchestration(args, err)
    except ConfigInputError as exc:
        return _invalid_input(out, err, str(exc), exc.errors)
    plan, code = _plan_or_exit(args, out, err, stdin)
    if plan is None:
        return code
    check = PlanRunner(config, registry, limits).check_plan(plan)
    document = check.to_dict()
    document["valid"] = True
    _emit(document, out)
    return EXIT_OK if check.authorized else EXIT_BLOCKED


def _cmd_plan_status(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        config, registry, _, limits = _orchestration(args, err)
    except ConfigInputError as exc:
        return _invalid_input(out, err, str(exc), exc.errors)
    plan, code = _plan_or_exit(args, out, err, stdin)
    if plan is None:
        return code
    _emit(PlanRunner(config, registry, limits).status(plan), out)
    return EXIT_OK


def _cmd_run_step(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        config, registry, _, limits = _orchestration(args, err)
    except ConfigInputError as exc:
        return _invalid_input(out, err, str(exc), exc.errors)
    plan, code = _plan_or_exit(args, out, err, stdin)
    if plan is None:
        return code
    report = PlanRunner(config, registry, limits).run_step(plan, args.step)
    _emit(report.to_dict(), out)
    _diag(f"next_action: {report.next_action} ({report.reason})", err)
    if report.reason == "record_failed":
        # After dispatch it ran (or may have) and its outcome is not recorded; before it,
        # nothing was dispatched.
        return EXIT_REQUIRES_REVIEW if report.submitted else EXIT_BLOCKED
    if report.result is not None:
        return _exit_for(report.result)
    if report.reason == "unknown_step":
        return EXIT_INVALID_INPUT
    if report.reason == "state_unavailable":
        return EXIT_INTERNAL
    if report.reason in REVIEW_REASONS:
        return EXIT_REQUIRES_REVIEW  # state_corrupt, outcome_unknown
    return EXIT_BLOCKED


def _cmd_request_approval(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        config, registry, _, limits = _orchestration(args, err)
    except ConfigInputError as exc:
        return _invalid_input(out, err, str(exc), exc.errors)
    plan, code = _plan_or_exit(args, out, err, stdin)
    if plan is None:
        return code
    runner = PlanRunner(config, registry, limits)
    check = runner.check_plan(plan)
    if not check.authorized:
        _emit({"errors": _errors(list(check.errors) + [e for s in check.steps for e in s.errors])}, out)
        _diag("the plan is not authorized; no approval was requested", err)
        return EXIT_BLOCKED
    try:
        document = runner.request_approval(plan, args.step, args.requested_by)
    except ValueError as exc:
        return _invalid_input(out, err, str(exc), [ErrorDetail(ErrorCode.INVALID_TASK, str(exc), "/step")])
    except PlanStateError as exc:
        _diag(f"{exc}; no approval was requested", err)
        _emit({"reason": exc.reason, "errors": _errors([ErrorDetail(ErrorCode.PERMISSION_DENIED, str(exc))])}, out)
        return EXIT_BLOCKED
    document["how_to_decide"] = (
        "A person runs, in their own terminal: design-orchestrator decide-approval "
        f"{document['request']['request_id']} --config <project config> --approve|--reject --by <name>"
    )
    _emit(document, out)
    return EXIT_OK


def _cmd_decide_approval(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        config = load_config(Path(args.config), _optional_path(args.global_config), catalogs=load_catalog, known_catalogs=all_catalogs())
    except ConfigError as exc:
        return _invalid_input(out, err, "configuration is invalid", exc.errors)
    store = PlanRunner.store_for(config)
    request = store.request(args.request_id) if _ID_PATTERN.match(args.request_id) else None
    if request is None:
        # Name the searched root: a terminal without the project's XDG_STATE_HOME looks elsewhere.
        _diag(
            f"approval request not found; searched in {config.evidence_root} "
            "(check XDG_STATE_HOME and --config match the session that requested it)",
            err,
        )
        return _invalid_input(out, err, "approval request not found", [ErrorDetail(ErrorCode.INVALID_APPROVAL, "approval request not found")])
    if not stdin.isatty():
        # Not a security boundary: it only stops non-interactive callers (SECURITY.md).
        _diag("decide-approval must be run by a person in an interactive terminal", err)
        _emit({"recorded": False, "errors": _errors([ErrorDetail(ErrorCode.INVALID_APPROVAL, "interactive terminal required")])}, out)
        return EXIT_BLOCKED
    decision = orchestration_approvals.APPROVED if args.approve else orchestration_approvals.REJECTED
    for line in _describe_request(request):
        err.write(line + "\n")
    expected = orchestration_approvals.confirmation_code(request)
    verb = "approve" if args.approve else "reject"
    err.write(f"Type the first 12 characters of the task fingerprint to {verb} this task: ")
    err.flush()
    typed = stdin.readline().strip()
    if typed != expected:
        _diag("confirmation does not match; nothing was recorded", err)
        _emit({"recorded": False, "errors": _errors([ErrorDetail(ErrorCode.INVALID_APPROVAL, "confirmation does not match")])}, out)
        return EXIT_BLOCKED
    try:
        record = orchestration_approvals.build_decision(request, decision=decision, decided_by=args.by, now=_utc_now())
        store.record_decision(request["request_id"], record)
    except orchestration_approvals.ApprovalDecisionError as exc:
        _emit({"recorded": False, "errors": _errors([ErrorDetail(ErrorCode.INVALID_APPROVAL, str(exc))])}, out)
        return EXIT_BLOCKED
    except RecordExists:
        _emit({"recorded": False, "errors": _errors([ErrorDetail(ErrorCode.INVALID_APPROVAL, "this request was already decided")])}, out)
        return EXIT_BLOCKED
    _emit({"recorded": True, "decision": record}, out)
    return EXIT_OK


_UNPRINTABLE = frozenset({"Cc", "Cf", "Cs", "Co", "Zl", "Zp"})


def _printable(value: Any) -> str:
    """Show ``value`` with control, invisible, and bidi characters escaped (\\x1b, \\u202e).

    The approval screen is what a person decides from: text that comes from a plan or a task
    must not be able to hide or fake lines on their terminal.
    """
    text = str(value)
    return "".join(
        (f"\\x{ord(c):02x}" if ord(c) < 0x100 else f"\\u{ord(c):04x}")
        if unicodedata.category(c) in _UNPRINTABLE
        else c
        for c in text
    )


def _describe_request(request: dict[str, Any]) -> list[str]:
    raw = ("resources", "risks", "shared_resources")
    request = {key: (value if key in raw else _printable(value)) for key, value in request.items()}
    resources = ", ".join(f"{_printable(r['type'])}:{_printable(r['id'])}" for r in request["resources"])
    shared = ", ".join(f"{_printable(r['type'])}:{_printable(r['id'])}" for r in request.get("shared_resources") or [])
    lines = [
        "APPROVAL REQUEST (local, simulated: no identity is verified)",
        f"  project:      {request['project_id']}",
        f"  plan / step:  {request['plan_id']} / {request['step_id']}",
        f"  task:         {request['task_id']}",
        f"  objective:    {request['objective']}",
        f"  operation:    {request['operation']} via {request['adapter']}",
        f"  resources:    {resources}",
        *([f"  SHARED:       {shared} (used beyond this resource)"] if shared else []),
        f"  expected:     {request['expected_changes']}",
        f"  fingerprint:  {request['task_fingerprint']}",
        f"  valid until:  {request['expires_at']} (approval lasts {request['approval_ttl_seconds']}s)",
        "  risks:",
    ]
    lines.extend(f"    - {_printable(risk)}" for risk in request["risks"])
    return lines


def _cmd_show_evidence(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    try:
        config = load_config(Path(args.config), _optional_path(args.global_config), catalogs=load_catalog, known_catalogs=all_catalogs())
    except ConfigError as exc:
        return _invalid_input(out, err, "configuration is invalid", exc.errors)
    if not RUN_ID_PATTERN.match(args.run_id):
        message = "run id must be 32 lowercase hexadecimal characters"
        return _invalid_input(out, err, message, [ErrorDetail(ErrorCode.EVIDENCE_ERROR, message)])
    document = PlanRunner.store_for(config).run_evidence(args.run_id)
    if document is None:
        return _invalid_input(out, err, "no evidence for that run in this project", [ErrorDetail(ErrorCode.EVIDENCE_ERROR, "evidence not found")])
    _emit({"project_id": config.project_id, "evidence": document}, out)
    return EXIT_OK


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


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
        description="Deterministic, agent-agnostic task engine (simulated adapters; the Cursor CLI "
        "adapter is registered only on request, with real execution blocked, and 'figma-sim' only "
        "with --figma-fixture).",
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
    run.add_argument("--figma-fixture", help=FIGMA_FIXTURE_HELP)
    run.set_defaults(handler=_cmd_run)

    doctor = commands.add_parser(
        "cursor-doctor",
        help="diagnose the Cursor CLI installation (runs only --version and --help)",
    )
    doctor.add_argument("--adapter-config", required=True, help="Cursor adapter configuration (TOML)")
    doctor.set_defaults(handler=_cmd_cursor_doctor)

    def orchestration_options(command: argparse.ArgumentParser, *, adapters: bool = True) -> None:
        command.add_argument("--config", required=True, help="project configuration (TOML)")
        command.add_argument("--global-config", help="optional global configuration (TOML)")
        if adapters:
            command.add_argument("--limits", help="orchestration limits (TOML); built-in defaults if omitted")
            command.add_argument(
                "--adapter-config",
                help="Cursor adapter configuration (TOML); registers 'cursor' with real execution blocked",
            )
            command.add_argument("--figma-fixture", help=FIGMA_FIXTURE_HELP)

    capabilities = commands.add_parser(
        "capabilities", help="show the project, adapters, limits, and evidence location (read-only)"
    )
    orchestration_options(capabilities)
    capabilities.set_defaults(handler=_state_errors(_cmd_capabilities))

    validate_plan = commands.add_parser(
        "validate-plan", help="validate a plan and preview the authorization of each step (runs nothing)"
    )
    validate_plan.add_argument("plan", nargs="?", default="-", help="plan JSON file, or - for stdin")
    orchestration_options(validate_plan)
    validate_plan.set_defaults(handler=_state_errors(_cmd_validate_plan))

    run_step = commands.add_parser("run-step", help="submit one plan step to the engine (never retries)")
    run_step.add_argument("plan", help="plan JSON file")
    run_step.add_argument("--step", required=True, help="step_id to run")
    orchestration_options(run_step)
    run_step.set_defaults(handler=_state_errors(_cmd_run_step))

    plan_status = commands.add_parser("plan-status", help="show recorded attempts, approvals, and the next runnable step")
    plan_status.add_argument("plan", help="plan JSON file")
    orchestration_options(plan_status)
    plan_status.set_defaults(handler=_state_errors(_cmd_plan_status))

    request = commands.add_parser("request-approval", help="record an approval request for a person (grants nothing)")
    request.add_argument("plan", help="plan JSON file")
    request.add_argument("--step", required=True, help="step_id that needs an approval")
    request.add_argument("--requested-by", default="orchestrator", help="who asks (default: orchestrator)")
    orchestration_options(request)
    request.set_defaults(handler=_state_errors(_cmd_request_approval))

    decide = commands.add_parser(
        "decide-approval", help="a PERSON accepts or rejects a request in an interactive terminal (simulated)"
    )
    decide.add_argument("request_id", help="request id from request-approval")
    choice = decide.add_mutually_exclusive_group(required=True)
    choice.add_argument("--approve", action="store_true", help="accept the request")
    choice.add_argument("--reject", action="store_true", help="reject the request")
    decide.add_argument("--by", required=True, help="name of the person deciding")
    orchestration_options(decide, adapters=False)
    decide.set_defaults(handler=_state_errors(_cmd_decide_approval))

    evidence = commands.add_parser("show-evidence", help="show the evidence of one run of this project (read-only)")
    evidence.add_argument("run_id", help="run id (32 hexadecimal characters)")
    orchestration_options(evidence, adapters=False)
    evidence.set_defaults(handler=_state_errors(_cmd_show_evidence))

    workflows = commands.add_parser("list-workflows", help="list the available workflows (read-only)")
    workflows.set_defaults(handler=_cmd_list_workflows)

    plan = commands.add_parser(
        "build-plan", help="generate the plan of a workflow (grants nothing, runs nothing)"
    )
    plan.add_argument("--workflow", required=True, help="workflow id (see list-workflows)")
    plan.add_argument("--project-id", required=True, help="project_id of the plan and its tasks")
    plan.add_argument("--adapter", default=DEFAULT_ADAPTER, help=f"adapter of the tasks (default: {DEFAULT_ADAPTER})")
    plan.add_argument(
        "--input", action="append", default=[], metavar="NAME=VALUE",
        help="workflow input, always taken as text; repeat for each one",
    )
    plan.add_argument(
        "--input-json", action="append", default=[], metavar="NAME=JSON",
        help="workflow input given as a JSON string, number or boolean (for example value=8 or value=true)",
    )
    plan.set_defaults(handler=_cmd_build_plan)
    return parser


# ---------------------------------------------------------------------- workflows (ADR-020)

FIGMA_FIXTURE_HELP = (
    "local JSON fixture for the SIMULATED 'figma-sim' adapter; simulated writes change this file"
)


def _cmd_list_workflows(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    _emit({"workflows": list_workflows()}, out)
    return EXIT_OK


def _reject_constant(token: str) -> Any:
    raise ValueError(f"non-finite number {token}")


def _json_scalar(name: str, raw: str) -> tuple[Any, str | None]:
    """Parse one --input-json value; only a JSON string, number or boolean is accepted."""
    try:
        value = json.loads(raw, parse_constant=_reject_constant)
    except ValueError:
        return None, f"input {name} is not valid JSON"
    if not isinstance(value, (str, int, float, bool)):
        return None, f"input {name} must be a JSON string, number or boolean"
    return value, None


def _cmd_build_plan(args: argparse.Namespace, out: TextIO, err: TextIO, stdin: TextIO) -> int:
    inputs: dict[str, Any] = {}
    items = [(item, False) for item in args.input] + [(item, True) for item in args.input_json]
    for item, is_json in items:
        name, sep, value = item.partition("=")
        problem, parsed_value = None, None
        if not sep or not name:
            problem = "inputs are NAME=VALUE"
        elif name in inputs:
            problem = f"input {name} given twice"
        elif is_json:
            parsed_value, problem = _json_scalar(name, value)
        if problem is not None:
            return _invalid_input(out, err, "plan not built", [ErrorDetail(ErrorCode.INVALID_TASK, problem)])
        inputs[name] = parsed_value if is_json else value
    try:
        plan = build_plan(
            args.workflow, inputs, project_id=args.project_id, adapter=args.adapter, now=datetime.now(timezone.utc)
        )
    except WorkflowInputError as exc:
        return _invalid_input(out, err, "plan not built", [ErrorDetail(ErrorCode.INVALID_TASK, str(exc))])
    parsed = parse_plan(plan)
    if not parsed.ok:
        return _invalid_input(out, err, "plan not built", parsed.errors)
    _diag("plan generated; it grants nothing: validate-plan and run-step still authorize each task", err)
    _emit(plan, out)
    return EXIT_OK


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
