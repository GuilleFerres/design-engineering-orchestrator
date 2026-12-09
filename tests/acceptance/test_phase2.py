"""Phase 2 acceptance: Cursor CLI adapter through the public CLI, with real execution blocked."""

import io
import json

import pytest
from cursor_support import fake_agent, write_executable
from helpers import EXAMPLES

from design_orchestrator.cli import EXIT_FAILED, EXIT_INVALID_INPUT, EXIT_OK, main

PROJECT = EXAMPLES / "projects/demo-cursor"
CONFIG = str(PROJECT / "design-orchestrator.toml")
CURSOR_EXAMPLE = str(PROJECT / "cursor.toml")
TASK = str(EXAMPLES / "tasks/read-cursor.json")


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(args), stdout=out, stderr=err, stdin=io.StringIO(""))
    return code, json.loads(out.getvalue()), err.getvalue()


def local_cursor_config(tmp_path, agent):
    path = tmp_path / "cursor.toml"
    path.write_text(f'config_version = "1.0"\n[cursor]\nexecutable = "{agent}"\nworking_directory = "."\n')
    return str(path)


def test_cursor_adapter_is_disabled_by_default():
    code, result, _ = cli("run", TASK, "--config", CONFIG)
    assert code == 4 and result["status"] == "BLOCKED"
    assert result["errors"][0]["code"] == "ADAPTER_NOT_FOUND"


def test_registered_adapter_never_starts_a_process(tmp_path):
    marker = tmp_path / "invoked"
    agent = write_executable(tmp_path / "bin", f"open({str(marker)!r}, 'w').write('x')\n")
    code, result, err = cli("run", TASK, "--config", CONFIG, "--adapter-config", local_cursor_config(tmp_path, agent))
    assert code == EXIT_FAILED and result["status"] == "FAILED"
    assert result["errors"][0]["code"] == "EXECUTION_FAILED"
    assert "[cursor.real_execution_blocked]" in result["errors"][0]["message"]
    assert "BLOCKED" in err
    assert not marker.exists()


def test_missing_cursor_fails_safely_with_a_clear_error():
    code, result, _ = cli("run", TASK, "--config", CONFIG, "--adapter-config", CURSOR_EXAMPLE)
    assert code == EXIT_FAILED
    assert "[cursor.not_installed]" in result["errors"][0]["message"]


def test_write_is_still_denied_by_policy(tmp_path):
    agent = fake_agent(tmp_path / "bin")
    task = json.loads(open(TASK).read())
    task["operation"] = "WRITE"
    path = tmp_path / "write.json"
    path.write_text(json.dumps(task))
    code, result, _ = cli("run", str(path), "--config", CONFIG, "--adapter-config", local_cursor_config(tmp_path, agent))
    assert code == 4 and result["errors"][0]["code"] == "PERMISSION_DENIED"


def test_invalid_adapter_config_executes_nothing(tmp_path):
    path = tmp_path / "cursor.toml"
    path.write_text('config_version = "1.0"\n[cursor]\nexecutable = "/bin/sh"\nforce = true\n')
    code, result, _ = cli("run", TASK, "--config", CONFIG, "--adapter-config", str(path))
    assert code == EXIT_INVALID_INPUT
    assert "/cursor/force" in {error["path"] for error in result["errors"]}


def test_doctor_with_a_local_fake_agent(tmp_path):
    agent = fake_agent(tmp_path / "bin")
    code, report, err = cli("cursor-doctor", "--adapter-config", local_cursor_config(tmp_path, agent))
    assert code == EXIT_OK and report["ok"] is True
    assert report["inference_performed"] is False and report["real_execution"] == "blocked"
    assert "no inference" in err


def test_doctor_reports_missing_installation():
    code, report, _ = cli("cursor-doctor", "--adapter-config", CURSOR_EXAMPLE)
    assert code == EXIT_FAILED and report["ok"] is False


def test_mock_examples_are_unchanged():
    code, result, _ = cli(
        "run", str(EXAMPLES / "tasks/read-document.json"),
        "--config", str(EXAMPLES / "projects/demo-docs/design-orchestrator.toml"),
    )
    assert code == EXIT_OK and result["status"] == "COMPLETED"
