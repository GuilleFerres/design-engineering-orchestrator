"""Diagnostics for the Cursor CLI installation, separate from task execution.

Only two local commands are run: ``<executable> --version`` and ``<executable> --help``. No
prompt is sent, no inference is requested, and no authentication is attempted. Checking the
authentication status (``agent status``) needs the network and account data, so it is reported
as ``not_checked``. Outputs are parsed, never stored or echoed in full.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from ..process import ProcessOutcome, ProcessRequest, ProcessRunner, ProcessSpecError, minimal_environment
from .adapter import FIXED_ENVIRONMENT, FORBIDDEN_FLAGS, check_executable
from .config import CursorConfig
from .errors import CursorError

# Versions whose ``--help`` output was inspected for this phase (see docs/adapters/cursor.md).
TESTED_VERSIONS = frozenset({"2026.12.02-8b70b6c"})
VERSION_PATTERN = re.compile(r"^\s*(\d{4}\.\d{2}\.\d{2}-[0-9a-f]{6,40})\s*$")
REQUIRED_FLAGS = ("--print", "--output-format", "--mode", "--sandbox", "--workspace", "--model")
DIAGNOSTIC_TIMEOUT_SECONDS = 15
DIAGNOSTIC_OUTPUT_LIMIT = 256 * 1024


@dataclass
class DiagnosticReport:
    checks: list[dict[str, str]] = field(default_factory=list)
    version: str | None = None

    def add(self, name: str, status: str, detail: str) -> None:
        self.checks.append({"name": name, "status": status, "detail": detail})

    @property
    def ok(self) -> bool:
        return all(check["status"] in ("ok", "warning", "not_checked") for check in self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "adapter": "cursor",
            "ok": self.ok,
            "version": self.version,
            "real_execution": "blocked",
            "inference_performed": False,
            "checks": self.checks,
        }


def _option_entry(help_text: str, flag: str) -> str:
    """Text of one option's entry: from its line up to the next line that starts an option."""
    lines = help_text.splitlines()
    for index, line in enumerate(lines):
        if _flag_present(line, flag) and line.lstrip().startswith("-"):
            entry = [line]
            for following in lines[index + 1 :]:
                if following.lstrip().startswith("-") or not following.strip():
                    break
                entry.append(following)
            return "\n".join(entry)
    return ""


def _flag_present(help_text: str, flag: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(flag)}(?![\w-])", help_text) is not None


def diagnose(
    config: CursorConfig,
    runner: ProcessRunner,
    *,
    environ: Mapping[str, str] | None = None,
) -> DiagnosticReport:
    report = DiagnosticReport()
    report.add("configuration", "ok", "provider configuration is valid")
    try:
        check_executable(config.executable)
    except CursorError as exc:
        report.add("executable", "failed", exc.failure.value)
        report.add("authentication", "not_checked", "requires external communication")
        return report
    report.add("executable", "ok", "authorized executable found")

    env = minimal_environment(config.env_passthrough, environ, FIXED_ENVIRONMENT)

    def run(flag: str) -> str | None:
        try:
            request = ProcessRequest(
                argv=(config.executable, flag),
                cwd=config.working_directory,
                env=env,
                timeout_seconds=DIAGNOSTIC_TIMEOUT_SECONDS,
                max_stdout_bytes=DIAGNOSTIC_OUTPUT_LIMIT,
                max_stderr_bytes=DIAGNOSTIC_OUTPUT_LIMIT,
            )
            result = runner.run(request, threading.Event())
        except (ProcessSpecError, CursorError):
            return None
        if result.outcome is not ProcessOutcome.EXITED or result.returncode != 0:
            return None
        return result.stdout.decode("utf-8", errors="replace")

    version_text = run("--version")
    match = VERSION_PATTERN.match(version_text or "")
    if match is None:
        report.add("version", "failed", "could not read a recognizable version")
    else:
        report.version = match.group(1)
        if report.version in TESTED_VERSIONS:
            report.add("version", "ok", "version matches an inspected version")
        else:
            report.add("version", "warning", "version was not inspected; option checks decide compatibility")

    help_text = run("--help")
    if help_text is None:
        report.add("options", "failed", "could not read --help")
    else:
        missing = [flag for flag in REQUIRED_FLAGS if not _flag_present(help_text, flag)]
        if missing:
            report.add("options", "failed", "missing required options: " + ", ".join(missing))
        else:
            report.add("options", "ok", "all required options are announced")
        formats_ok = re.search(r"\bjson\b", _option_entry(help_text, "--output-format")) is not None
        mode_entry = _option_entry(help_text, "--mode")
        modes_ok = all(re.search(rf"\b{mode}\b", mode_entry) for mode in ("ask", "plan"))
        sandbox_ok = re.search(r"\benabled\b", _option_entry(help_text, "--sandbox")) is not None
        report.add(
            "sandbox_option",
            "ok" if sandbox_ok else "failed",
            "--sandbox enabled announced" if sandbox_ok else "--sandbox enabled not announced",
        )
        report.add(
            "output_format",
            "ok" if formats_ok else "failed",
            "json output announced" if formats_ok else "json output not announced",
        )
        report.add(
            "read_only_modes",
            "ok" if modes_ok else "failed",
            "ask and plan modes announced" if modes_ok else "read-only modes not announced",
        )
        present = sorted(flag for flag in FORBIDDEN_FLAGS if flag.startswith("--") and _flag_present(help_text, flag))
        report.add(
            "forbidden_options",
            "ok",
            "never used by the adapter: " + (", ".join(present) if present else "none announced"),
        )
    report.add("authentication", "not_checked", "requires external communication (agent status)")
    return report
