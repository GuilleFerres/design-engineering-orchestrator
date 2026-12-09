"""Phase 3 acceptance: an orchestrator drives the engine only through the CLI.

Synthetic examples A-H (examples/orchestration) run end to end with the simulated adapter. The
"person" deciding approvals is simulated with a fake interactive terminal. No Claude session,
no Cursor CLI, no model, no network.
"""

import io
import json

import pytest
from cursor_support import fake_agent
from helpers import EXAMPLES
from orchestration_support import DOCS_CONFIG, DOCS_LIMITS, PLANS, TTYInput

from design_orchestrator.cli import build_parser, main

CONFIG = ["--config", str(DOCS_CONFIG), "--limits", str(DOCS_LIMITS)]
CONFIG_NO_LIMITS = ["--config", str(DOCS_CONFIG)]


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path / "state"


def cli(*args, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(args), stdout=out, stderr=err, stdin=stdin or io.StringIO(""))
    return code, json.loads(out.getvalue()) if out.getvalue() else None, err.getvalue()


def plan(name):
    return str(PLANS / f"{name}.json")


def run_step(name, step_id):
    return cli("run-step", plan(name), "--step", step_id, *CONFIG)


def request(name, step_id):
    code, document, _ = cli("request-approval", plan(name), "--step", step_id, *CONFIG)
    assert code == 0
    return document


def decide(request_doc, *flags, by="Ana", typed=None):
    typed = request_doc["confirmation_code"] if typed is None else typed
    return cli(
        "decide-approval", request_doc["request"]["request_id"], *flags, "--by", by, *CONFIG_NO_LIMITS,
        stdin=TTYInput(typed + "\n"),
    )


# ------------------------------------------------------------------ A-H


def test_a_read_completes():
    code, report, err = run_step("a-read", "s1")
    assert code == 0 and report["result"]["status"] == "COMPLETED"
    assert report["next_action"] == "done" and "next_action: done" in err


def test_b_dependent_plan_runs_in_order():
    assert run_step("b-sequence", "s3")[1]["reason"] == "dependency_not_satisfied"
    assert run_step("b-sequence", "s1")[1]["next_action"] == "continue"
    assert run_step("b-sequence", "s2")[1]["next_action"] == "continue"
    code, report, _ = run_step("b-sequence", "s3")
    assert code == 0 and report["next_action"] == "done"
    status = cli("plan-status", plan("b-sequence"), *CONFIG)[1]
    # The refused first call was never submitted, so it is not an attempt.
    assert status["done"] and status["attempts_used"] == 3


def test_c_write_is_blocked_without_approval():
    run_step("cd-write", "s1")
    code, report, _ = run_step("cd-write", "s2")
    assert code == 4 and report["result"]["status"] == "BLOCKED"
    assert report["result"]["execution_status"] == "NOT_EXECUTED"
    assert report["next_action"] == "request_approval"
    assert report["result"]["errors"][0]["code"] == "APPROVAL_REQUIRED"


def test_d_person_approves_then_simulated_write_runs_and_is_verified():
    run_step("cd-write", "s1")
    run_step("cd-write", "s2")
    requested = request("cd-write", "s2")
    assert requested["status"] == "pending" and "decide-approval" in requested["how_to_decide"]
    assert run_step("cd-write", "s2")[1]["next_action"] == "await_approval"

    code, decision, err = decide(requested, "--approve")
    assert code == 0 and decision["recorded"] and decision["decision"]["approval"]["approved_by"] == "Ana"
    assert "APPROVAL REQUEST" in err and requested["request"]["task_fingerprint"] in err

    code, report, _ = run_step("cd-write", "s2")
    assert code == 6 and report["result"]["status"] == "REQUIRES_REVIEW"
    assert report["next_action"] == "verify"
    code, report, _ = run_step("cd-write", "s3")
    assert code == 0 and report["result"]["verification_status"] == "VERIFIED"
    assert report["next_action"] == "done"


def test_e_simulated_write_pending_verification():
    requested = request("e-pending", "s1")
    decide(requested, "--approve")
    code, report, _ = run_step("e-pending", "s1")
    assert code == 6 and report["result"]["verification_status"] == "PENDING"
    assert report["reason"] == "verification_required"
    assert run_step("e-pending", "s1")[1]["reason"] == "step_already_dispatched"
    assert run_step("e-pending", "s2")[1]["reason"] == "dependency_not_satisfied"
    status = cli("plan-status", plan("e-pending"), *CONFIG)[1]
    assert status["next_step"] == "s3" and not status["done"]


def test_f_usage_limit_stops_without_retry():
    code, report, _ = run_step("f-usage-limit", "s1")
    assert code == 5 and report["reason"] == "usage_limit" and report["next_action"] == "stop"
    assert run_step("f-usage-limit", "s1")[1]["reason"] == "step_already_dispatched"
    assert run_step("f-usage-limit", "s2")[1]["reason"] == "dependency_not_satisfied"


def test_g_invalid_result_requires_review():
    code, report, _ = run_step("g-invalid-result", "s1")
    assert code == 5 and report["reason"] == "invalid_result" and report["review_required"] is True
    assert report["result"]["data"] == {}


def test_h_privilege_escalation_is_refused():
    code, check, _ = cli("validate-plan", plan("h-escalation"), *CONFIG)
    assert code == 4 and check["authorized"] is False
    messages = " ".join(e["message"] for s in check["steps"] for e in s["errors"])
    assert "requires_approval" in messages and "DESTRUCTIVE" in messages
    code, report, _ = run_step("h-escalation", "s1")
    assert code == 4 and report["reason"] == "plan_not_authorized" and report["result"] is None
    code, _, err = cli("validate-plan", plan("h-escalation"), "--config", str(DOCS_CONFIG),
                       "--limits", str(EXAMPLES / "orchestration/limits-escalation.toml"))
    assert code == 3 and "limits are invalid" in err


# ------------------------------------------------------------------ approvals cannot be self-granted


def test_decision_requires_an_interactive_terminal():
    requested = request("cd-write", "s2")
    code, document, _ = cli("decide-approval", requested["request"]["request_id"], "--approve", "--by", "Ana",
                            *CONFIG_NO_LIMITS, stdin=io.StringIO(requested["confirmation_code"] + "\n"))
    assert code == 4 and document["recorded"] is False


def test_decision_requires_the_typed_fingerprint():
    requested = request("cd-write", "s2")
    code, document, _ = decide(requested, "--approve", typed="wrong")
    assert code == 4 and document["recorded"] is False
    assert cli("plan-status", plan("cd-write"), *CONFIG)[1]["steps"][1]["approval"] == "pending"


def test_the_requester_cannot_approve_its_own_request():
    requested = request("cd-write", "s2")
    code, document, _ = decide(requested, "--approve", by="orchestrator")
    assert code == 4 and "cannot decide its own request" in document["errors"][0]["message"]


def test_a_decision_cannot_be_changed():
    requested = request("cd-write", "s2")
    assert decide(requested, "--reject")[0] == 0
    code, document, _ = decide(requested, "--approve")
    assert code == 4 and "already decided" in document["errors"][0]["message"]
    run_step("cd-write", "s1")
    assert run_step("cd-write", "s2")[1]["reason"] == "approval_rejected"


def test_unknown_request():
    code, _, err = cli("decide-approval", "req-unknown", "--approve", "--by", "Ana", *CONFIG_NO_LIMITS, stdin=TTYInput("x\n"))
    assert code == 3 and "not found" in err


@pytest.mark.parametrize("flag, verb", [("--approve", "approve"), ("--reject", "reject")])
def test_confirmation_prompt_names_the_decision(flag, verb):
    # Manual test of 2026-12-09: the reject prompt read "to rejecte this task".
    err = decide(request("cd-write", "s2"), flag)[2]
    assert f"to {verb} this task: " in err


def test_unknown_request_names_the_evidence_root_it_searched(isolated_state):
    code, document, err = cli("decide-approval", "req-unknown", "--reject", "--by", "Ana", *CONFIG_NO_LIMITS, stdin=TTYInput("x\n"))
    assert code == 3
    assert f"searched in {isolated_state / 'design-orchestrator' / 'evidence'}" in err
    assert "XDG_STATE_HOME" in err
    assert document == {"errors": [{"code": "INVALID_APPROVAL", "message": "approval request not found"}]}


def test_read_steps_need_no_approval_request():
    code, _, err = cli("request-approval", plan("a-read"), "--step", "s1", *CONFIG)
    assert code == 3 and "does not require an approval" in err


# ------------------------------------------------------------------ evidence and capabilities


def test_show_evidence_is_read_only_and_scoped_to_the_project():
    run_id = run_step("a-read", "s1")[1]["result"]["run_id"]
    code, document, _ = cli("show-evidence", run_id, *CONFIG_NO_LIMITS)
    assert code == 0 and document["evidence"]["run_id"] == run_id
    assert "objective" not in json.dumps(document["evidence"])
    other = str(EXAMPLES / "projects/demo-readonly/design-orchestrator.toml")
    assert cli("show-evidence", run_id, "--config", other)[0] == 3
    assert cli("show-evidence", "../../etc", *CONFIG_NO_LIMITS)[0] == 3


def test_capabilities_reports_project_limits_and_blocked_cursor():
    cursor = str(EXAMPLES / "projects/demo-cursor/cursor.toml")
    code, document, _ = cli("capabilities", *CONFIG, "--adapter-config", cursor)
    assert code == 0 and document["project"]["project_id"] == "demo-docs"
    executions = {a["adapter_id"]: a["execution"] for a in document["adapters"]}
    assert executions["cursor"].startswith("blocked") and executions["mock"].startswith("simulated")
    assert document["orchestration_limits"]["max_tasks"] == 5
    assert "DESTRUCTIVE" not in document["orchestration_limits"]["allowed_operations"]


def test_missing_configuration_stops_safely(tmp_path):
    code, _, err = cli("capabilities", "--config", str(tmp_path / "missing.toml"))
    assert code == 3 and "nothing was executed" in err
    code, _, err = cli("run-step", plan("a-read"), "--step", "s1", "--config", str(DOCS_CONFIG),
                       "--limits", str(tmp_path / "missing.toml"))
    assert code == 3


def test_cursor_steps_stay_blocked(tmp_path):
    agent = fake_agent(tmp_path / "bin")
    cursor_toml = (EXAMPLES / "projects/demo-cursor/cursor.toml").read_text()
    cursor_toml = cursor_toml.replace("/opt/synthetic/cursor-agent/bin/agent", str(agent))
    cursor_toml = cursor_toml.replace('working_directory = "."', f'working_directory = "{tmp_path}"')
    (tmp_path / "cursor.toml").write_text(cursor_toml)
    doc = json.loads((PLANS / "a-read.json").read_text())
    doc["project_id"] = "demo-cursor"
    doc["steps"][0]["task"].update(project_id="demo-cursor", adapter="cursor", resources=[{"type": "document", "id": "guide-1"}])
    path = tmp_path / "cursor-plan.json"
    path.write_text(json.dumps(doc))
    code, report, _ = cli("run-step", str(path), "--step", "s1",
                          "--config", str(EXAMPLES / "projects/demo-cursor/design-orchestrator.toml"),
                          "--adapter-config", str(tmp_path / "cursor.toml"))
    assert report["result"]["status"] == "FAILED" and report["next_action"] == "stop"
    assert "real_execution_blocked" in json.dumps(report["result"]["errors"])


def test_help_lists_generic_orchestration_commands():
    names = set(build_parser()._subparsers._group_actions[0].choices)
    assert {"capabilities", "validate-plan", "run-step", "plan-status", "request-approval",
            "decide-approval", "show-evidence"} <= names
    assert not any("claude" in name for name in names)
