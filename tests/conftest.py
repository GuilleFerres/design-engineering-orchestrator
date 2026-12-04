"""Pytest fixtures. Helpers live in ``tests/helpers.py``."""

import subprocess
import types
from pathlib import Path

import pytest
from helpers import Harness

from design_orchestrator.adapters import process as process_module


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    return Harness(tmp_path)


@pytest.fixture(autouse=True)
def only_temporary_executables(tmp_path_factory, monkeypatch):
    """Fail any test whose ProcessRunner would start a program outside the pytest temp tree.

    This guarantees that no test can run the installed Cursor CLI (or any other real tool):
    every process the package starts during tests is a script written by the test itself.
    """
    base = tmp_path_factory.getbasetemp().resolve()

    def guarded_popen(argv, *args, **kwargs):
        executable = Path(argv[0]).resolve()
        if base not in executable.parents:
            raise AssertionError(f"tests may only start temporary executables, not {argv[0]}")
        return subprocess.Popen(argv, *args, **kwargs)

    # Only the package's process module sees the guarded Popen; tests keep the real module.
    guarded = types.SimpleNamespace(**vars(subprocess))
    guarded.Popen = guarded_popen
    monkeypatch.setattr(process_module, "subprocess", guarded)
