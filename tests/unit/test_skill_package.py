"""The design-orchestrator skill ships in the repository and only drives the engine's CLI.

These checks cover the package (structure, frontmatter, references). They cannot prove that a
model follows the instructions: that is behavioural, not a security control.
"""

import re

import pytest
from helpers import REPO_ROOT

from design_orchestrator.cli import build_parser

SKILL_DIR = REPO_ROOT / "skills" / "design-orchestrator"
SKILL = SKILL_DIR / "SKILL.md"


def frontmatter():
    text = SKILL.read_text(encoding="utf-8")
    assert text.startswith("---\n")
    block = text.split("---\n", 2)[1]
    return dict(line.split(": ", 1) for line in block.strip().splitlines())


def skill_texts():
    return {path.name: path.read_text(encoding="utf-8") for path in SKILL_DIR.rglob("*.md")}


def test_frontmatter_requires_explicit_invocation():
    meta = frontmatter()
    assert meta["name"] == "design-orchestrator" == SKILL_DIR.name
    assert meta["disable-model-invocation"] == "true"
    assert meta["argument-hint"].startswith("<objetivo>")
    assert len(meta["description"]) <= 1024
    # No pre-approved tools: every command still goes through the user's permission settings.
    assert "allowed-tools" not in meta


def test_skill_receives_the_objective_as_arguments():
    assert "$ARGUMENTS" in SKILL.read_text(encoding="utf-8")


def test_skill_is_short_enough_to_load():
    assert len(SKILL.read_text(encoding="utf-8").splitlines()) < 500


def test_every_linked_reference_exists():
    found = 0
    for path in SKILL_DIR.rglob("*.md"):
        for link in re.findall(r"\]\(([^)#]+\.md)\)", path.read_text(encoding="utf-8")):
            found += 1
            # Resolved against the file that contains the link, as a Markdown viewer does.
            assert (path.parent / link).is_file(), f"{path.name}: {link}"
    assert found


def test_commands_used_by_the_skill_exist_in_the_cli():
    commands = set(build_parser()._subparsers._group_actions[0].choices)
    used = set(re.findall(r"(?m)(?:^\s*|`)design-orchestrator ([a-z-]+)", "\n".join(skill_texts().values())))
    assert used and used <= commands, used - commands


@pytest.mark.parametrize("forbidden", ["--approve-mcps", "--force", "--yolo", "agent -p", "allowed-tools"])
def test_skill_never_tells_claude_to_bypass_the_engine(forbidden):
    for name, text in skill_texts().items():
        assert forbidden not in text, name


def test_skill_forbids_self_approval_and_direct_executors():
    text = SKILL.read_text(encoding="utf-8")
    assert "Nunca ejecutes `decide-approval`" in text
    assert "Nunca ejecutes Cursor CLI" in text
    assert "Nunca uses `run` ni `--approvals`" in text


# Every reason ``run-step`` can return. Kept in step with runner.py by the check below.
RUN_STEP_REASONS = {
    "step_completed", "plan_complete", "verification_required", "approval_required", "approval_pending",
    "approval_rejected", "approval_expired", "approval_invalid", "policy_denied", "usage_limit",
    "invalid_result", "execution_failed", "execution_timeout", "ambiguous_write", "verification_failed",
    "review_required", "engine_error", "outcome_unknown", "record_failed", "state_corrupt",
    "state_unavailable", "dependency_not_satisfied", "step_already_dispatched", "plan_changed",
    "limits_changed", "plan_busy", "limit_max_steps", "limit_max_duration", "plan_not_authorized",
    "unknown_step",
}


def test_results_reference_covers_every_run_step_reason():
    runner = (REPO_ROOT / "src" / "design_orchestrator" / "orchestration" / "runner.py").read_text(encoding="utf-8")
    emitted = set(re.findall(r'"([a-z]+(?:_[a-z]+)+)"', runner)) & RUN_STEP_REASONS
    assert emitted == RUN_STEP_REASONS, RUN_STEP_REASONS - emitted
    results = (SKILL_DIR / "references" / "results.md").read_text(encoding="utf-8")
    missing = {reason for reason in RUN_STEP_REASONS if f"`{reason}`" not in results}
    assert not missing, missing


def test_package_contains_no_personal_or_absolute_home_paths():
    for name, text in skill_texts().items():
        assert "/home/" not in text and "~/.claude" not in text, name


def test_plan_timestamp_comes_from_the_clock():
    # Manual test of 2026-12-09: the plan carried an invented created_at.
    assert "date -u +%Y-%m-%dT%H:%M:%SZ" in (SKILL_DIR / "references" / "planning.md").read_text(encoding="utf-8")


def test_skill_does_not_dictate_the_confirmation_characters():
    # The person must read them on the decide-approval screen, not copy them from the session.
    assert "No le dictes esos caracteres" in SKILL.read_text(encoding="utf-8")
