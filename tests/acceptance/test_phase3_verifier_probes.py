"""Regression probes from the independent verification of phase 3 (DEO-004)."""

import io
import json
import time
from pathlib import Path

from helpers import EXAMPLES

from design_orchestrator.cli import main

CFG = str(EXAMPLES / "projects/demo-docs/design-orchestrator.toml")
PLANS = EXAMPLES / "orchestration/plans"


class _TTY(io.StringIO):
    def isatty(self):
        return True


def _cli(*argv, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), stdout=out, stderr=err, stdin=stdin or io.StringIO())
    return code, out.getvalue()


def _plan(tmp_path, name, **changes):
    doc = json.loads((PLANS / f"{name}.json").read_text())
    doc.update(changes)
    path = tmp_path / f"{name}.json"
    path.write_text(json.dumps(doc))
    return str(path)


def _limits(tmp_path, body):
    path = tmp_path / "limits.toml"
    path.write_text('config_version="1.0"\nproject_id="demo-docs"\n' + body)
    return str(path)


def test_limits_cannot_be_dropped_or_swapped_mid_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    limits = _limits(tmp_path, "[limits]\nmax_steps=1\n")
    plan = _plan(tmp_path, "b-sequence")
    assert _cli("run-step", plan, "--step", "s1", "--config", CFG, "--limits", limits)[0] == 0
    code, out = _cli("run-step", plan, "--step", "s2", "--config", CFG)
    report = json.loads(out)
    assert code == 4 and report["submitted"] is False and report["reason"] == "limits_changed"


def test_expired_request_can_be_requested_again(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    short = _limits(tmp_path, "[approvals]\nttl_seconds=1\n")
    plan = _plan(tmp_path, "cd-write")
    first = json.loads(_cli("request-approval", plan, "--step", "s2", "--config", CFG, "--limits", short)[1])
    time.sleep(1.1)
    code, out = _cli("request-approval", plan, "--step", "s2", "--config", CFG)
    doc = json.loads(out)
    assert code == 0 and doc["status"] == "pending"
    assert doc["request"]["request_id"] != first["request"]["request_id"]
    code, _ = _cli("decide-approval", doc["request"]["request_id"], "--approve", "--by", "alice",
                   "--config", CFG, stdin=_TTY(doc["confirmation_code"] + "\n"))
    assert code == 0
    _cli("run-step", plan, "--step", "s1", "--config", CFG)
    report = json.loads(_cli("run-step", plan, "--step", "s2", "--config", CFG)[1])
    assert report["next_action"] == "verify"


def test_plan_id_with_dot_dot_is_input_error_with_json(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    plan = _plan(tmp_path, "a-read", plan_id="a..b")
    code, out = _cli("run-step", plan, "--step", "s1", "--config", CFG)
    assert code == 3 and "errors" in json.loads(out)
