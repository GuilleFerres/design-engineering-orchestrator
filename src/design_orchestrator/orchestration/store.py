"""File-based orchestration state under the evidence root (ADR-018, ADR-019). No database.

Layout, per project, next to the run evidence::

    <root>/<project_id>/plans/<plan_id>/plan.json                 first-run record
    <root>/<project_id>/plans/<plan_id>/attempts/<NNNN>.intent.json  written BEFORE dispatch
    <root>/<project_id>/plans/<plan_id>/attempts/<NNNN>.json         outcome, written after
    <root>/<project_id>/plans/<plan_id>/lock                      advisory lock file (never removed)
    <root>/<project_id>/approvals/requests/<request_id>.json      approval requests
    <root>/<project_id>/approvals/decisions/<request_id>.json     human decisions

Every record is write-once and atomic: the complete document is written to a private temporary
file, flushed to disk, and then linked into place with ``link(2)``, which fails if the name
exists. A crash leaves either no record or a complete one, never a truncated one. The
orchestration interface cannot change or delete what it recorded. This is not tamper-proof
storage: any process running as the same user can edit these files (SECURITY.md).

Records are validated when read. A record that is unreadable, truncated, or inconsistent with
its name raises ``StateCorrupt``: it is never skipped and never rebuilt from guesses.
"""

from __future__ import annotations

import errno
import json
import os
import re
import stat
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ..contracts.enums import ErrorCode, ExecutionStatus, Operation, TaskState, VerificationStatus
from ..contracts.models import parse_timestamp
from ..core.evidence import EvidenceError, safe_path

try:  # POSIX advisory locks; there is no fallback that could break a live holder's lock.
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None  # type: ignore[assignment]

RUN_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")
MAX_RECORD_BYTES = 1024 * 1024
_ATTEMPT_FILE = re.compile(r"^([0-9]{4})(\.intent)?\.json$")
_OPERATIONS = frozenset(op.value for op in Operation)
_STATES = frozenset(state.value for state in TaskState)
_EXECUTION = frozenset(status.value for status in ExecutionStatus)
_VERIFICATION = frozenset(status.value for status in VerificationStatus)
_ERROR_CODES = frozenset(code.value for code in ErrorCode)
_TEMP_FILE = re.compile(r"^\.tmp-.*\.part$")


class RecordExists(Exception):
    """A write-once record already exists."""


class StateCorrupt(EvidenceError):
    """A record exists but is unreadable, truncated, or inconsistent. Requires human review.

    The message names the kind of problem and the record file, never the record's content.
    """


def _fsync_directory(directory: Path) -> None:
    try:
        fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return  # not supported on this platform; the record itself is already on disk
    try:
        os.fsync(fd)
    except OSError as exc:
        if exc.errno not in (errno.EINVAL, errno.ENOTSUP, errno.EBADF):
            raise
    finally:
        os.close(fd)


def write_once(path: Path, document: Mapping[str, Any]) -> None:
    """Atomically create ``path`` with ``document``; raise ``RecordExists`` if it already exists.

    Raises ``EvidenceError`` if the record cannot be written completely; then no record exists.
    """
    payload = json.dumps(dict(document), indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    temp_name: str | None = None
    try:
        fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".part")  # mode 0600
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            # link(2) never replaces an existing name, and does not follow a planted symlink.
            os.link(temp_name, path, follow_symlinks=False)
        except FileExistsError:
            raise RecordExists(path.name) from None
        # The record's directory and the ones above it may have just been created.
        for directory in (path.parent, path.parent.parent, path.parent.parent.parent):
            _fsync_directory(directory)
    except UnicodeError:
        raise EvidenceError("cannot write record: it contains text that cannot be encoded") from None
    except OSError as exc:
        raise EvidenceError(f"cannot write record: {exc.strerror or 'I/O error'}") from None
    finally:
        if temp_name is not None:
            try:
                os.unlink(temp_name)
            except OSError:
                pass


def read_record(path: Path) -> dict[str, Any] | None:
    """Read a JSON record; ``None`` if it does not exist. Never follows a symlink.

    Raises ``StateCorrupt`` for a record that exists but cannot be used (not a regular file,
    too large, not UTF-8, not a JSON object), and ``EvidenceError`` when the file cannot be read
    at all (permissions, I/O). Never blocks on a FIFO planted under a record name.
    """
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if path.is_symlink():
            raise StateCorrupt(f"record {path.name} is a symlink") from None
        if exc.errno == errno.EISDIR:
            raise StateCorrupt(f"record {path.name} is not a regular file") from None
        raise EvidenceError(f"cannot read record {path.name}: {exc.strerror or 'I/O error'}") from None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise StateCorrupt(f"record {path.name} is not a regular file")
        with os.fdopen(fd, "rb") as handle:
            fd = -1
            data = handle.read(MAX_RECORD_BYTES + 1)
    except OSError as exc:
        raise EvidenceError(f"cannot read record {path.name}: {exc.strerror or 'I/O error'}") from None
    finally:
        if fd >= 0:
            os.close(fd)
    if len(data) > MAX_RECORD_BYTES:
        raise StateCorrupt(f"record {path.name} is too large")
    try:
        value = json.loads(data.decode("utf-8"))
    except UnicodeDecodeError:
        raise StateCorrupt(f"record {path.name} is not valid UTF-8") from None
    except (ValueError, RecursionError):  # JSONDecodeError, int-size limit, extreme nesting
        raise StateCorrupt(f"record {path.name} is not valid JSON (truncated or corrupt)") from None
    if not isinstance(value, dict):
        raise StateCorrupt(f"record {path.name} is not a JSON object")
    return value


def _timestamps(record: Mapping[str, Any], name: str, *keys: str) -> None:
    for key in keys:
        try:
            parse_timestamp(record[key])
        except (KeyError, TypeError, ValueError):
            raise StateCorrupt(f"record {name} has an invalid {key}") from None


def _strings(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _resources(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, dict) and set(item) >= {"type", "id"} and isinstance(item["type"], str)
        and isinstance(item["id"], str)
        for item in value
    )


def _require(record: Mapping[str, Any], name: str, fields: Mapping[str, Any]) -> None:
    """Check presence and type of ``fields`` ({key: type or tuple of types or frozenset of values})."""
    for key, expected in fields.items():
        if key not in record:
            raise StateCorrupt(f"record {name} lacks {key}")
        value = record[key]
        if isinstance(expected, frozenset):
            # Only scalars can be members; a list or dict would raise TypeError on hashing.
            ok = isinstance(value, (str, int, float, bool, type(None))) and value in expected
        else:
            ok = isinstance(value, expected) and not (expected is int and isinstance(value, bool))
        if not ok:
            raise StateCorrupt(f"record {name} has an invalid {key}")


_OPTIONAL_STR = (str, type(None))
_INTENT_FIELDS: dict[str, Any] = {
    "attempt": int,
    "plan_id": str,
    "plan_fingerprint": str,
    "step_id": str,
    "task_id": str,
    "task_fingerprint": str,
    "operation": _OPERATIONS,
    "run_id": str,
    "approval_request_id": _OPTIONAL_STR,
    "approval_id": _OPTIONAL_STR,
    "dispatched_at": str,
}
_OUTCOME_FIELDS: dict[str, Any] = {
    "attempt": int,
    "plan_id": str,
    "plan_fingerprint": str,
    "step_id": str,
    "task_id": str,
    "task_fingerprint": str,
    "operation": _OPERATIONS,
    "run_id": str,
    "status": _STATES,
    "execution_status": _EXECUTION,
    "verification_status": _VERIFICATION,
    "error_codes": list,
    "approval_request_id": _OPTIONAL_STR,
    "approval_id": _OPTIONAL_STR,
    "recorded_at": str,
    "next_action": str,
    "reason": str,
}
# Fields an outcome must share with the intent recorded before its dispatch.
_CORRELATED = (
    "plan_id",
    "plan_fingerprint",
    "step_id",
    "task_id",
    "task_fingerprint",
    "operation",
    "run_id",
    "approval_request_id",
)


class OrchestrationStore:
    def __init__(self, root: Path, project_id: str) -> None:
        self.root = root
        self.project_id = project_id

    def _path(self, *components: str) -> Path:
        try:
            return safe_path(self.root, self.project_id, *components)
        except OSError as exc:  # e.g. a permission error while checking a component
            raise EvidenceError(f"cannot access the evidence root: {exc.strerror or 'I/O error'}") from None

    # ------------------------------------------------------------------ plans

    def plan_record(self, plan_id: str) -> dict[str, Any] | None:
        record = read_record(self._path("plans", plan_id, "plan.json"))
        if record is not None:
            _require(record, "plan.json", {"plan_id": str, "plan_fingerprint": str, "started_at": str})
            if record["plan_id"] != plan_id:
                raise StateCorrupt("record plan.json belongs to another plan")
            _timestamps(record, "plan.json", "started_at")
            if not isinstance(record.get("limits_fingerprint"), (str, type(None))):
                raise StateCorrupt("record plan.json has an invalid limits_fingerprint")
        return record

    def begin_plan(self, plan_id: str, record: Mapping[str, Any]) -> dict[str, Any]:
        """Create the first-run record, or return the existing one unchanged."""
        path = self._path("plans", plan_id, "plan.json")
        try:
            write_once(path, record)
        except RecordExists:
            pass
        existing = self.plan_record(plan_id)
        if existing is None:
            raise StateCorrupt("record plan.json disappeared")
        return existing

    def _attempts_dir(self, plan_id: str) -> Path:
        return self._path("plans", plan_id, "attempts", "0000.json").parent

    def attempts(self, plan_id: str) -> list[dict[str, Any]]:
        """Every attempt in order, merging its intent and outcome records.

        An attempt whose intent exists without an outcome has ``outcome_recorded`` False and no
        status: it may or may not have run. Raises ``StateCorrupt`` for any unusable record.
        """
        directory = self._attempts_dir(plan_id)
        try:
            names = os.listdir(directory)
        except FileNotFoundError:
            return []
        except OSError as exc:
            raise EvidenceError(f"cannot list attempts: {exc.strerror}") from None
        intents: dict[int, dict[str, Any]] = {}
        outcomes: dict[int, dict[str, Any]] = {}
        for name in sorted(names):
            match = _ATTEMPT_FILE.match(name)
            if not match:
                if _TEMP_FILE.match(name):
                    continue  # leftover of an interrupted write: never a record
                raise StateCorrupt(f"unexpected file {name!r} among the attempt records")
            number = int(match.group(1))
            record = read_record(directory / name)
            if record is None:
                continue
            is_intent = match.group(2) is not None
            _require(record, name, _INTENT_FIELDS if is_intent else _OUTCOME_FIELDS)
            if record["attempt"] != number or record["plan_id"] != plan_id:
                raise StateCorrupt(f"record {name} does not match its plan or attempt number")
            if not is_intent and not (_strings(record["error_codes"]) and set(record["error_codes"]) <= _ERROR_CODES):
                raise StateCorrupt(f"record {name} has invalid error_codes")
            (intents if is_intent else outcomes)[number] = record
        merged: list[dict[str, Any]] = []
        for number in sorted(set(intents) | set(outcomes)):
            intent, outcome = intents.get(number), outcomes.get(number)
            if intent is not None and outcome is not None:
                if any(intent[key] != outcome[key] for key in _CORRELATED):
                    raise StateCorrupt(f"attempt {number:04d} outcome does not match its intent")
            if outcome is not None:
                # Records written before ADR-019 have an outcome and no intent.
                merged.append({**outcome, "outcome_recorded": True})
            else:
                assert intent is not None
                merged.append(
                    {
                        **intent,
                        "status": None,
                        "execution_status": None,
                        "verification_status": None,
                        "error_codes": [],
                        "next_action": None,
                        "reason": "outcome_unknown",
                        "outcome_recorded": False,
                    }
                )
        if [record["attempt"] for record in merged] != list(range(1, len(merged) + 1)):
            raise StateCorrupt("attempt records are not consecutive")
        return merged

    def record_intent(self, plan_id: str, record: Mapping[str, Any]) -> None:
        """Record, durably, that an attempt is about to be dispatched. Raises on any failure."""
        number = int(record["attempt"])
        write_once(self._path("plans", plan_id, "attempts", f"{number:04d}.intent.json"), record)

    def record_attempt(self, plan_id: str, record: Mapping[str, Any]) -> None:
        """Record the outcome of an attempt (write-once)."""
        number = int(record["attempt"])
        write_once(self._path("plans", plan_id, "attempts", f"{number:04d}.json"), record)

    # ------------------------------------------------------------------ lock

    def _lock_fd(self, plan_id: str) -> int:
        if fcntl is None:  # pragma: no cover - Windows
            raise EvidenceError("plan locking needs POSIX advisory locks; this platform is not supported")
        path = self._path("plans", plan_id, "lock")
        try:
            return os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        except OSError as exc:
            raise EvidenceError(f"cannot open plan lock: {exc.strerror}") from None

    @contextmanager
    def lock(self, plan_id: str) -> Iterator[bool]:
        """Yield True if this caller holds the plan lock, False if someone else does.

        An exclusive ``flock`` on the lock file: the operating system releases it when its
        holder exits or crashes, so an abandoned lock never blocks a plan and a live holder's
        lock is never broken. It does not depend on PIDs, so PID reuse cannot confuse it. The
        file itself is never removed (removing it would let two callers lock different files).
        """
        fd = self._lock_fd(plan_id)
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
                return
            except OSError as exc:
                raise EvidenceError(f"cannot lock plan: {exc.strerror}") from None
            try:
                yield True
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)

    def is_locked(self, plan_id: str) -> bool:
        """True if some caller is running a step of this plan right now."""
        if not self._path("plans", plan_id, "lock").exists():
            return False
        with self.lock(plan_id) as held:
            return not held

    # ------------------------------------------------------------------ approvals

    def request(self, request_id: str) -> dict[str, Any] | None:
        record = read_record(self._path("approvals", "requests", f"{request_id}.json"))
        if record is not None:
            _require(
                record,
                f"{request_id}.json",
                {
                    "request_id": str,
                    "project_id": str,
                    "plan_id": str,
                    "step_id": str,
                    "task_id": str,
                    "task_fingerprint": str,
                    "operation": _OPERATIONS,
                    "resources": list,
                    "requested_by": str,
                    "requested_at": str,
                    "expires_at": str,
                    "approval_ttl_seconds": int,
                    "objective": str,
                    "adapter": str,
                    "expected_changes": str,
                    "risks": list,
                },
            )
            name = f"{request_id}.json"
            if record["request_id"] != request_id or record["project_id"] != self.project_id:
                raise StateCorrupt(f"record {name} does not match its name or project")
            if not _resources(record["resources"]) or not _strings(record["risks"]):
                raise StateCorrupt(f"record {name} has invalid resources or risks")
            if not _resources(record.get("shared_resources", [])):
                raise StateCorrupt(f"record {name} has invalid shared_resources")
            if not isinstance(record.get("limits_fingerprint"), (str, type(None))):
                raise StateCorrupt(f"record {name} has an invalid limits_fingerprint")
            _timestamps(record, name, "requested_at", "expires_at")
        return record

    def create_request(self, request_id: str, document: Mapping[str, Any]) -> dict[str, Any]:
        path = self._path("approvals", "requests", f"{request_id}.json")
        try:
            write_once(path, document)
        except RecordExists:
            pass
        existing = self.request(request_id)
        if existing is None:
            raise StateCorrupt(f"record {request_id}.json disappeared")
        return existing

    def decision(self, request_id: str) -> dict[str, Any] | None:
        record = read_record(self._path("approvals", "decisions", f"{request_id}.json"))
        if record is not None:
            _require(
                record,
                f"decision {request_id}.json",
                {"request_id": str, "decision": frozenset({"approved", "rejected"}), "decided_by": str, "decided_at": str},
            )
            if record["request_id"] != request_id:
                raise StateCorrupt(f"decision {request_id}.json belongs to another request")
            if record["decision"] == "approved" and not isinstance(record.get("approval"), dict):
                raise StateCorrupt(f"decision {request_id}.json approves without an approval document")
            _timestamps(record, f"decision {request_id}.json", "decided_at")
            if record["decision"] == "approved":
                _timestamps(record["approval"], f"decision {request_id}.json", "approved_at", "expires_at")
        return record

    def approval_used(self, approval_id: str) -> bool:
        """True if the engine already consumed this approval (``FileApprovalLedger`` marker)."""
        marker = self._path("approvals-used", approval_id)
        return marker.exists() or marker.is_symlink()

    def record_decision(self, request_id: str, document: Mapping[str, Any]) -> None:
        """Record the one and only decision for a request. Raises ``RecordExists`` otherwise."""
        write_once(self._path("approvals", "decisions", f"{request_id}.json"), document)

    # ------------------------------------------------------------------ evidence (read-only)

    def run_evidence(self, run_id: str) -> dict[str, Any] | None:
        if not RUN_ID_PATTERN.match(run_id):
            raise EvidenceError("run id must be 32 lowercase hexadecimal characters")
        return read_record(self._path("runs", f"{run_id}.json"))
