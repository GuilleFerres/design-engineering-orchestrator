"""SubprocessRunner with small, controlled local Python processes (no Cursor, no network)."""

import os
import threading
import time
from pathlib import Path

import pytest
from cursor_support import write_executable

from design_orchestrator.adapters.process import (
    ProcessOutcome,
    ProcessRequest,
    ProcessSpecError,
    SubprocessRunner,
    minimal_environment,
)

posix_only = pytest.mark.skipif(os.name != "posix", reason="process-group termination is POSIX-only")


def request(executable: Path, *args: str, cwd: Path, timeout: float = 10, out: int = 65536, err: int = 65536, env=None):
    return ProcessRequest(
        argv=(str(executable), *args),
        cwd=cwd,
        env=env if env is not None else {},
        timeout_seconds=timeout,
        max_stdout_bytes=out,
        max_stderr_bytes=err,
    )


def script(tmp_path: Path, body: str) -> Path:
    return write_executable(tmp_path / "bin", body, name="proc")


def test_runs_with_argument_list_and_no_shell(tmp_path):
    exe = script(tmp_path, "import sys, json; print(json.dumps(sys.argv[1:]))\n")
    hostile = "x; touch PWNED && echo $(id) `id` | cat > PWNED2"
    result = SubprocessRunner().run(request(exe, hostile, "--flag", cwd=tmp_path))
    assert result.outcome is ProcessOutcome.EXITED and result.returncode == 0
    assert load_json(result.stdout) == [hostile, "--flag"]
    assert not (tmp_path / "PWNED").exists() and not (tmp_path / "PWNED2").exists()


def test_separates_stdout_and_stderr_and_exit_code(tmp_path):
    exe = script(tmp_path, "import sys; print('out'); print('err', file=sys.stderr); sys.exit(7)\n")
    result = SubprocessRunner().run(request(exe, cwd=tmp_path))
    assert (result.stdout, result.stderr, result.returncode) == (b"out\n", b"err\n", 7)


def test_environment_is_exactly_what_is_given(tmp_path, monkeypatch):
    monkeypatch.setenv("SECRET_TOKEN", "synthetic-secret")
    exe = script(tmp_path, "import os, json; print(json.dumps(sorted(os.environ)))\n")
    result = SubprocessRunner().run(request(exe, cwd=tmp_path, env={"ONLY": "1"}))
    names = set(load_json(result.stdout))
    assert "SECRET_TOKEN" not in names and "ONLY" in names


def load_json(data: bytes):
    import json

    return json.loads(data)


def test_minimal_environment_copies_only_listed_names():
    env = minimal_environment(["HOME", "MISSING"], {"HOME": "/h", "SECRET": "x"}, {"FIXED": "1"})
    assert env == {"HOME": "/h", "FIXED": "1"}


def test_working_directory_is_used(tmp_path):
    exe = script(tmp_path, "import os; print(os.getcwd())\n")
    work = tmp_path / "work"
    work.mkdir()
    result = SubprocessRunner().run(request(exe, cwd=work))
    assert Path(result.stdout.decode().strip()).resolve() == work.resolve()


def test_timeout_is_effective(tmp_path):
    exe = script(tmp_path, "import time; time.sleep(30)\n")
    started = time.monotonic()
    result = SubprocessRunner(grace_seconds=1).run(request(exe, cwd=tmp_path, timeout=0.5))
    assert result.outcome is ProcessOutcome.TIMED_OUT
    assert time.monotonic() - started < 10


def test_process_ignoring_sigterm_is_killed(tmp_path):
    exe = script(tmp_path, "import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nprint('ready', flush=True)\ntime.sleep(30)\n")
    started = time.monotonic()
    result = SubprocessRunner(grace_seconds=0.5).run(request(exe, cwd=tmp_path, timeout=0.5))
    assert result.outcome is ProcessOutcome.TIMED_OUT
    assert time.monotonic() - started < 10


@posix_only
def test_descendants_are_terminated_on_timeout(tmp_path):
    pid_file = tmp_path / "child.pid"
    exe = script(
        tmp_path,
        f"""
        import subprocess, sys, time
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        open({str(pid_file)!r}, "w").write(str(child.pid))
        time.sleep(60)
        """,
    )
    result = SubprocessRunner(grace_seconds=1).run(request(exe, cwd=tmp_path, timeout=1))
    assert result.outcome is ProcessOutcome.TIMED_OUT
    child = int(pid_file.read_text())
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and _alive(child):
        time.sleep(0.05)
    assert not _alive(child)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A zombie still answers kill(0); check its state when /proc is available.
    stat = Path(f"/proc/{pid}/stat")
    if stat.exists():
        try:
            return stat.read_text().split(")")[-1].split()[0] != "Z"
        except OSError:
            return False
    return True


def test_cancellation(tmp_path):
    exe = script(tmp_path, "import time; time.sleep(30)\n")
    cancel = threading.Event()
    threading.Timer(0.3, cancel.set).start()
    started = time.monotonic()
    result = SubprocessRunner(grace_seconds=1).run(request(exe, cwd=tmp_path, timeout=30), cancel)
    assert result.outcome is ProcessOutcome.CANCELLED
    assert time.monotonic() - started < 10


def test_stdout_limit_is_enforced_while_reading(tmp_path):
    exe = script(tmp_path, "import sys, time\nsys.stdout.write('A' * 200000); sys.stdout.flush(); time.sleep(30)\n")
    result = SubprocessRunner(grace_seconds=1).run(request(exe, cwd=tmp_path, timeout=20, out=1024))
    assert result.outcome is ProcessOutcome.OUTPUT_LIMIT_EXCEEDED
    assert result.stdout_exceeded and len(result.stdout) == 1024


def test_stderr_limit_is_enforced(tmp_path):
    exe = script(tmp_path, "import sys\nsys.stderr.write('E' * 50000)\n")
    result = SubprocessRunner().run(request(exe, cwd=tmp_path, err=2048))
    assert result.outcome is ProcessOutcome.OUTPUT_LIMIT_EXCEEDED
    assert result.stderr_exceeded and len(result.stderr) <= 2048


def test_no_deadlock_when_both_pipes_are_filled(tmp_path):
    # Far more than a pipe buffer on each stream, interleaved.
    exe = script(
        tmp_path,
        "import sys\nfor _ in range(200):\n    sys.stdout.write('o' * 4096); sys.stderr.write('e' * 4096)\n",
    )
    result = SubprocessRunner().run(request(exe, cwd=tmp_path, timeout=20, out=2_000_000, err=2_000_000))
    assert result.outcome is ProcessOutcome.EXITED
    assert len(result.stdout) == len(result.stderr) == 200 * 4096


def test_runs_once_without_retry(tmp_path):
    counter = tmp_path / "count"
    exe = script(tmp_path, f"import sys\nopen({str(counter)!r}, 'a').write('x')\nsys.exit(1)\n")
    result = SubprocessRunner().run(request(exe, cwd=tmp_path))
    assert result.returncode == 1 and counter.read_text() == "x"


@pytest.mark.parametrize(
    "argv0",
    ["relative/agent", "", "/nonexistent/agent"],
)
def test_executable_validation(tmp_path, argv0):
    with pytest.raises(ProcessSpecError):
        ProcessRequest((argv0,), tmp_path, {}, 5, 1024, 1024)


def test_non_executable_and_directory_are_rejected(tmp_path):
    plain = tmp_path / "plain"
    plain.write_text("x")
    plain.chmod(0o644)
    for path in (plain, tmp_path):
        with pytest.raises(ProcessSpecError):
            ProcessRequest((str(path),), tmp_path, {}, 5, 1024, 1024)


def test_working_directory_validation(tmp_path):
    exe = script(tmp_path, "print(1)\n")
    for cwd in (Path("relative"), tmp_path / "missing"):
        with pytest.raises(ProcessSpecError):
            ProcessRequest((str(exe),), cwd, {}, 5, 1024, 1024)


@pytest.mark.parametrize("timeout, limit", [(0, 1024), (4000, 1024), (5, 0), (5, 10**9)])
def test_limits_validation(tmp_path, timeout, limit):
    exe = script(tmp_path, "print(1)\n")
    with pytest.raises(ProcessSpecError):
        ProcessRequest((str(exe),), tmp_path, {}, timeout, limit, 1024)


def test_nul_bytes_in_arguments_are_rejected(tmp_path):
    exe = script(tmp_path, "print(1)\n")
    with pytest.raises(ProcessSpecError):
        ProcessRequest((str(exe), "a\x00b"), tmp_path, {}, 5, 1024, 1024)


def test_suite_guard_refuses_real_executables(tmp_path):
    """The autouse guard in conftest.py stops tests from starting real tools such as Cursor CLI."""
    real = Path("/bin/sh") if Path("/bin/sh").exists() else None
    if real is None:
        pytest.skip("no /bin/sh on this platform")
    with pytest.raises(AssertionError, match="temporary executables"):
        SubprocessRunner().run(request(real, "-c", "true", cwd=tmp_path))


# ---------------------------------------------------------------- audit regressions (DEO-003-R)


def test_pre_cancelled_request_never_starts_a_process(tmp_path, monkeypatch):
    from design_orchestrator.adapters import process as process_module

    started = []
    monkeypatch.setattr(process_module.subprocess, "Popen", lambda *a, **k: started.append(a))
    exe = script(tmp_path, "print(1)\n")
    cancel = threading.Event()
    cancel.set()
    result = SubprocessRunner().run(request(exe, cwd=tmp_path), cancel)
    assert result.outcome is ProcessOutcome.CANCELLED and started == []


@posix_only
def test_descendants_are_terminated_after_a_normal_exit(tmp_path):
    pid_file = tmp_path / "child.pid"
    exe = script(
        tmp_path,
        f"""
        import subprocess, sys
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        open({str(pid_file)!r}, "w").write(str(child.pid))
        """,
    )
    result = SubprocessRunner().run(request(exe, cwd=tmp_path, timeout=10))
    assert result.outcome is ProcessOutcome.EXITED and result.returncode == 0
    child = int(pid_file.read_text())
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and _alive(child):
        time.sleep(0.05)
    assert not _alive(child)
