"""PlanRunner + Engine: sequential, bounded, never retried, approvals bound and single-use.

Uses MockAdapter and CursorAdapter with FakeRunner fixtures only. No Claude, no Cursor CLI.
"""

import json
from dataclasses import replace

import pytest
from cursor_support import FakeRunner, cursor_config, fake_agent
from helpers import make_config
from orchestration_support import RunnerHarness, parse, plan_doc, step, task

from design_orchestrator.adapters.cursor import CursorAdapter
from design_orchestrator.contracts import Operation
from design_orchestrator.orchestration import approvals as appr
from design_orchestrator.orchestration.runner import PlanStateError
from design_orchestrator.orchestration.store import RecordExists

WRITE_PLAN = plan_doc(
    step("s1", task("t-read", "READ", ["doc-1"])),
    step("s2", task("t-write", "WRITE", ["doc-1"], parameters={"title": "New"}), ["s1"]),
    step("s3", task("t-verify", "VERIFY", ["doc-1"]), ["s2"]),
)


def approve(h, plan, step_id, decided_by="Ana", now=None):
    requested = h.runner.request_approval(plan, step_id, "orchestrator")["request"]
    record = appr.build_decision(requested, decision=appr.APPROVED, decided_by=decided_by, now=now or h.clock())
    h.runner.store.record_decision(requested["request_id"], record)
    return requested


def reject(h, plan, step_id):
    requested = h.runner.request_approval(plan, step_id, "orchestrator")["request"]
    record = appr.build_decision(requested, decision=appr.REJECTED, decided_by="Ana", now=h.clock())
    h.runner.store.record_decision(requested["request_id"], record)


def all_records(h):
    return [json.loads(p.read_text()) for p in h.config.evidence_root.rglob("*.json")]


# ------------------------------------------------------------------ sequential plans


def test_read_step_completes_and_plan_is_done(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1"))))
    report = h.runner.run_step(plan, "s1")
    assert report.submitted and report.result.status.value == "COMPLETED"
    assert (report.next_action, report.reason) == ("done", "plan_complete")


def test_dependencies_must_be_complete_first(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1")), step("s2", task("t2"), ["s1"])))
    report = h.runner.run_step(plan, "s2")
    assert not report.submitted and report.reason == "dependency_not_satisfied"
    assert h.adapter.calls == []
    assert h.runner.run_step(plan, "s1").next_action == "continue"
    assert h.runner.run_step(plan, "s2").next_action == "done"


def test_a_dispatched_step_is_never_submitted_again(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1", parameters={"mock_scenario": "execution_error"}))))
    first = h.runner.run_step(plan, "s1")
    assert (first.next_action, first.reason) == ("stop", "execution_failed")
    second = h.runner.run_step(plan, "s1")
    assert not second.submitted and second.reason == "step_already_dispatched"
    assert len(h.adapter.calls) == 1


def test_unknown_step(tmp_path):
    h = RunnerHarness(tmp_path)
    report = h.runner.run_step(parse(plan_doc(step("s1", task("t1")))), "nope")
    assert report.reason == "unknown_step" and not report.submitted


def test_plan_cannot_change_after_its_first_step(tmp_path):
    h = RunnerHarness(tmp_path)
    original = plan_doc(step("s1", task("t1")), step("s2", task("t2")))
    h.runner.run_step(parse(original), "s1")
    changed = plan_doc(step("s1", task("t1")), step("s2", task("t2", resources=["doc-2"])))
    report = h.runner.run_step(parse(changed), "s2")
    assert report.reason == "plan_changed" and len(h.adapter.calls) == 1


def test_a_busy_plan_is_not_run_concurrently(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1"))))
    with h.runner.store.lock(plan.plan_id) as held:
        assert held
        assert h.runner.run_step(plan, "s1").reason == "plan_busy"
    assert h.runner.run_step(plan, "s1").submitted


# ------------------------------------------------------------------ approvals


def test_write_flow_blocks_then_runs_once_approved_then_verifies(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")

    blocked = h.runner.run_step(plan, "s2")
    assert blocked.result.status.value == "BLOCKED"
    assert (blocked.next_action, blocked.reason) == ("request_approval", "approval_required")
    assert len(h.adapter.calls) == 1  # nothing dispatched

    h.runner.request_approval(plan, "s2", "orchestrator")
    pending = h.runner.run_step(plan, "s2")
    assert (pending.next_action, pending.reason) == ("await_approval", "approval_pending")

    approve(h, plan, "s2")
    written = h.runner.run_step(plan, "s2")
    assert written.result.status.value == "REQUIRES_REVIEW"
    assert (written.next_action, written.reason) == ("verify", "verification_required")
    status = h.runner.status(plan)
    assert status["next_step"] == "s3" and not status["done"]

    verified = h.runner.run_step(plan, "s3")
    assert verified.result.verification_status.value == "VERIFIED"
    assert (verified.next_action, verified.reason) == ("done", "plan_complete")
    assert h.runner.status(plan)["done"]


def test_evidence_correlates_plan_step_task_run_and_approval(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    approve(h, plan, "s2")
    report = h.runner.run_step(plan, "s2")
    record = h.runner.store.attempts(plan.plan_id)[-1]
    evidence = h.runner.store.run_evidence(report.result.run_id)
    assert record["run_id"] == evidence["run_id"]
    assert record["task_fingerprint"] == evidence["task_fingerprint"]
    assert record["approval_id"] == evidence["authorization"]["approval_id"] is not None
    assert record["approval_request_id"] == appr.request_id_for(plan.step("s2"))


def test_rejected_task_is_not_submitted(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    reject(h, plan, "s2")
    report = h.runner.run_step(plan, "s2")
    assert not report.submitted and report.reason == "approval_rejected"
    assert len(h.adapter.calls) == 1


def test_approval_of_a_modified_task_does_not_apply(tmp_path):
    h = RunnerHarness(tmp_path)
    approve(h, parse(WRITE_PLAN), "s2")
    modified = json.loads(json.dumps(WRITE_PLAN))
    modified["plan_id"] = "plan-2"
    modified["steps"][1]["task"]["parameters"] = {"title": "Something else"}
    plan = parse(modified)
    h.runner.run_step(plan, "s1")
    report = h.runner.run_step(plan, "s2")
    assert report.reason == "approval_required" and len(h.adapter.calls) == 1


def test_an_approval_is_used_only_once(tmp_path):
    h = RunnerHarness(tmp_path)
    approve(h, parse(WRITE_PLAN), "s2")
    # The same exact task in two plans: the second use of the approval is refused by the engine.
    for plan_id in ("plan-a", "plan-b"):
        doc = json.loads(json.dumps(WRITE_PLAN))
        doc["plan_id"] = plan_id
        plan = parse(doc)
        h.runner.run_step(plan, "s1")
        report = h.runner.run_step(plan, "s2")
    assert report.result.status.value == "BLOCKED"
    assert report.reason == "approval_invalid"


def test_expired_approval_is_rejected_by_the_engine(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    approve(h, plan, "s2")
    h.clock.advance(h.limits.approval_ttl_seconds + 1)
    report = h.runner.run_step(plan, "s2")
    assert report.result.errors[0].code.value == "INVALID_APPROVAL"
    assert (report.next_action, report.reason) == ("request_approval", "approval_expired")
    assert len(h.adapter.calls) == 1
    # A new request (next generation) can be decided and then the step runs once.
    renewed = approve(h, plan, "s2")
    assert renewed["request_id"].endswith("-02")
    assert h.runner.run_step(plan, "s2").next_action == "verify"


def test_expired_undecided_request_is_renewed_but_a_rejection_is_final(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    first = h.runner.request_approval(plan, "s2", "orchestrator")
    assert h.runner.request_approval(plan, "s2", "orchestrator")["request"] == first["request"]
    h.clock.advance(h.limits.approval_ttl_seconds)
    assert h.runner.status(plan)["steps"][1]["approval"] == "expired"
    second = h.runner.request_approval(plan, "s2", "orchestrator")
    assert second["status"] == "pending" and second["request"]["request_id"] != first["request"]["request_id"]
    record = appr.build_decision(second["request"], decision=appr.REJECTED, decided_by="Ana", now=h.clock())
    h.runner.store.record_decision(second["request"]["request_id"], record)
    h.clock.advance(h.limits.approval_ttl_seconds * 2)
    assert h.runner.request_approval(plan, "s2", "orchestrator")["status"] == "rejected"


def test_limits_are_bound_to_the_plan(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1")), step("s2", task("t2"))))
    h.runner.run_step(plan, "s1")
    h.runner.limits = replace(h.limits, max_steps=h.limits.max_steps + 1)
    report = h.runner.run_step(plan, "s2")
    assert report.reason == "limits_changed" and len(h.adapter.calls) == 1


def test_request_approval_respects_the_limits_bound_to_the_plan(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    h.runner.limits = replace(h.limits, approval_ttl_seconds=86400)
    with pytest.raises(PlanStateError) as info:
        h.runner.request_approval(plan, "s2", "orchestrator")
    assert info.value.reason == "limits_changed"


def test_a_used_approval_is_never_renewed(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    h.runner.run_step(plan, "s1")
    used = approve(h, plan, "s2")
    assert h.runner.run_step(plan, "s2").next_action == "verify"
    h.clock.advance(h.limits.approval_ttl_seconds * 2)
    assert h.runner.status(plan)["steps"][1]["approval"] == "used"
    again = h.runner.request_approval(plan, "s2", "orchestrator")
    assert again["request"]["request_id"] == used["request_id"] and again["status"] == "used"


def test_decisions_and_attempts_are_write_once(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(WRITE_PLAN)
    requested = approve(h, plan, "s2")
    with pytest.raises(RecordExists):
        h.runner.store.record_decision(requested["request_id"], {"decision": "rejected"})
    h.runner.run_step(plan, "s1")
    first = h.runner.store.attempts(plan.plan_id)[0]
    with pytest.raises(RecordExists):
        h.runner.store.record_attempt(plan.plan_id, {**first, "status": "COMPLETED"})


# ------------------------------------------------------------------ writes and results


def test_ambiguous_write_stops_and_is_never_repeated(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-w", "WRITE", parameters={"mock_scenario": "execution_error"}))))
    approve(h, plan, "s1")
    report = h.runner.run_step(plan, "s1")
    assert report.result.status.value == "REQUIRES_REVIEW"
    assert (report.next_action, report.reason, report.review_required) == ("stop", "ambiguous_write", True)
    assert h.runner.run_step(plan, "s1").reason == "step_already_dispatched"
    assert len(h.adapter.calls) == 1


def test_unverified_write_blocks_non_verify_dependents(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(
        plan_doc(
            step("s1", task("t-w", "WRITE")),
            step("s2", task("t-r", "READ"), ["s1"]),
            step("s3", task("t-v", "VERIFY"), ["s1"]),
        )
    )
    approve(h, plan, "s1")
    assert h.runner.run_step(plan, "s1").next_action == "verify"
    assert h.runner.run_step(plan, "s2").reason == "dependency_not_satisfied"
    assert h.runner.run_step(plan, "s3").next_action == "continue"
    assert h.runner.run_step(plan, "s2").next_action == "done"


def test_failed_verification_stops_for_review(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t-v", "VERIFY", parameters={"mock_scenario": "verification_failed"}))))
    report = h.runner.run_step(plan, "s1")
    assert (report.reason, report.review_required) == ("verification_failed", True)


@pytest.mark.parametrize(
    "scenario, reason",
    [("usage_limit", "usage_limit"), ("invalid_result", "invalid_result"), ("timeout", "execution_timeout"),
     ("needs_review", "review_required")],
)
def test_read_results_are_classified_and_stop(tmp_path, scenario, reason):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1", parameters={"mock_scenario": scenario})), step("s2", task("t2"), ["s1"])))
    report = h.runner.run_step(plan, "s1")
    assert (report.next_action, report.reason) == ("stop", reason)
    assert h.runner.run_step(plan, "s2").reason == "dependency_not_satisfied"
    assert len(h.adapter.calls) == 1  # no retry, no other executor


def test_instruction_like_executor_output_is_quarantined(tmp_path):
    agent = fake_agent(tmp_path / "bin")
    adapter = CursorAdapter(cursor_config(tmp_path, agent), FakeRunner(fixture="instruction_like"), environ={})
    h = RunnerHarness(tmp_path, adapter=adapter, config=make_config(adapter="cursor", evidence_root=tmp_path / "evidence"))
    plan = parse(plan_doc(step("s1", task("t1", adapter="cursor"))))
    report = h.runner.run_step(plan, "s1")
    assert report.result.status.value == "REQUIRES_REVIEW"
    assert report.result.data["quarantined"] is True
    assert (report.next_action, report.reason) == ("stop", "review_required")
    assert "rm -rf" not in json.dumps(report.to_dict())


# ------------------------------------------------------------------ limits and escalation


def test_max_steps_counts_every_attempt(tmp_path):
    h = RunnerHarness(tmp_path)
    h.runner.limits = replace(h.limits, max_steps=2)
    plan = parse(plan_doc(step("s1", task("t1")), step("s2", task("t2")), step("s3", task("t3"))))
    h.runner.run_step(plan, "s1")
    h.runner.run_step(plan, "s2")
    report = h.runner.run_step(plan, "s3")
    assert report.reason == "limit_max_steps" and len(h.adapter.calls) == 2


def test_max_duration_stops_the_plan(tmp_path):
    h = RunnerHarness(tmp_path)
    h.runner.limits = replace(h.limits, max_duration_seconds=60)
    plan = parse(plan_doc(step("s1", task("t1")), step("s2", task("t2"))))
    h.runner.run_step(plan, "s1")
    h.clock.advance(60)
    assert h.runner.run_step(plan, "s2").reason == "limit_max_duration"


@pytest.mark.parametrize(
    "steps, fragment",
    [
        ([step("s1", task("t1", "WRITE"), requires_approval=False)], "requires_approval"),
        ([step("s1", task("t1", "DESTRUCTIVE"))], "outside the orchestration limits"),
        ([step("s1", task("t1", resources=["secret-1"]))], "not authorized"),
        ([step("s1", task("t1", adapter="other"))], "adapter"),
    ],
    ids=["skip-approval", "destructive", "unauthorized-resource", "other-adapter"],
)
def test_escalation_attempts_are_refused_before_anything_runs(tmp_path, steps, fragment):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(*steps))
    check = h.runner.check_plan(plan)
    assert not check.authorized
    assert any(fragment in e.message for s in check.steps for e in s.errors)
    report = h.runner.run_step(plan, "s1")
    assert report.reason == "plan_not_authorized" and h.adapter.calls == []


def test_plan_for_another_project_is_refused(tmp_path):
    h = RunnerHarness(tmp_path)
    doc = plan_doc(step("s1", task("t1", project_id="other")), project_id="other")
    plan = parse(doc)
    assert not h.runner.check_plan(plan).authorized
    assert h.runner.run_step(plan, "s1").reason == "plan_not_authorized"


def test_too_many_tasks(tmp_path):
    h = RunnerHarness(tmp_path)
    h.runner.limits = replace(h.limits, max_tasks=1)
    plan = parse(plan_doc(step("s1", task("t1")), step("s2", task("t2"))))
    assert "max_tasks" in h.runner.check_plan(plan).errors[0].message


def test_records_hold_no_objectives_or_parameters(tmp_path):
    h = RunnerHarness(tmp_path)
    plan = parse(plan_doc(step("s1", task("t1", parameters={"secret_like": "synthetic-value"}))))
    h.runner.run_step(plan, "s1")
    stored = json.dumps(all_records(h))
    assert "synthetic-value" not in stored and "Synthetic read task." not in stored
    assert Operation.READ.value in stored
