"""Test support for the Cursor adapter. Never runs Cursor CLI, a model, or the network.

Fake executables are small Python scripts written to a temporary directory and named ``agent``
so that they pass the executable-name check.
"""

from __future__ import annotations

import json
import sys
import textwrap
import threading
from pathlib import Path
from typing import Any

from helpers import REPO_ROOT

from design_orchestrator.adapters.cursor import CursorConfig
from design_orchestrator.adapters.cursor.errors import CursorError, CursorFailure
from design_orchestrator.adapters.process import ProcessOutcome, ProcessRequest, ProcessResult
from design_orchestrator.contracts import ExecutionContext, Operation

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "cursor"
RUN_ID = "b" * 32


def context(operation: Operation = Operation.READ, timeout: int = 30, run_id: str = RUN_ID) -> ExecutionContext:
    return ExecutionContext(run_id, "demo", "c" * 64, operation, timeout, None)


def fixture_names() -> list[str]:
    return sorted(path.stem for path in FIXTURES.glob("*.json"))


def load_fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def fixture_result(name: str, task_id: str = "task-1", run_id: str = RUN_ID) -> ProcessResult:
    doc = load_fixture(name)
    stdout = doc["stdout"].replace("{{task_id}}", task_id).replace("{{run_id}}", run_id)
    return ProcessResult(
        outcome=ProcessOutcome(doc["process_outcome"]),
        returncode=doc["returncode"],
        stdout=stdout.encode("utf-8"),
        stderr=doc["stderr"].encode("utf-8"),
        stdout_exceeded=doc["stdout_exceeded"],
    )


class FakeRunner:
    """Records every request and returns a canned result (or a fixture rendered per request)."""

    def __init__(self, result: ProcessResult | None = None, fixture: str | None = None) -> None:
        self.result = result
        self.fixture = fixture
        self.requests: list[ProcessRequest] = []

    def run(self, request: ProcessRequest, cancel: threading.Event | None = None) -> ProcessResult:
        self.requests.append(request)
        if self.fixture is not None:
            prompt = request.argv[-1]
            task_id = _field(prompt, "task_id")
            run_id = _field(prompt, "run_id")
            return fixture_result(self.fixture, task_id, run_id)
        assert self.result is not None
        return self.result


class ExplodingRunner:
    def __init__(self) -> None:
        self.calls = 0

    def run(self, request: ProcessRequest, cancel: threading.Event | None = None) -> ProcessResult:
        self.calls += 1
        raise CursorError(CursorFailure.PROCESS_FAILED)


def _field(prompt: str, name: str) -> str:
    for line in prompt.splitlines():
        if line.startswith(f"- {name}: "):
            return line.split(": ", 1)[1]
    raise AssertionError(f"{name} not in prompt")


def write_executable(directory: Path, body: str, name: str = "agent") -> Path:
    """Write a Python script with an absolute interpreter shebang and make it executable."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(f"#!{sys.executable}\n" + textwrap.dedent(body), encoding="utf-8")
    path.chmod(0o755)
    return path


def fake_agent(directory: Path, fixture: str = "success", log: Path | None = None, version: str = "2026.12.02-8b70b6c") -> Path:
    """A fake ``agent``: answers --version/--help locally and replays a synthetic fixture for -p."""
    help_text = (
        "Usage: agent [options]\n  --print\n  --output-format <format> text | json | stream-json\n"
        "  --mode <mode> plan ask\n  --sandbox <mode> enabled disabled\n  --workspace <path>\n  --model <model>\n"
        "  --force\n  --approve-mcps\n"
    )
    return write_executable(
        directory,
        f"""
        import json, os, sys
        FIXTURE = {str(FIXTURES / (fixture + '.json'))!r}
        LOG = {str(log) if log else ''!r}
        args = sys.argv[1:]
        if LOG:
            with open(LOG, "w", encoding="utf-8") as handle:
                json.dump({{"argv": args, "env": dict(os.environ), "cwd": os.getcwd()}}, handle)
        if args == ["--version"]:
            print({version!r}); sys.exit(0)
        if args == ["--help"]:
            sys.stdout.write({help_text!r}); sys.exit(0)
        prompt = args[-1]
        ids = {{}}
        for line in prompt.splitlines():
            for name in ("task_id", "run_id"):
                if line.startswith("- " + name + ": "):
                    ids[name] = line.split(": ", 1)[1]
        doc = json.load(open(FIXTURE, encoding="utf-8"))
        out = doc["stdout"].replace("{{{{task_id}}}}", ids["task_id"]).replace("{{{{run_id}}}}", ids["run_id"])
        sys.stdout.write(out)
        sys.stderr.write(doc["stderr"])
        sys.exit(doc["returncode"])
        """,
    )


def cursor_config(tmp_path: Path, executable: Path | None = None, **overrides: Any) -> CursorConfig:
    workspace = tmp_path / "workspace"
    workspace.mkdir(exist_ok=True)
    values: dict[str, Any] = {
        "executable": str(executable or (tmp_path / "bin" / "agent")),
        "working_directory": workspace,
        "timeout_seconds": 20,
    }
    values.update(overrides)
    return CursorConfig(**values)
