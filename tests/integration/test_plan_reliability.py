"""DEO-004-R reliability regressions: write-ahead attempts, lock recovery, corrupt state.

Crashes are simulated in-process (an exception that escapes the runner) or with a local child
process that holds the plan lock. No Claude, no Cursor CLI, no model, no network.
"""

import json
import subprocess
import sys
import threading
from dataclasses import replace

import pytest
from orchestration_support import RunnerHarness, parse, plan_doc, step, task

from design_orchestrator.adapters.mock import MockAdapter
from design_orchestrator.core.evidence import EvidenceError
from design_orchestrator.orchestration import approvals as appr
from design_orchestrator.orchestration import store as store_module
from design_orchestrator.orchestration.store import RecordExists

WRITE_PLAN = plan_doc(
    step("s1", task("t-read", "READ", ["doc-1"])),
    step("s2", task("t-write", "WRITE", ["doc-1"], parameters={"title": "New"}), ["s1"]),
    step("s3", task("t-verify", "VERIFY", ["doc-1"]), ["s2"]),
)


class Crash(BaseException):
    """Simulates the process dying: not an Exception, so nothing in the runner catches it."""


def approve(h, plan, step_id):
    requested = h.runner.request_approval(plan, step_id, "orchestrator")["request"]
    record = appr.build_decision(requested, decision=appr.APPROVED, decided_by="Ana", now=h.clock())
    h.runner.store.record_decision(requested["request_id"], record)
    return requested


def attempts_dir(h, plan):
    return h.config.evidence_root / "demo" / "plans" / plan.plan_id / "attempts"


def crash_after_dispatch(h, monkeypatch):
    """The next outcome write never happens: the process 'dies' right after the engine returns."""

    def die(*_args, **_kwargs):
        raise Crash()

    monkeypatch.setattr(h.runner.store, "record_attempt", die)


# ------------------------------------------------------------------ P0: duplicate writes


def test_no_dispatch_when_the_attempt_cannot_be_recorded_first(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    real = store_module.write_once

    def failing(path, document):
        if "attempts" in path.parts:
            raise EvidenceError("cannot write record: No space left on device")
        return real(path, document)

    monkeypatch.setattr(store_module, "write_once", failing)
    report = h.runner.run_step(plan, "s1")
    assert not report.submitted
    assert (report.next_action, report.reason) == ("stop", "record_failed")
    assert h.adapter.calls == []  # the engine was never called


def test_a_crash_after_dispatch_never_resubmits_the_write(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    approve(h, plan, "s2")
    crash_after_dispatch(h, monkeypatch)
    with pytest.raises(Crash):
        h.runner.run_step(plan, "s2")
    assert len(h.adapter.calls) == 2
    monkeypatch.undo()

    # A new invocation finds the attempt that started but never recorded its outcome.
    again = h.runner.run_step(plan, "s2")
    assert not again.submitted
    assert again.reason == "outcome_unknown" and again.review_required
    assert again.next_action == "verify"  # a covering VERIFY step exists
    assert len(h.adapter.calls) == 2  # not dispatched again

    status = h.runner.status(plan)
    s2 = next(s for s in status["steps"] if s["step_id"] == "s2")
    assert s2["dispatched"] and not s2["done"] and s2["outcome_unknown"]
    assert s2["last_reason"] == "outcome_unknown"
    assert status["next_step"] == "s3"


def test_the_intent_is_recorded_before_dispatch_and_correlated(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    requested = approve(h, plan, "s2")
    crash_after_dispatch(h, monkeypatch)
    with pytest.raises(Crash):
        h.runner.run_step(plan, "s2")
    intent = json.loads((attempts_dir(h, plan) / "0002.intent.json").read_text())
    assert intent["plan_id"] == plan.plan_id and intent["step_id"] == "s2"
    assert intent["task_id"] == "t-write"
    assert intent["task_fingerprint"] == plan.step("s2").task.fingerprint()
    assert intent["approval_request_id"] == requested["request_id"]
    # The engine evidence of the interrupted run carries the run id recorded in advance.
    assert h.adapter.calls[-1][1] == intent["run_id"]
    assert not (attempts_dir(h, plan) / "0002.json").exists()


def test_an_ambiguous_write_is_recovered_only_by_verification(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    approve(h, plan, "s2")
    crash_after_dispatch(h, monkeypatch)
    with pytest.raises(Crash):
        h.runner.run_step(plan, "s2")
    monkeypatch.undo()

    verified = h.runner.run_step(plan, "s3")
    assert verified.submitted
    assert verified.result.verification_status.value == "VERIFIED"
    assert (verified.next_action, verified.reason) == ("done", "plan_complete")
    status = h.runner.status(plan)
    assert status["done"]
    assert len(h.adapter.calls) == 3  # read, the one write, verify


def test_a_failed_verification_does_not_recover_an_ambiguous_write(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(
        plan_doc(
            step("s1", task("t-w", "WRITE")),
            step("s2", task("t-v", "VERIFY", parameters={"mock_scenario": "verification_failed"}), ["s1"]),
            step("s3", task("t-r", "READ"), ["s1"]),
        )
    )
    approve(h, plan, "s1")
    crash_after_dispatch(h, monkeypatch)
    with pytest.raises(Crash):
        h.runner.run_step(plan, "s1")
    monkeypatch.undo()
    assert h.runner.run_step(plan, "s2").reason == "verification_failed"
    assert h.runner.run_step(plan, "s3").reason == "dependency_not_satisfied"
    assert h.runner.run_step(plan, "s1").reason == "outcome_unknown"
    assert len(h.adapter.calls) == 2


def test_an_unrecoverable_ambiguous_write_stops(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE"))))  # no VERIFY step
    approve(h, plan, "s1")
    crash_after_dispatch(h, monkeypatch)
    with pytest.raises(Crash):
        h.runner.run_step(plan, "s1")
    monkeypatch.undo()
    report = h.runner.run_step(plan, "s1")
    assert (report.next_action, report.reason, report.review_required) == ("stop", "outcome_unknown", True)
    assert len(h.adapter.calls) == 1


def test_an_interrupted_read_is_not_retried_either(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1"))))
    crash_after_dispatch(h, monkeypatch)
    with pytest.raises(Crash):
        h.runner.run_step(plan, "s1")
    monkeypatch.undo()
    assert h.runner.run_step(plan, "s1").reason == "outcome_unknown"
    assert len(h.adapter.calls) == 1


def test_an_outcome_that_cannot_be_recorded_is_reported_for_review(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1"))))

    def disk_full(*_args, **_kwargs):
        raise EvidenceError("cannot write record: No space left on device")

    monkeypatch.setattr(h.runner.store, "record_attempt", disk_full)
    report = h.runner.run_step(plan, "s1")
    assert report.submitted and report.result is not None
    assert (report.next_action, report.reason, report.review_required) == ("stop", "record_failed", True)
    monkeypatch.undo()
    assert h.runner.run_step(plan, "s1").reason == "outcome_unknown"
    assert len(h.adapter.calls) == 1


class SlowAdapter(MockAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.entered = threading.Event()
        self.release = threading.Event()

    def execute(self, task, context):
        self.entered.set()
        self.release.wait(10)
        return super().execute(task, context)


def test_the_same_step_cannot_run_concurrently(tmp_path):
    h = RunnerHarness(tmp_path, adapter=SlowAdapter())
    plan = parse(plan_doc(step("s1", task("t1"))))
    reports = []
    worker = threading.Thread(target=lambda: reports.append(h.runner.run_step(plan, "s1")))
    worker.start()
    assert h.adapter.entered.wait(10)
    try:
        busy = h.runner.run_step(plan, "s1")
        assert (busy.submitted, busy.reason) == (False, "plan_busy")
        assert h.runner.status(plan)["running"] is True
    finally:
        h.adapter.release.set()
        worker.join(10)
    assert reports[0].reason == "plan_complete"
    assert len(h.adapter.calls) == 1


# ------------------------------------------------------------------ P1: locks

HOLD_LOCK = """
import fcntl, os, sys, time
fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT, 0o600)
fcntl.flock(fd, fcntl.LOCK_EX)
print("locked", flush=True)
time.sleep(60)
"""


def lock_path(h, plan):
    return h.config.evidence_root / "demo" / "plans" / plan.plan_id / "lock"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX advisory locks")
def test_a_lock_held_by_a_live_process_is_respected_and_freed_when_it_dies(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1"))))
    path = lock_path(h, plan)
    path.parent.mkdir(parents=True)
    holder = subprocess.Popen([sys.executable, "-c", HOLD_LOCK, str(path)], stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "locked"
        assert h.runner.run_step(plan, "s1").reason == "plan_busy"
        assert path.exists()  # never removed from under a live holder
        assert h.adapter.calls == []
    finally:
        holder.kill()
        holder.wait(10)
    # The holder crashed (SIGKILL): the operating system released its lock.
    assert h.runner.run_step(plan, "s1").reason == "plan_complete"


def test_an_abandoned_lock_file_does_not_block_the_plan(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1"))))
    path = lock_path(h, plan)
    path.parent.mkdir(parents=True)
    path.write_text("")  # left behind by a crashed process (or by the previous lock scheme)
    assert h.runner.run_step(plan, "s1").reason == "plan_complete"


def test_recovering_the_lock_does_not_allow_repeating_an_ambiguous_write(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE"))))
    approve(h, plan, "s1")
    crash_after_dispatch(h, monkeypatch)
    with pytest.raises(Crash):
        h.runner.run_step(plan, "s1")
    monkeypatch.undo()
    assert lock_path(h, plan).exists()  # the lock file stays; its lock does not
    assert h.runner.run_step(plan, "s1").reason == "outcome_unknown"
    assert len(h.adapter.calls) == 1


# ------------------------------------------------------------------ P1: corrupt state


@pytest.mark.parametrize(
    "content",
    [
        '{"attempt": 1, "plan_id": "plan-1", "step',  # truncated
        "[]",  # not an object
        '{"attempt": 1}',  # missing fields
    ],
    ids=["truncated", "not-object", "incomplete"],
)
def test_a_corrupt_attempt_record_stops_the_plan_without_dispatching(tmp_path, content):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    (attempts_dir(h, plan) / "0001.json").unlink()
    (attempts_dir(h, plan) / "0001.json").write_text(content)
    report = h.runner.run_step(plan, "s2")
    assert (report.submitted, report.next_action, report.reason, report.review_required) == (
        False, "stop", "state_corrupt", True
    )
    assert len(h.adapter.calls) == 1


def test_an_attempt_that_does_not_match_the_plan_is_corrupt(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    path = attempts_dir(h, plan) / "0001.json"
    record = json.loads(path.read_text())
    path.unlink()
    path.write_text(json.dumps({**record, "step_id": "s9"}))
    assert h.runner.run_step(plan, "s2").reason == "state_corrupt"


def test_an_unknown_status_in_a_record_is_corrupt(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    path = attempts_dir(h, plan) / "0001.json"
    record = json.loads(path.read_text())
    path.unlink()
    path.write_text(json.dumps({**record, "status": "DONE-ISH"}))
    assert h.runner.run_step(plan, "s2").reason == "state_corrupt"


def test_a_corrupt_approval_decision_is_not_ignored(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    requested = approve(h, plan, "s2")
    path = h.config.evidence_root / "demo" / "approvals" / "decisions" / f"{requested['request_id']}.json"
    path.unlink()
    path.write_text('{"decision": "appro')
    assert h.runner.run_step(plan, "s2").reason == "state_corrupt"
    assert len(h.adapter.calls) == 1


# ------------------------------------------------------------------ approvals and limits


def test_concurrent_decisions_record_exactly_one(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    requested = h.runner.request_approval(plan, "s2", "orchestrator")["request"]
    barrier = threading.Barrier(8)
    outcomes = []

    def decide(index):
        record = appr.build_decision(
            requested, decision=appr.APPROVED if index % 2 else appr.REJECTED, decided_by=f"p{index}", now=h.clock()
        )
        barrier.wait()
        try:
            h.runner.store.record_decision(requested["request_id"], record)
            outcomes.append("recorded")
        except RecordExists:
            outcomes.append("exists")

    threads = [threading.Thread(target=decide, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert outcomes.count("recorded") == 1 and outcomes.count("exists") == 7


def test_an_approval_requested_under_other_limits_is_not_used(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE"))))
    approve(h, plan, "s1")  # requested with the default limits (TTL 900 s)
    stricter = RunnerHarness(tmp_path, limits=replace(h.limits, approval_ttl_seconds=60), config=h.config)
    report = stricter.runner.run_step(plan, "s1")
    assert (report.submitted, report.reason) == (False, "limits_changed")
    assert stricter.adapter.calls == []


# ------------------------------------------------------------------ atomic records


def test_a_failed_write_leaves_no_partial_record(tmp_path, monkeypatch):
    target = tmp_path / "record.json"

    def broken_fsync(_fd):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(store_module.os, "fsync", broken_fsync)
    with pytest.raises(EvidenceError):
        store_module.write_once(target, {"a": 1})
    monkeypatch.undo()
    assert list(tmp_path.iterdir()) == []
    store_module.write_once(target, {"a": 1})  # nothing blocks a later, complete write
    assert json.loads(target.read_text()) == {"a": 1}


def test_write_once_refuses_an_existing_record_and_keeps_it(tmp_path):
    target = tmp_path / "record.json"
    store_module.write_once(target, {"a": 1})
    with pytest.raises(RecordExists):
        store_module.write_once(target, {"a": 2})
    assert json.loads(target.read_text()) == {"a": 1}
    assert [p.name for p in tmp_path.iterdir()] == ["record.json"]


def test_write_once_does_not_follow_a_planted_symlink(tmp_path):
    outside = tmp_path / "outside.json"
    target = tmp_path / "record.json"
    target.symlink_to(outside)
    with pytest.raises((RecordExists, EvidenceError)):
        store_module.write_once(target, {"a": 1})
    assert not outside.exists()


@pytest.mark.parametrize(
    "forge",
    [
        lambda d, r: {**d, "decided_by": r["requested_by"], "approval": {**d["approval"], "approved_by": r["requested_by"]}},
        lambda d, r: {**d, "approval": {**d["approval"], "task_fingerprint": "0" * 64}},
        lambda d, r: {**d, "approval": {**d["approval"], "approved_by": "Someone else"}},
        lambda d, r: {**d, "decided_at": r["expires_at"]},
    ],
    ids=["self-approval", "other-task", "approver-mismatch", "decided-after-expiry"],
)
def test_a_decision_inconsistent_with_its_request_is_never_used(tmp_path, forge):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE"))))
    requested = h.runner.request_approval(plan, "s1", "orchestrator")["request"]
    genuine = appr.build_decision(requested, decision=appr.APPROVED, decided_by="Ana", now=h.clock())
    # Written directly, bypassing decide-approval (anyone running as the same user can do this).
    h.runner.store.record_decision(requested["request_id"], forge(genuine, requested))
    report = h.runner.run_step(plan, "s1")
    assert (report.submitted, report.reason) == (False, "state_corrupt")
    assert h.adapter.calls == []


def test_projects_sharing_an_evidence_root_do_not_see_each_others_requests(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE"))))
    requested = h.runner.request_approval(plan, "s1", "orchestrator")["request"]
    other = RunnerHarness(tmp_path, config=replace(h.config, project_id="other"))
    assert other.runner.store.request(requested["request_id"]) is None
    assert other.runner.store.decision(requested["request_id"]) is None


# ------------------------------------------------------------------ block B review regressions

from design_orchestrator.core.engine import Engine  # noqa: E402


def break_interpretation_once(monkeypatch):
    """The engine fails after the adapter returned (engine_error with execution NOT_EXECUTED)."""
    real = Engine._interpret
    state = {"broken": False}

    def interpret(self, run, task_, raw):
        if not state["broken"]:
            state["broken"] = True
            raise RuntimeError("synthetic engine failure")
        return real(self, run, task_, raw)

    monkeypatch.setattr(Engine, "_interpret", interpret)


def test_an_engine_error_after_dispatch_is_never_resubmitted(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1"))))
    break_interpretation_once(monkeypatch)
    first = h.runner.run_step(plan, "s1")
    assert first.reason == "engine_error" and len(h.adapter.calls) == 1
    status = h.runner.status(plan)
    assert status["steps"][0]["dispatched"] and status["next_step"] is None
    assert h.runner.run_step(plan, "s1").reason == "step_already_dispatched"
    assert len(h.adapter.calls) == 1


def test_a_write_hit_by_an_engine_error_can_only_be_resolved_by_verification(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    approve(h, plan, "s2")
    break_interpretation_once(monkeypatch)
    assert h.runner.run_step(plan, "s2").reason == "engine_error"
    assert h.runner.run_step(plan, "s2").reason == "step_already_dispatched"
    assert h.runner.status(plan)["next_step"] == "s3"
    assert h.runner.run_step(plan, "s3").reason == "plan_complete"
    assert len(h.adapter.calls) == 3


def test_a_request_made_under_other_limits_is_replaced_by_a_new_generation(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE"))))
    old = approve(h, plan, "s1")
    stricter = RunnerHarness(tmp_path, limits=replace(h.limits, approval_ttl_seconds=60), config=h.config)
    assert stricter.runner.run_step(plan, "s1").reason == "limits_changed"
    renewed = stricter.runner.request_approval(plan, "s1", "orchestrator")
    assert renewed["request"]["request_id"] != old["request_id"]
    assert renewed["status"] == "pending"
    record = appr.build_decision(renewed["request"], decision=appr.APPROVED, decided_by="Ana", now=stricter.clock())
    stricter.runner.store.record_decision(renewed["request"]["request_id"], record)
    assert stricter.runner.run_step(plan, "s1").reason == "verification_required"


def test_status_reports_a_changed_plan_instead_of_corruption(tmp_path):
    h = RunnerHarness(tmp_path)
    h.runner.run_step(parse(plan_doc(step("s1", task("t1")))), "s1")
    changed = parse(plan_doc(step("s1", task("t1", resources=("doc-2",)))))
    status = h.runner.status(changed)
    assert status["plan_changed"] is True and status["next_step"] is None
    assert h.runner.run_step(changed, "s1").reason == "plan_changed"


@pytest.mark.parametrize("where", ["plan", "request"])
def test_an_invalid_timestamp_is_reported_as_corrupt_state(tmp_path, where):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    if where == "plan":
        path = h.config.evidence_root / "demo" / "plans" / plan.plan_id / "plan.json"
        key = "started_at"
    else:
        request = h.runner.request_approval(plan, "s2", "orchestrator")["request"]
        path = h.config.evidence_root / "demo" / "approvals" / "requests" / f"{request['request_id']}.json"
        key = "expires_at"
    record = json.loads(path.read_text())
    path.unlink()
    path.write_text(json.dumps({**record, key: "not-a-time"}))
    assert h.runner.run_step(plan, "s2").reason == "state_corrupt"


def test_a_failure_after_dispatch_still_records_the_outcome(tmp_path, monkeypatch):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    calls = {"n": 0}
    real = h.runner._classify

    def classify(*args, **kwargs):
        calls["n"] += 1
        raise StateCorruptForTest("decision became unreadable")

    from design_orchestrator.orchestration.store import StateCorrupt as StateCorruptForTest

    monkeypatch.setattr(h.runner, "_classify", classify)
    report = h.runner.run_step(plan, "s2")  # BLOCKED: approval required, nothing executed
    assert report.submitted and report.reason == "state_corrupt"
    monkeypatch.setattr(h.runner, "_classify", real)
    # The outcome (BLOCKED, not executed) was recorded: the step is not stuck in outcome_unknown.
    assert h.runner.run_step(plan, "s2").reason == "approval_required"
