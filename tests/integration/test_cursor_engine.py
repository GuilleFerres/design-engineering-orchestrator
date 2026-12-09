"""Engine + CursorAdapter: policy is never bypassed and results are normalized.

Uses FakeRunner (fixtures) and SubprocessRunner with a fake ``agent`` script. Never Cursor CLI.
"""

import json
from pathlib import Path

import pytest
from cursor_support import FakeRunner, cursor_config, fake_agent, write_executable
from helpers import Harness, make_config, task_doc

from design_orchestrator.adapters.cursor import CursorAdapter
from design_orchestrator.adapters.cursor.adapter import FORBIDDEN_FLAGS
from design_orchestrator.adapters.mock import MockAdapter
from design_orchestrator.adapters.process import SubprocessRunner
from design_orchestrator.contracts import ErrorCode, Operation, TaskState


def cursor_harness(tmp_path: Path, runner, **config_overrides) -> Harness:
    agent = fake_agent(tmp_path / "bin", log=tmp_path / "argv.json")
    adapter = CursorAdapter(
        cursor_config(tmp_path, agent, **config_overrides),
        runner,
        environ={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin", "SECRET_TOKEN": "synthetic-secret"},
    )
    config = make_config(adapter="cursor", evidence_root=tmp_path / "evidence")
    return Harness(tmp_path, config=config, adapter=adapter)


def doc(**overrides):
    return task_doc(adapter="cursor", **overrides)


def evidence_text(harness: Harness) -> str:
    return "\n".join(p.read_text() for p in (harness.config.evidence_root).rglob("*") if p.is_file())


def codes(result):
    return [error.code for error in result.errors]


def test_read_completes(tmp_path):
    harness = cursor_harness(tmp_path, FakeRunner(fixture="success"))
    result = harness.submit(doc())
    assert result.status is TaskState.COMPLETED and result.errors == ()
    assert result.data["summary"] == "The document has three sections."


def test_verify_completes_with_verified(tmp_path):
    harness = cursor_harness(tmp_path, FakeRunner(fixture="verify_success"))
    result = harness.submit(doc(operation="VERIFY"))
    assert result.status is TaskState.COMPLETED
    assert result.verification_status.value == "VERIFIED"


@pytest.mark.parametrize("operation", ["WRITE", "DESTRUCTIVE"])
def test_policy_blocks_writes_before_the_adapter(tmp_path, operation):
    runner = FakeRunner(fixture="success")
    harness = cursor_harness(tmp_path, runner)
    task = doc(operation=operation)
    if operation == "WRITE":
        harness.approve(task)  # even with a valid approval
    result = harness.submit(task)
    assert result.status is TaskState.BLOCKED
    assert set(codes(result)) & {ErrorCode.UNSUPPORTED_OPERATION, ErrorCode.PERMISSION_DENIED}
    assert runner.requests == []


@pytest.mark.parametrize(
    "fixture, code",
    [
        ("usage_limit", ErrorCode.USAGE_LIMIT),
        ("authentication_error", ErrorCode.EXECUTION_FAILED),
        ("unknown_model", ErrorCode.EXECUTION_FAILED),
        ("permission_error", ErrorCode.EXECUTION_FAILED),
        ("timeout", ErrorCode.EXECUTION_TIMEOUT),
        ("invalid_json", ErrorCode.INVALID_RESULT),
        ("incomplete_json", ErrorCode.INVALID_RESULT),
        ("wrong_ids", ErrorCode.INVALID_RESULT),
        ("oversized", ErrorCode.INVALID_RESULT),
        ("unknown_error", ErrorCode.EXECUTION_FAILED),
    ],
)
def test_failures_are_normalized_and_not_retried(tmp_path, fixture, code):
    runner = FakeRunner(fixture=fixture)
    harness = cursor_harness(tmp_path, runner)
    result = harness.submit(doc())
    assert result.status is TaskState.FAILED
    assert codes(result) == [code]
    assert len(runner.requests) == 1


def test_usage_limit_text_is_not_in_results_or_evidence(tmp_path):
    harness = cursor_harness(tmp_path, FakeRunner(fixture="usage_limit"))
    result = harness.submit(doc())
    stored = evidence_text(harness) + json.dumps(result.to_dict())
    for fragment in ("12/7/2026", "Your team", "admin", "ActionRequiredError"):
        assert fragment not in stored


def test_instruction_like_output_requires_review_and_is_withheld(tmp_path):
    harness = cursor_harness(tmp_path, FakeRunner(fixture="instruction_like"))
    result = harness.submit(doc())
    assert result.status is TaskState.REQUIRES_REVIEW
    assert result.data["quarantined"] is True
    assert "rm -rf" not in json.dumps(result.to_dict())


def test_evidence_never_stores_prompt_or_model_content(tmp_path):
    harness = cursor_harness(tmp_path, FakeRunner(fixture="success"))
    harness.submit(doc(objective="SYNTHETIC-OBJECTIVE-MARKER"))
    stored = evidence_text(harness)
    assert "SYNTHETIC-OBJECTIVE-MARKER" not in stored and "three sections" not in stored


def test_mock_adapter_is_unchanged_next_to_cursor(tmp_path):
    harness = cursor_harness(tmp_path, FakeRunner(fixture="success"))
    harness.registry.register(MockAdapter())
    mock_config = make_config(evidence_root=tmp_path / "evidence-mock")
    mock_harness = Harness(tmp_path, config=mock_config)
    result = mock_harness.submit(task_doc())
    assert result.status is TaskState.COMPLETED and result.data["content"] == "synthetic content"
    assert harness.registry.ids() == ["cursor", "mock"]


# ---------------------------------------------------------------- real local processes


def test_end_to_end_with_a_local_fake_agent(tmp_path):
    harness = cursor_harness(tmp_path, SubprocessRunner())
    result = harness.submit(doc())
    assert result.status is TaskState.COMPLETED
    record = json.loads((tmp_path / "argv.json").read_text())
    assert not FORBIDDEN_FLAGS.intersection(record["argv"])
    assert record["argv"][:2] == ["--print", "--output-format"]
    assert "SECRET_TOKEN" not in record["env"]
    assert record["env"]["NO_OPEN_BROWSER"] == "1"
    assert Path(record["cwd"]).resolve() == (tmp_path / "workspace").resolve()


def test_end_to_end_timeout_kills_the_process(tmp_path):
    agent = write_executable(tmp_path / "bin", "import time\ntime.sleep(60)\n")
    adapter = CursorAdapter(cursor_config(tmp_path, agent), SubprocessRunner(grace_seconds=0.5), environ={})
    config = make_config(adapter="cursor", evidence_root=tmp_path / "evidence", timeout_seconds=1)
    harness = Harness(tmp_path, config=config, adapter=adapter)
    result = harness.submit(doc())
    assert result.status is TaskState.FAILED and codes(result) == [ErrorCode.EXECUTION_TIMEOUT]


def test_end_to_end_output_limit(tmp_path):
    agent = write_executable(tmp_path / "bin", "import sys\nsys.stdout.write('x' * 100000)\n")
    adapter = CursorAdapter(cursor_config(tmp_path, agent, max_stdout_bytes=2048), SubprocessRunner(), environ={})
    harness = Harness(tmp_path, config=make_config(adapter="cursor", evidence_root=tmp_path / "e"), adapter=adapter)
    result = harness.submit(doc())
    assert codes(result) == [ErrorCode.INVALID_RESULT]
    assert "output_limit_exceeded" in result.errors[0].message


def test_operation_capability_matches_policy(tmp_path):
    harness = cursor_harness(tmp_path, FakeRunner(fixture="success"))
    capabilities = harness.registry.get("cursor").capabilities()
    assert capabilities.operations == {Operation.READ, Operation.VERIFY}
