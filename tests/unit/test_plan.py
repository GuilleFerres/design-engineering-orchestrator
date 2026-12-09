"""Plan contract: schema, task validity, identifiers, and dependency order."""

import copy

import pytest
from orchestration_support import PLANS, load_plan_doc, plan_doc, step, task

from design_orchestrator.contracts import ErrorCode
from design_orchestrator.contracts.schemas import SCHEMA_NAMES
from design_orchestrator.orchestration import parse_plan


def errors_of(document):
    parsed = parse_plan(document)
    assert not parsed.ok
    return parsed.errors


def test_plan_schema_is_packaged():
    assert "plan" in SCHEMA_NAMES


@pytest.mark.parametrize("path", sorted(PLANS.glob("*.json")), ids=lambda p: p.stem)
def test_every_example_plan_is_structurally_valid(path):
    assert parse_plan(load_plan_doc(path.stem)).ok


def test_valid_plan_keeps_order_dependencies_and_criteria():
    document = plan_doc(step("s1", task("t1")), step("s2", task("t2", "VERIFY"), ["s1"]))
    plan = parse_plan(document).value
    assert [s.step_id for s in plan.steps] == ["s1", "s2"]
    assert plan.step("s2").depends_on == ("s1",)
    assert plan.step("s1").success_criteria == ("The run is COMPLETED.",)
    assert len(plan.fingerprint) == 64


def test_any_change_changes_the_fingerprint():
    document = plan_doc(step("s1", task("t1")))
    changed = copy.deepcopy(document)
    changed["steps"][0]["task"]["objective"] = "Something else."
    assert parse_plan(document).value.fingerprint != parse_plan(changed).value.fingerprint


@pytest.mark.parametrize(
    "document, path",
    [
        (plan_doc(step("s1", task("t1")), step("s1", task("t2"))), "/steps/1/step_id"),
        (plan_doc(step("s1", task("t1")), step("s2", task("t1"))), "/steps/1/task/task_id"),
        (plan_doc(step("s1", task("t1"), ["s2"]), step("s2", task("t2"))), "/steps/0/depends_on"),
        (plan_doc(step("s1", task("t1"), ["s1"])), "/steps/0/depends_on"),
        (plan_doc(step("s1", task("t1", project_id="other"))), "/steps/0/task/project_id"),
    ],
    ids=["duplicate-step", "duplicate-task", "forward-dependency", "self-dependency", "other-project"],
)
def test_structural_errors(document, path):
    errors = errors_of(document)
    assert all(error.code is ErrorCode.INVALID_TASK for error in errors)
    assert path in {error.path for error in errors}


def test_invalid_task_inside_a_plan_is_reported_with_its_path():
    bad = task("t1")
    del bad["objective"]
    errors = errors_of(plan_doc(step("s1", bad)))
    assert errors[0].path.startswith("/steps/0/task")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(unexpected=True),
        lambda d: d["steps"][0].update(permissions=["WRITE"]),
        lambda d: d["steps"][0].pop("requires_approval"),
        lambda d: d.update(steps=[]),
        lambda d: d.update(contract_version="2.0"),
    ],
    ids=["unknown-field", "unknown-step-field", "missing-requires-approval", "no-steps", "future-major"],
)
def test_schema_rejects_invented_fields_and_versions(mutate):
    document = plan_doc(step("s1", task("t1")))
    mutate(document)
    assert errors_of(document)


def test_plan_is_not_a_json_object():
    assert errors_of(["not", "a", "plan"])
