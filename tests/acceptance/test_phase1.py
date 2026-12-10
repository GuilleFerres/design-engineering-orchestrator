"""Phase 1 acceptance: synthetic examples are valid and one engine enforces different policies."""

import json

import pytest
from helpers import EXAMPLES, Harness

from design_orchestrator.contracts import ErrorCode, TaskState
from design_orchestrator.contracts.parsing import parse_approval, parse_task
from design_orchestrator.core.config import load_config

DOCS = EXAMPLES / "projects/demo-docs/design-orchestrator.toml"
READONLY = EXAMPLES / "projects/demo-readonly/design-orchestrator.toml"
GLOBAL = EXAMPLES / "global/global.toml"


def load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", sorted((EXAMPLES / "tasks").glob("*.json")), ids=lambda p: p.name)
def test_example_tasks_are_valid(path):
    assert parse_task(json.loads(path.read_text())).ok


def test_example_configs_are_valid():
    for path in (DOCS, READONLY):
        load_config(path, GLOBAL, known_catalogs=())


def test_example_approval_matches_example_task():
    approval = parse_approval(load("approvals/write-document.json")[0]).value
    task = parse_task(load("tasks/write-document.json")).value
    assert approval.task_fingerprint == task.fingerprint()


def harness_for(tmp_path, config_path):
    config = load_config(config_path, GLOBAL, environ={"XDG_STATE_HOME": str(tmp_path)}, known_catalogs=())
    return Harness(tmp_path, config=config)


def retarget(document, project_id):
    return dict(document, project_id=project_id)


def test_same_engine_enforces_different_project_policies(tmp_path):
    docs = harness_for(tmp_path / "a", DOCS)
    readonly = harness_for(tmp_path / "b", READONLY)
    write = load("tasks/write-document.json")

    docs.approve(write)
    assert docs.submit(write).status is TaskState.REQUIRES_REVIEW

    readonly_write = retarget(write, "demo-readonly")
    readonly.approve(readonly_write)
    blocked = readonly.submit(readonly_write)
    assert blocked.status is TaskState.BLOCKED
    assert blocked.errors[0].code is ErrorCode.PERMISSION_DENIED
    assert readonly.adapter.calls == []

    # The read-only project may read any document; demo-docs only doc-* ones.
    other_doc = dict(load("tasks/read-readonly.json"))
    assert readonly.submit(other_doc).status is TaskState.COMPLETED
    assert docs.submit(retarget(other_doc, "demo-docs")).status is TaskState.BLOCKED


def test_evidence_is_isolated_per_project(tmp_path):
    docs = harness_for(tmp_path, DOCS)
    readonly = harness_for(tmp_path, READONLY)
    first = docs.submit(load("tasks/read-document.json"))
    second = readonly.submit(load("tasks/read-readonly.json"))
    assert "/demo-docs/runs/" in first.evidence_ref
    assert "/demo-readonly/runs/" in second.evidence_ref
