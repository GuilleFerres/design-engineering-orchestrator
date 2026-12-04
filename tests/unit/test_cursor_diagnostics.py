"""Cursor diagnostics: local --version/--help only, never inference or authentication."""

import json

from cursor_support import cursor_config, fake_agent, write_executable

from design_orchestrator.adapters.cursor.diagnostics import diagnose
from design_orchestrator.adapters.process import SubprocessRunner


def statuses(report):
    return {check["name"]: check["status"] for check in report.checks}


def test_inspected_version_and_options(tmp_path):
    log = tmp_path / "argv.json"
    agent = fake_agent(tmp_path / "bin", log=log)
    report = diagnose(cursor_config(tmp_path, agent), SubprocessRunner())
    result = statuses(report)
    assert report.ok and report.version == "2026.12.02-8b70b6c"
    assert result["version"] == result["options"] == result["output_format"] == "ok"
    assert result["authentication"] == "not_checked"
    document = report.to_dict()
    assert document["inference_performed"] is False and document["real_execution"] == "blocked"
    # Only --version and --help were run (the log keeps the last invocation).
    assert json.loads(log.read_text())["argv"] == ["--help"]


def test_untested_version_is_a_warning(tmp_path):
    agent = fake_agent(tmp_path / "bin", version="2099.01.01-abcdef1")
    report = diagnose(cursor_config(tmp_path, agent), SubprocessRunner())
    assert statuses(report)["version"] == "warning" and report.ok


def test_missing_options_fail(tmp_path):
    agent = write_executable(
        tmp_path / "bin",
        "import sys\nprint('2026.12.02-8b70b6c' if sys.argv[1:] == ['--version'] else 'Usage: agent --print')\n",
    )
    report = diagnose(cursor_config(tmp_path, agent), SubprocessRunner())
    assert statuses(report)["options"] == "failed" and not report.ok


def test_missing_executable(tmp_path):
    report = diagnose(cursor_config(tmp_path, tmp_path / "bin" / "agent"), SubprocessRunner())
    assert statuses(report)["executable"] == "failed" and not report.ok
    assert report.checks[1]["detail"] == "not_installed"


def test_failing_executable(tmp_path):
    agent = write_executable(tmp_path / "bin", "import sys\nsys.exit(1)\n")
    report = diagnose(cursor_config(tmp_path, agent), SubprocessRunner())
    assert statuses(report)["version"] == "failed" and statuses(report)["options"] == "failed"


def test_report_contains_no_environment_values(tmp_path):
    agent = fake_agent(tmp_path / "bin")
    environ = {"HOME": "/home/synthetic", "CURSOR_API_KEY": "synthetic-key-value"}
    report = diagnose(cursor_config(tmp_path, agent, env_passthrough=("HOME", "CURSOR_API_KEY")), SubprocessRunner(), environ=environ)
    assert "synthetic-key-value" not in json.dumps(report.to_dict())


def test_option_values_must_appear_in_their_own_option_entry(tmp_path):
    # Every flag exists, but json/ask/plan/enabled only appear in unrelated prose.
    help_text = (
        "Usage: agent [options]\\n  --print  print\\n  --output-format <format>  output format\\n"
        "  --mode <mode>  execution mode\\n  --sandbox <mode>  sandbox\\n  --workspace <path>\\n"
        "  --model <model>\\n\\nAsk a question, plan work, read json; enabled by default.\\n"
    )
    agent = write_executable(
        tmp_path / "bin",
        f"import sys\nsys.stdout.write('2026.12.02-8b70b6c\\\\n' if sys.argv[1:] == ['--version'] else {help_text!r})\n",
    )
    report = diagnose(cursor_config(tmp_path, agent), SubprocessRunner())
    result = statuses(report)
    assert result["options"] == "ok"
    assert result["output_format"] == result["read_only_modes"] == result["sandbox_option"] == "failed"
    assert not report.ok
