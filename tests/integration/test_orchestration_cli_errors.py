"""DEO-004-R: orchestration commands answer corrupt or unreadable state with structured JSON.

stdout always carries one JSON document with a ``reason``; stderr a short diagnostic; never a
traceback or record content. No Claude, no Cursor CLI, no model, no network.
"""

import io
import json
from pathlib import Path

import pytest
from orchestration_support import DOCS_CONFIG, DOCS_LIMITS, PLANS, TTYInput

from design_orchestrator.cli import main

CONFIG = ["--config", str(DOCS_CONFIG), "--limits", str(DOCS_LIMITS)]
CONFIG_NO_LIMITS = ["--config", str(DOCS_CONFIG)]
SECRET = "sk-should-never-be-printed"


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def cli(*args, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(args), stdout=out, stderr=err, stdin=stdin or io.StringIO(""))
    return code, out.getvalue(), err.getvalue()


def project_root() -> Path:
    code, out, _ = cli("capabilities", *CONFIG)
    assert code == 0
    document = json.loads(out)
    return Path(document["evidence_root"]) / document["project"]["project_id"]


def corrupt(path: Path, content: str = '{"attempt": 1, "plan_id": "' + SECRET) -> None:
    path.unlink()
    path.write_text(content)


def assert_state_corrupt(code, out, err):
    assert code == 6, err
    document = json.loads(out)
    assert document["reason"] == "state_corrupt"
    assert document["review_required"] is True
    assert document["errors"][0]["code"] == "EVIDENCE_ERROR"
    assert SECRET not in out and SECRET not in err
    assert "Traceback" not in err


PLAN_B = str(PLANS / "b-sequence.json")
PLAN_CD = str(PLANS / "cd-write.json")


def test_plan_status_reports_a_truncated_attempt_as_json():
    assert cli("run-step", PLAN_B, "--step", "s1", *CONFIG)[0] == 0
    corrupt(project_root() / "plans" / "plan-b-sequence" / "attempts" / "0001.json")
    assert_state_corrupt(*cli("plan-status", PLAN_B, *CONFIG))


def test_run_step_reports_a_corrupt_state_as_json_and_runs_nothing():
    assert cli("run-step", PLAN_B, "--step", "s1", *CONFIG)[0] == 0
    corrupt(project_root() / "plans" / "plan-b-sequence" / "attempts" / "0001.json")
    code, out, err = cli("run-step", PLAN_B, "--step", "s2", *CONFIG)
    assert_state_corrupt(code, out, err)
    assert json.loads(out)["submitted"] is False


def test_a_corrupt_plan_record_is_reported_by_every_state_command():
    assert cli("run-step", PLAN_CD, "--step", "s1", *CONFIG)[0] == 0
    corrupt(project_root() / "plans" / "plan-cd-write" / "plan.json")
    assert_state_corrupt(*cli("plan-status", PLAN_CD, *CONFIG))
    assert_state_corrupt(*cli("run-step", PLAN_CD, "--step", "s2", *CONFIG))
    assert_state_corrupt(*cli("request-approval", PLAN_CD, "--step", "s2", *CONFIG))


def test_decide_approval_reports_a_corrupt_request_as_json():
    code, out, _ = cli("request-approval", PLAN_CD, "--step", "s2", *CONFIG)
    assert code == 0
    request_id = json.loads(out)["request"]["request_id"]
    corrupt(project_root() / "approvals" / "requests" / f"{request_id}.json")
    code, out, err = cli(
        "decide-approval", request_id, "--approve", "--by", "Ana", *CONFIG_NO_LIMITS, stdin=TTYInput("x\n")
    )
    assert_state_corrupt(code, out, err)


def test_show_evidence_reports_corrupt_evidence_as_json():
    code, out, _ = cli("run-step", PLAN_B, "--step", "s1", *CONFIG)
    run_id = json.loads(out)["result"]["run_id"]
    corrupt(project_root() / "runs" / f"{run_id}.json")
    assert_state_corrupt(*cli("show-evidence", run_id, *CONFIG_NO_LIMITS))


def test_an_unreadable_state_directory_is_reported_as_json(tmp_path):
    assert cli("run-step", PLAN_B, "--step", "s1", *CONFIG)[0] == 0
    attempts = project_root() / "plans" / "plan-b-sequence" / "attempts"
    record = attempts / "0001.json"
    record.chmod(0)
    try:
        if record.stat().st_mode and _can_read(record):
            pytest.skip("running with privileges that ignore file permissions")
        code, out, err = cli("plan-status", PLAN_B, *CONFIG)
    finally:
        record.chmod(0o600)
    assert code in (1, 6)
    document = json.loads(out)
    assert document["reason"] in ("state_unavailable", "state_corrupt")
    assert "Traceback" not in err


def _can_read(path: Path) -> bool:
    try:
        path.read_bytes()
    except PermissionError:
        return False
    return True


def test_run_step_exit_codes_are_unchanged_for_known_outcomes():
    assert cli("run-step", PLAN_B, "--step", "s1", *CONFIG)[0] == 0
    code, out, _ = cli("run-step", PLAN_B, "--step", "s1", *CONFIG)
    assert code == 4 and json.loads(out)["reason"] == "step_already_dispatched"
    code, out, _ = cli("run-step", PLAN_B, "--step", "nope", *CONFIG)
    assert code == 3 and json.loads(out)["reason"] == "unknown_step"
