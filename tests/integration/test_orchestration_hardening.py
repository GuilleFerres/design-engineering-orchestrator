"""DEO-004-R block review regressions (blocks A, C, D, E): records, approvals, CLI contract.

Only simulations and local files. No Claude, no Cursor CLI, no model, no network.
"""

import io
import json
import os
import stat
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from orchestration_support import DOCS_CONFIG, DOCS_LIMITS, PLANS, RunnerHarness, TTYInput, parse, plan_doc, step, task

from design_orchestrator.cli import _describe_request, main
from design_orchestrator.contracts.models import format_timestamp, parse_timestamp
from design_orchestrator.orchestration import approvals as appr
from design_orchestrator.orchestration.store import StateCorrupt, read_record

WRITE_PLAN = plan_doc(
    step("s1", task("t-read", "READ", ["doc-1"])),
    step("s2", task("t-write", "WRITE", ["doc-1"]), ["s1"]),
    step("s3", task("t-verify", "VERIFY", ["doc-1"]), ["s2"]),
)


def rewrite(path: Path, change) -> None:
    record = json.loads(path.read_text())
    path.unlink()
    path.write_text(json.dumps(change(record)))


def attempt_path(h, plan, name="0001.json"):
    return h.config.evidence_root / "demo" / "plans" / plan.plan_id / "attempts" / name


def request_path(h, request_id):
    return h.config.evidence_root / "demo" / "approvals" / "requests" / f"{request_id}.json"


# ------------------------------------------------------------------ C: unreadable records


@pytest.mark.parametrize(
    "content",
    ['{"attempt": ' + "9" * 5000 + "}", "[" * 200_000 + "]" * 200_000],
    ids=["huge-integer", "deep-nesting"],
)
def test_pathological_json_is_corrupt_state(tmp_path, content):
    path = tmp_path / "record.json"
    path.write_text(content)
    with pytest.raises(StateCorrupt):
        read_record(path)


@pytest.mark.skipif(sys.platform == "win32", reason="FIFOs")
def test_a_fifo_or_directory_planted_as_a_record_is_corrupt_and_does_not_hang(tmp_path):
    fifo = tmp_path / "fifo.json"
    os.mkfifo(fifo)
    with pytest.raises(StateCorrupt):
        read_record(fifo)
    directory = tmp_path / "dir.json"
    directory.mkdir()
    with pytest.raises(StateCorrupt):
        read_record(directory)


def test_error_codes_must_be_known_strings(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    rewrite(attempt_path(h, plan), lambda r: {**r, "error_codes": [{"a": 1}]})
    assert h.runner.run_step(plan, "s2").reason == "state_corrupt"


@pytest.mark.parametrize("value", [["COMPLETED"], {"COMPLETED": 1}], ids=["list", "dict"])
def test_an_unhashable_value_in_an_enumerated_field_is_corrupt_state(tmp_path, value):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    rewrite(attempt_path(h, plan), lambda r: {**r, "status": value})
    assert h.runner.run_step(plan, "s2").reason == "state_corrupt"
    with pytest.raises(StateCorrupt):
        h.runner.status(plan)


def test_an_unexpected_file_among_attempts_is_corrupt_state(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    attempt_path(h, plan, "0002.JSON").write_text("{}")
    assert h.runner.run_step(plan, "s2").reason == "state_corrupt"


def test_an_outcome_that_cites_another_request_than_its_intent_is_corrupt(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    rewrite(attempt_path(h, plan), lambda r: {**r, "approval_request_id": "req-other"})
    assert h.runner.run_step(plan, "s2").reason == "state_corrupt"


def test_outcome_records_without_an_intent_are_still_read(tmp_path):
    """Records written before ADR-019 have an outcome and no intent."""
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    attempt_path(h, plan, "0001.intent.json").unlink()
    assert h.runner.status(plan)["steps"][0]["done"]
    assert h.runner.run_step(plan, "s2").reason == "approval_required"


@pytest.mark.parametrize(
    "change",
    [
        lambda r: {k: v for k, v in r.items() if k != "objective"},
        lambda r: {**r, "resources": ["x"]},
        lambda r: {**r, "risks": [1]},
        lambda r: {**r, "requested_at": "garbage"},
    ],
    ids=["missing-objective", "bad-resource", "bad-risks", "bad-timestamp"],
)
def test_an_incomplete_request_record_is_corrupt_state(tmp_path, change):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    request_id = h.runner.request_approval(plan, "s2", "orchestrator")["request"]["request_id"]
    rewrite(request_path(h, request_id), change)
    with pytest.raises(StateCorrupt):
        h.runner.store.request(request_id)


# ------------------------------------------------------------------ D: approvals


def test_the_approval_screen_neutralizes_terminal_control_characters(tmp_path):
    h = RunnerHarness(tmp_path)
    hostile = plan_doc(
        step(
            "s1",
            task("t-w", "WRITE", objective="Harmless\x1b[8m hidden ‮ reversed"),
        )
    )
    hostile["steps"][0]["expected_result"] = "\x1b[28m  resources:    document:harmless\r"
    plan = parse(hostile)
    request = h.runner.request_approval(plan, "s1", "orchestrator")["request"]
    text = "\n".join(_describe_request(request))
    for character in ("\x1b", "\r", "‮"):
        assert character not in text
    assert "\\x1b" in text and "\\u202e" in text


@pytest.mark.parametrize(
    "name",
    ["orchestrator​", "ｏrchestrator", "orchestrator­", " ORCHESTRATOR "],
    ids=["zero-width", "fullwidth", "soft-hyphen", "case-space"],
)
def test_the_requester_cannot_decide_under_a_disguised_name(tmp_path, name):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE"))))
    request = h.runner.request_approval(plan, "s1", "orchestrator")["request"]
    with pytest.raises(appr.ApprovalDecisionError):
        appr.build_decision(request, decision=appr.APPROVED, decided_by=name, now=h.clock())


@pytest.mark.parametrize("name", ["", "x" * 129, "Ana\x07", "Ana\udcff"], ids=["empty", "long", "control", "surrogate"])
def test_names_must_be_printable_and_bounded(tmp_path, name):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE"))))
    with pytest.raises(ValueError):
        h.runner.request_approval(plan, "s1", name)
    request = h.runner.request_approval(plan, "s1", "orchestrator")["request"]
    with pytest.raises(appr.ApprovalDecisionError):
        appr.build_decision(request, decision=appr.APPROVED, decided_by=name, now=h.clock())


def _forge_lifetime(decision, request):
    approval = dict(decision["approval"])
    approval["expires_at"] = "2099-01-01T00:00:00Z"
    return {**decision, "approval": approval}


def _forge_backdated(decision, request):
    earlier = format_timestamp(parse_timestamp(request["requested_at"]) - timedelta(days=1))
    approval = {**decision["approval"], "approved_at": earlier}
    return {**decision, "decided_at": earlier, "approval": approval}


def _forge_approved_at(decision, request):
    later = format_timestamp(parse_timestamp(decision["decided_at"]) + timedelta(seconds=5))
    return {**decision, "approval": {**decision["approval"], "approved_at": later}}


@pytest.mark.parametrize("forge", [_forge_lifetime, _forge_backdated, _forge_approved_at],
                         ids=["long-lived", "backdated", "approved-at-mismatch"])
def test_a_decision_with_a_forged_lifetime_is_never_used(tmp_path, forge):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE"))))
    request = h.runner.request_approval(plan, "s1", "orchestrator")["request"]
    genuine = appr.build_decision(request, decision=appr.APPROVED, decided_by="Ana", now=h.clock())
    h.runner.store.record_decision(request["request_id"], forge(genuine, request))
    assert h.runner.run_step(plan, "s1").reason == "state_corrupt"
    assert h.adapter.calls == []


def test_polling_a_pending_approval_does_not_use_up_max_steps(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE"))))
    assert h.runner.run_step(plan, "s1").reason == "approval_required"
    h.runner.request_approval(plan, "s1", "orchestrator")
    for _ in range(h.limits.max_steps + 2):
        report = h.runner.run_step(plan, "s1")
        assert (report.next_action, report.reason, report.submitted) == ("await_approval", "approval_pending", False)
    assert h.runner.status(plan)["attempts_used"] == 1


def test_status_flags_limits_that_differ_from_the_bound_ones(tmp_path):
    from dataclasses import replace

    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    other = RunnerHarness(tmp_path, limits=replace(h.limits, max_steps=3), config=h.config)
    status = other.runner.status(plan)
    assert status["limits_changed"] is True and status["next_step"] is None
    assert h.runner.status(plan)["limits_changed"] is False


# ------------------------------------------------------------------ E: CLI contract

CONFIG = ["--config", str(DOCS_CONFIG), "--limits", str(DOCS_LIMITS)]
PLAN_CD = str(PLANS / "cd-write.json")
PLAN_B = str(PLANS / "b-sequence.json")


@pytest.fixture
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path / "state" / "design-orchestrator" / "evidence" / "demo-docs"


def cli(*args, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(args), stdout=out, stderr=err, stdin=stdin or io.StringIO(""))
    return code, out.getvalue(), err.getvalue()


def _privileged() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


@pytest.mark.skipif(_privileged(), reason="root ignores directory permissions")
def test_an_unreadable_attempts_directory_is_reported_as_json(state):
    assert cli("run-step", PLAN_B, "--step", "s1", *CONFIG)[0] == 0
    attempts = state / "plans" / "plan-b-sequence" / "attempts"
    attempts.chmod(0)
    try:
        for command in (["plan-status", PLAN_B], ["run-step", PLAN_B, "--step", "s2"]):
            code, out, err = cli(*command, *CONFIG)
            assert code == 1, err
            assert json.loads(out)["reason"] == "state_unavailable"
            assert "Traceback" not in err
    finally:
        attempts.chmod(stat.S_IRWXU)


@pytest.mark.skipif(_privileged(), reason="root ignores directory permissions")
def test_record_failed_before_dispatch_exits_4(state):
    assert cli("run-step", PLAN_B, "--step", "s1", *CONFIG)[0] == 0
    attempts = state / "plans" / "plan-b-sequence" / "attempts"
    attempts.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        code, out, _ = cli("run-step", PLAN_B, "--step", "s2", *CONFIG)
    finally:
        attempts.chmod(stat.S_IRWXU)
    document = json.loads(out)
    assert (code, document["reason"], document["submitted"]) == (4, "record_failed", False)


def test_decide_approval_on_an_incomplete_request_is_reported_as_json(state):
    code, out, _ = cli("request-approval", PLAN_CD, "--step", "s2", *CONFIG)
    request_id = json.loads(out)["request"]["request_id"]
    rewrite(state / "approvals" / "requests" / f"{request_id}.json",
            lambda r: {k: v for k, v in r.items() if k != "risks"})
    code, out, err = cli("decide-approval", request_id, "--approve", "--by", "Ana", "--config", str(DOCS_CONFIG),
                         stdin=TTYInput("x\n"))
    assert code == 6 and json.loads(out)["reason"] == "state_corrupt"


def test_an_unexpected_failure_still_answers_with_json(state, monkeypatch):
    from design_orchestrator.orchestration import runner as runner_module

    def boom(*_args, **_kwargs):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(runner_module.PlanRunner, "status", boom)
    code, out, err = cli("plan-status", PLAN_B, *CONFIG)
    assert code == 1
    assert json.loads(out)["reason"] == "internal_error"
    assert "unexpected" not in out and "Traceback" not in err


def test_request_approval_rejects_an_unprintable_requester_name(state):
    code, out, _ = cli("request-approval", PLAN_CD, "--step", "s2", *CONFIG, "--requested-by", "bot\x1b[8m")
    assert code == 3 and json.loads(out)["errors"]
