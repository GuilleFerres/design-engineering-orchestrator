"""CLI acceptance: stdout carries JSON only, stderr diagnostics, documented exit codes."""

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import EXAMPLES

from design_orchestrator import __version__
from design_orchestrator.cli import main

DOCS_CONFIG = str(EXAMPLES / "projects/demo-docs/design-orchestrator.toml")
GLOBAL = str(EXAMPLES / "global/global.toml")
TASKS = EXAMPLES / "tasks"
APPROVALS = str(EXAMPLES / "approvals/write-document.json")


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path / "state"


def cli(*args, stdin=""):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(args), stdout=out, stderr=err, stdin=io.StringIO(stdin))
    return code, out.getvalue(), err.getvalue()


def run_json(*args, stdin=""):
    code, out, err = cli(*args, stdin=stdin)
    return code, json.loads(out), err


def test_validate_task_valid_and_invalid():
    code, document, err = run_json("validate-task", str(TASKS / "read-document.json"))
    assert (code, document["valid"], err) == (0, True, "")
    assert len(document["fingerprint"]) == 64
    code, document, _ = run_json("validate-task", "-", stdin=json.dumps({"contract_version": "1.0"}))
    assert (code, document["valid"]) == (3, False)
    assert document["errors"][0]["code"] == "INVALID_TASK"


def test_validate_task_reports_unsupported_version():
    task = json.loads((TASKS / "read-document.json").read_text())
    task["contract_version"] = "3.0"
    code, document, _ = run_json("validate-task", "-", stdin=json.dumps(task))
    assert code == 3 and document["errors"][0]["code"] == "UNSUPPORTED_CONTRACT_VERSION"


def test_unreadable_or_malformed_input_is_invalid_input(tmp_path):
    code, document, err = run_json("validate-task", "-", stdin="{not json")
    assert code == 3 and document["valid"] is False and "not valid JSON" in err
    code, document, err = run_json("validate-task", str(tmp_path / "missing.json"))
    assert code == 3 and "cannot read" in err


def test_validate_config():
    code, document, _ = run_json("validate-config", DOCS_CONFIG, "--global-config", GLOBAL)
    assert code == 0
    assert document["effective_config"]["widened_operations"] == ["WRITE"]


def test_validate_config_invalid(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text('contract_version = "1.0"\nproject_id = "x"\n')
    code, document, err = run_json("validate-config", str(bad))
    assert code == 3 and document["valid"] is False
    assert document["errors"][0]["code"] == "INVALID_CONFIG"
    assert "invalid" in err


def test_run_read_completes(isolated_state):
    code, result, err = run_json("run", str(TASKS / "read-document.json"), "--config", DOCS_CONFIG, "--global-config", GLOBAL)
    assert code == 0 and result["status"] == "COMPLETED"
    assert Path(result["evidence_ref"]).is_relative_to(isolated_state)
    assert "evidence:" in err


def test_run_write_without_approval_is_blocked():
    code, result, _ = run_json("run", str(TASKS / "write-document.json"), "--config", DOCS_CONFIG, "--global-config", GLOBAL)
    assert code == 4 and result["status"] == "BLOCKED"
    assert result["errors"][0]["code"] == "APPROVAL_REQUIRED"


def test_run_write_with_simulated_approval_requires_review():
    code, result, err = run_json("run", str(TASKS / "write-document.json"), "--config", DOCS_CONFIG,
                                 "--global-config", GLOBAL, "--approvals", APPROVALS)
    assert code == 6 and result["status"] == "REQUIRES_REVIEW"
    assert result["verification_status"] == "PENDING"
    assert "SIMULATED" in err


def test_run_failed_execution_exit_code():
    task = json.loads((TASKS / "read-document.json").read_text())
    task["parameters"] = {"mock_scenario": "execution_error"}
    code, result, _ = run_json("run", "-", "--config", DOCS_CONFIG, stdin=json.dumps(task))
    assert code == 5 and result["status"] == "FAILED"


def test_run_invalid_task_records_evidence_and_exits_3():
    code, result, err = run_json("run", "-", "--config", DOCS_CONFIG, stdin="[]")
    assert code == 3 and result["status"] == "FAILED" and result["evidence_ref"]


def test_run_with_invalid_config_executes_nothing(tmp_path):
    bad = tmp_path / "bad.toml"
    bad.write_text("nonsense = true\n")
    code, document, err = run_json("run", str(TASKS / "read-document.json"), "--config", str(bad))
    assert code == 3 and "nothing was executed" in err


def test_run_with_invalid_approvals_file(tmp_path):
    bad = tmp_path / "approvals.json"
    bad.write_text(json.dumps([{"approval_id": "x"}]))
    code, document, err = run_json("run", str(TASKS / "write-document.json"), "--config", DOCS_CONFIG, "--approvals", str(bad))
    assert code == 3 and document["errors"][0]["code"] == "INVALID_APPROVAL"


# ------------------------------------------------------------------ installed entry point


def entry_point(*args, stdin="", env_state):
    env = dict(os.environ, XDG_STATE_HOME=str(env_state))
    script = Path(sys.executable).parent / "design-orchestrator"
    command = [str(script)] if script.exists() else [sys.executable, "-m", "design_orchestrator"]
    return subprocess.run([*command, *args], input=stdin, capture_output=True, text=True, env=env, timeout=60)


def test_entry_point_version_help_and_usage(isolated_state):
    version = entry_point("--version", env_state=isolated_state)
    assert (version.returncode, version.stdout.strip()) == (0, f"design-orchestrator {__version__}")
    help_ = entry_point("--help", env_state=isolated_state)
    assert help_.returncode == 0 and "validate-task" in help_.stdout and "Exit codes" in help_.stdout
    usage = entry_point("run", env_state=isolated_state)
    assert usage.returncode == 2 and usage.stdout == "" and "--config" in usage.stderr


def test_entry_point_separates_stdout_and_stderr(isolated_state):
    proc = entry_point("run", str(TASKS / "write-document.json"), "--config", DOCS_CONFIG,
                       "--global-config", GLOBAL, "--approvals", APPROVALS, env_state=isolated_state)
    assert proc.returncode == 6
    assert json.loads(proc.stdout)["status"] == "REQUIRES_REVIEW"  # stdout is exactly one JSON document
    assert all(line.startswith("design-orchestrator: ") for line in proc.stderr.splitlines())


def test_approval_cannot_be_replayed_across_cli_runs():
    args = ("run", str(TASKS / "write-document.json"), "--config", DOCS_CONFIG, "--global-config", GLOBAL, "--approvals", APPROVALS)
    first, _, _ = run_json(*args)
    second, result, _ = run_json(*args)
    assert first == 6
    assert second == 4 and result["errors"][0]["code"] == "INVALID_APPROVAL"


def test_task_and_approvals_cannot_both_come_from_stdin():
    code, out, err = cli("run", "-", "--config", DOCS_CONFIG, "--approvals", "-")
    assert code == 2 and out == "" and "stdin" in err
