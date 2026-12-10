"""Workflow definitions: deterministic plan generators that grant nothing (ADR-020)."""

import pytest
from helpers import NOW

from design_orchestrator.orchestration.plan import parse_plan
from design_orchestrator.workflows import WorkflowInputError, build_plan, get_workflow, list_workflows
from design_orchestrator.workflows.catalogs import load_catalog

CATALOG = load_catalog("figma-mcp")
UPDATE = {"file_key": "FILEKEY1", "node_id": "1:2", "text": "Hola"}
SET_VAR = {"file_key": "FILEKEY1", "variable_id": "VariableID:1:4", "value": "#FF0000"}


def build(workflow_id, inputs, **kwargs):
    return build_plan(workflow_id, inputs, project_id="demo-figma", now=NOW, **kwargs)


def steps(plan):
    return {step["step_id"]: step for step in plan["steps"]}


def test_list_workflows_describes_id_version_impact_and_inputs():
    listed = {item["id"]: item for item in list_workflows()}
    assert set(listed) == {"figma-inspect", "figma-update-text", "figma-set-variable"}
    assert listed["figma-inspect"]["impact"] == "read"
    assert listed["figma-update-text"]["impact"] == "local_write"
    assert listed["figma-set-variable"]["impact"] == "shared_write"
    assert all(item["version"] == "1.0" for item in listed.values())
    assert {i["name"] for i in listed["figma-update-text"]["inputs"]} == {"file_key", "node_id", "text"}


@pytest.mark.parametrize(
    "inputs,resource,tool",
    [
        ({"file_key": "FILEKEY1"}, {"type": "figma_file", "id": "FILEKEY1"}, "get_file"),
        ({"file_key": "FILEKEY1", "node_id": "1:2"}, {"type": "figma_node", "id": "FILEKEY1/1:2"}, "get_node"),
        ({"file_key": "FILEKEY1", "variable_id": "VariableID:1:4"},
         {"type": "figma_variable", "id": "FILEKEY1/VariableID:1:4"}, "get_variable"),
    ],
)
def test_inspect_is_a_single_read_with_read_tools_only(inputs, resource, tool):
    plan = build("figma-inspect", inputs)
    assert parse_plan(plan).ok
    [step] = plan["steps"]
    task = step["task"]
    assert task["operation"] == "READ" and step["requires_approval"] is False
    assert task["resources"] == [resource] and task["tools"] == [tool]
    assert all(CATALOG.tools[t].operation.value == "READ" for t in task["tools"])
    assert task["workflow"] == {"id": "figma-inspect", "version": "1.0"}


@pytest.mark.parametrize(
    "workflow_id,inputs,write_tool,read_tool,expected",
    [
        ("figma-update-text", UPDATE, "set_text", "get_node",
         {"figma_node:FILEKEY1/1:2": {"characters": "Hola"}}),
        ("figma-set-variable", SET_VAR, "set_variable_value", "get_variable",
         {"figma_variable:FILEKEY1/VariableID:1:4": {"value": "#FF0000"}}),
    ],
)
def test_write_workflows_read_write_with_approval_then_verify(workflow_id, inputs, write_tool, read_tool, expected):
    plan = build(workflow_id, inputs)
    assert parse_plan(plan).ok
    by_id = steps(plan)
    assert list(by_id) == ["read", "write", "verify"]
    assert by_id["read"]["task"]["operation"] == "READ" and by_id["read"]["task"]["tools"] == [read_tool]
    write = by_id["write"]
    assert write["task"]["operation"] == "WRITE" and write["requires_approval"] is True
    assert write["task"]["tools"] == [write_tool] and write["depends_on"] == ["read"]
    verify = by_id["verify"]
    assert verify["task"]["operation"] == "VERIFY" and verify["depends_on"] == ["write"]
    assert verify["task"]["tools"] == [read_tool]
    assert verify["task"]["expected"] == expected
    assert verify["task"]["resources"] == write["task"]["resources"]


def test_no_workflow_generates_destructive_operations():
    plans = [build("figma-inspect", {"file_key": "FILEKEY1"}), build("figma-update-text", UPDATE),
             build("figma-set-variable", SET_VAR)]
    operations = {step["task"]["operation"] for plan in plans for step in plan["steps"]}
    assert "DESTRUCTIVE" not in operations


def test_plans_are_deterministic_and_bound_to_their_inputs():
    assert build("figma-update-text", UPDATE) == build("figma-update-text", UPDATE)
    other = build("figma-update-text", {**UPDATE, "text": "Adiós"})
    assert other["plan_id"] != build("figma-update-text", UPDATE)["plan_id"]


def test_adapter_can_be_chosen():
    plan = build("figma-inspect", {"file_key": "FILEKEY1"}, adapter="cursor")
    assert plan["steps"][0]["task"]["adapter"] == "cursor"


@pytest.mark.parametrize(
    "workflow_id,inputs,words",
    [
        ("figma-update-text", {"file_key": "FILEKEY1", "node_id": "1:2"}, "missing input: text"),
        ("figma-update-text", {**UPDATE, "colour": "red"}, "unknown input: colour"),
        ("figma-update-text", {**UPDATE, "node_id": "../x"}, "node_id"),
        ("figma-update-text", {**UPDATE, "file_key": "a/b"}, "file_key"),
        ("figma-update-text", {**UPDATE, "text": ""}, "text"),
        ("figma-set-variable", {**SET_VAR, "value": ["x"]}, "value"),
        ("figma-inspect", {"file_key": "FILEKEY1", "node_id": "1:2", "variable_id": "VariableID:1:4"}, "at most one"),
    ],
)
def test_invalid_inputs_are_rejected(workflow_id, inputs, words):
    with pytest.raises(WorkflowInputError) as info:
        build(workflow_id, inputs)
    assert words in str(info.value)


def test_unknown_workflow():
    assert get_workflow("figma-delete") is None
    with pytest.raises(WorkflowInputError):
        build("figma-delete", {})
