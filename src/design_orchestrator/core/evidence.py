"""Evidence persistence and structured JSONL logs (see ADR-009).

Layout under the configured evidence root, isolated per project::

    <root>/<project_id>/runs/<run_id>.json   one evidence document per run (atomic writes)
    <root>/<project_id>/events.jsonl          one JSON object per state transition

Only allowlisted fields are written. Every path is built from validated identifiers and
checked to stay inside the root after resolving symlinks.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

from ..contracts.enums import ErrorCode
from ..contracts.models import Evidence
from ..contracts.schemas import validate
from ..security.redaction import sanitize_message

_SAFE_COMPONENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
EVENT_FIELDS = frozenset({"ts", "run_id", "project_id", "event", "from", "to"})


class EvidenceError(Exception):
    """Evidence could not be persisted. Messages never include evidence content."""


class EvidenceStore(Protocol):
    def write_run(self, evidence: Evidence) -> str:
        """Persist ``evidence`` and return a reference to it."""

    def append_event(self, project_id: str, event: Mapping[str, Any]) -> None:
        """Append one structured log event for ``project_id``."""


def safe_path(root: Path, *components: str) -> Path:
    """Join validated components under ``root``; refuse anything that escapes it.

    Directories are created one component at a time and never through a symlink, so nothing is
    created outside the root even when a component is a planted symlink.
    """
    for component in components:
        if not _SAFE_COMPONENT.match(component) or ".." in component:
            raise EvidenceError("refusing unsafe evidence path component")
    try:
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        current = root.resolve()
        root_resolved = current
        for component in components[:-1]:
            current = current / component
            if current.is_symlink():
                raise EvidenceError("refusing to follow a symlink inside the evidence root")
            current.mkdir(exist_ok=True, mode=0o700)
    except OSError as exc:
        raise EvidenceError(f"cannot create evidence directory: {exc.strerror}") from None
    target = current / components[-1]
    if not target.parent.resolve().is_relative_to(root_resolved):
        raise EvidenceError("evidence path escapes the evidence root")
    if target.is_symlink():
        raise EvidenceError("refusing to write evidence through a symlink")
    return target


class FileApprovalLedger:
    """Records used approval ids under ``<root>/<project_id>/approvals-used/``.

    Makes simulated approvals single-use across processes that share the evidence root.
    Creating the marker is atomic (``O_EXCL``), so two runs cannot both consume an approval.
    """

    def __init__(self, root: Path, project_id: str) -> None:
        self.root = root
        self.project_id = project_id

    def consume(self, approval_id: str) -> bool:
        marker = safe_path(self.root, self.project_id, "approvals-used", approval_id)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
        try:
            os.close(os.open(marker, flags, 0o600))
        except FileExistsError:
            return False
        except OSError as exc:
            raise EvidenceError(f"cannot record approval use: {exc.strerror}") from None
        return True


def evidence_document(evidence: Evidence) -> dict[str, Any]:
    """Serialize ``evidence`` (allowlisted fields only), scrub messages, check the schema."""
    document = evidence.to_dict()
    for error in document["errors"]:
        error["message"] = sanitize_message(error["message"])
    problems = validate("evidence", document, code=ErrorCode.EVIDENCE_ERROR)
    if problems:
        raise EvidenceError(f"evidence does not match its schema: {problems[0].message}")
    return document


class FileEvidenceStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def write_run(self, evidence: Evidence) -> str:
        document = evidence_document(evidence)
        target = safe_path(self.root, evidence.project_id, "runs", f"{evidence.run_id}.json")
        payload = json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=target.parent, prefix=".tmp-", delete=False
            ) as handle:
                temp_name = handle.name
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.chmod(temp_name, 0o600)
            os.replace(temp_name, target)
        except OSError as exc:
            if temp_name and os.path.exists(temp_name):
                os.unlink(temp_name)
            raise EvidenceError(f"cannot write evidence: {exc.strerror}") from None
        return str(target)

    def append_event(self, project_id: str, event: Mapping[str, Any]) -> None:
        unknown = set(event) - EVENT_FIELDS
        if unknown:
            raise EvidenceError("event contains fields outside the allowlist")
        target = safe_path(self.root, project_id, "events.jsonl")
        line = json.dumps(dict(event), sort_keys=True, ensure_ascii=False) + "\n"
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(target, flags, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as handle:
                handle.write(line)
        except OSError as exc:
            raise EvidenceError(f"cannot append event: {exc.strerror}") from None
