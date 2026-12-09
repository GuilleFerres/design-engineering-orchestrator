"""File evidence store: layout, allowlist, schema, permissions, path manipulation."""

import json
import os
import stat

import pytest
from helpers import NOW

from design_orchestrator.contracts import ErrorCode, ErrorDetail, TaskState
from design_orchestrator.contracts.models import Evidence, StateEntry
from design_orchestrator.core.evidence import EvidenceError, FileEvidenceStore, safe_path


def evidence(**overrides):
    values = dict(run_id="a" * 32, project_id="demo", started_at=NOW,
                  states=[StateEntry(TaskState.RECEIVED, NOW)])
    values.update(overrides)
    return Evidence(**values)


def test_run_evidence_is_written_inside_project_directory(tmp_path):
    store = FileEvidenceStore(tmp_path / "root")
    ref = store.write_run(evidence())
    assert ref == str((tmp_path / "root" / "demo" / "runs" / f"{'a' * 32}.json").resolve())
    document = json.loads(open(ref, encoding="utf-8").read())
    assert document["run_id"] == "a" * 32
    assert stat.S_IMODE(os.stat(ref).st_mode) == 0o600


def test_messages_are_scrubbed_before_writing(tmp_path):
    store = FileEvidenceStore(tmp_path)
    ref = store.write_run(evidence(errors=[ErrorDetail(ErrorCode.INTERNAL_ERROR, "token=supersecretvalue")]))
    assert "supersecretvalue" not in open(ref, encoding="utf-8").read()


@pytest.mark.parametrize("bad", ["..", "../escape", "a/b", "/abs", ".hidden", "", "x" * 200])
def test_unsafe_path_components_are_refused(tmp_path, bad):
    with pytest.raises(EvidenceError):
        safe_path(tmp_path, bad, "runs", "r.json")


def test_manipulated_run_id_cannot_escape_root(tmp_path):
    store = FileEvidenceStore(tmp_path / "root")
    with pytest.raises(EvidenceError):
        store.write_run(evidence(run_id="../../../tmp/owned"))
    assert not (tmp_path / "tmp").exists()


def test_symlinked_project_directory_cannot_escape_root(tmp_path):
    root = tmp_path / "root"
    outside = tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    (root / "demo").symlink_to(outside, target_is_directory=True)
    with pytest.raises(EvidenceError):
        FileEvidenceStore(root).write_run(evidence())
    assert list(outside.iterdir()) == []  # not even a directory is created outside the root


def test_symlinked_evidence_file_is_refused(tmp_path):
    root = tmp_path / "root"
    (root / "demo" / "runs").mkdir(parents=True)
    target = tmp_path / "victim.txt"
    target.write_text("original")
    (root / "demo" / "runs" / f"{'a' * 32}.json").symlink_to(target)
    with pytest.raises(EvidenceError):
        FileEvidenceStore(root).write_run(evidence())
    assert target.read_text() == "original"


def test_events_outside_the_allowlist_are_refused(tmp_path):
    store = FileEvidenceStore(tmp_path)
    store.append_event("demo", {"ts": "t", "run_id": "r", "project_id": "demo", "event": "transition", "from": None, "to": "X"})
    with pytest.raises(EvidenceError):
        store.append_event("demo", {"event": "transition", "objective": "secret prompt"})
    lines = (tmp_path / "demo" / "events.jsonl").read_text().splitlines()
    assert len(lines) == 1


def test_unwritable_root_raises_evidence_error(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("not a directory")
    with pytest.raises(EvidenceError):
        FileEvidenceStore(blocker).write_run(evidence())


def test_approval_ledger_is_single_use_and_atomic(tmp_path):
    from design_orchestrator.core.evidence import FileApprovalLedger

    ledger = FileApprovalLedger(tmp_path, "demo")
    assert ledger.consume("appr-1") is True
    assert FileApprovalLedger(tmp_path, "demo").consume("appr-1") is False
    assert FileApprovalLedger(tmp_path, "other").consume("appr-1") is True
    with pytest.raises(EvidenceError):
        ledger.consume("a..b")
