"""Figma workflows of phase 4: inspect (read), update text (local write), set variable (shared write).

Resource ids: ``figma_file`` uses the file key; nodes and variables use ``<file key>/<id>``.
Tool names come from the ``figma-mcp`` catalog (ADR-022). No workflow generates DESTRUCTIVE.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .base import StepSpec, Workflow, WorkflowInput, WorkflowInputError

VERSION = "1.0"
FILE_KEY = WorkflowInput("file_key", "Figma file key", pattern=r"[A-Za-z0-9]{1,64}")
NODE_ID = WorkflowInput("node_id", "Node id, e.g. 1:2", pattern=r"[0-9]{1,10}:[0-9]{1,10}")
VARIABLE_ID = WorkflowInput("variable_id", "Variable id, e.g. VariableID:1:4", pattern=r"VariableID:[0-9]{1,10}:[0-9]{1,10}")


def _optional(spec: WorkflowInput) -> WorkflowInput:
    return WorkflowInput(spec.name, spec.description, required=False, pattern=spec.pattern)


def _file(values: Mapping[str, Any]) -> dict[str, str]:
    return {"type": "figma_file", "id": values["file_key"]}


def _node(values: Mapping[str, Any]) -> dict[str, str]:
    return {"type": "figma_node", "id": f"{values['file_key']}/{values['node_id']}"}


def _variable(values: Mapping[str, Any]) -> dict[str, str]:
    return {"type": "figma_variable", "id": f"{values['file_key']}/{values['variable_id']}"}


def _key(resource: Mapping[str, str]) -> str:
    return f"{resource['type']}:{resource['id']}"


# ---------------------------------------------------------------------- figma-inspect


def _inspect_check(values: Mapping[str, Any]) -> None:
    if "node_id" in values and "variable_id" in values:
        raise WorkflowInputError("figma-inspect takes at most one of node_id and variable_id")


def _inspect_steps(values: Mapping[str, Any]) -> list[StepSpec]:
    if "node_id" in values:
        resource, tool = _node(values), "get_node"
    elif "variable_id" in values:
        resource, tool = _variable(values), "get_variable"
    else:
        resource, tool = _file(values), "get_file"
    return [
        StepSpec(
            step_id="read",
            operation="READ",
            objective=f"Read {resource['type']} {resource['id']} without changing anything.",
            resources=(resource,),
            tools=(tool,),
            expected_result="The current properties of the resource.",
            success_criteria=("The resource is returned; nothing is modified.",),
        )
    ]


INSPECT = Workflow(
    workflow_id="figma-inspect",
    version=VERSION,
    summary="Read a Figma file, node or variable. Read-only: needs no write permission.",
    impact="read",
    inputs=(FILE_KEY, _optional(NODE_ID), _optional(VARIABLE_ID)),
    steps=_inspect_steps,
    objective=lambda v: f"Inspect Figma file {v['file_key']} without changing it.",
    check=_inspect_check,
)


# ---------------------------------------------------------------------- write workflows


def _write_steps(
    resource: dict[str, str],
    read_tool: str,
    write_tool: str,
    parameters: dict[str, Any],
    observed: dict[str, Any],
    change: str,
) -> list[StepSpec]:
    label = f"{resource['type']} {resource['id']}"
    return [
        StepSpec(
            step_id="read",
            operation="READ",
            objective=f"Read the current state of {label} before changing it.",
            resources=(resource,),
            tools=(read_tool,),
            expected_result="The current state, to show the person what will change.",
            success_criteria=("The resource exists and its current state is returned.",),
        ),
        StepSpec(
            step_id="write",
            operation="WRITE",
            objective=f"Change {label}: {change}. Change nothing else.",
            resources=(resource,),
            tools=(write_tool,),
            expected_result=f"{label} changed: {change}.",
            success_criteria=("The executor reports the change on this resource only.",),
            depends_on=("read",),
            parameters=parameters,
        ),
        StepSpec(
            step_id="verify",
            operation="VERIFY",
            objective=f"Re-read {label} and report what is observed.",
            resources=(resource,),
            tools=(read_tool,),
            expected_result="The re-read state matches the expected state.",
            success_criteria=("The engine compares the observed state with the expected state.",),
            depends_on=("write",),
            expected={_key(resource): observed},
        ),
    ]


WRITE_STOP = (
    "Stop if the approval is rejected or expires.",
    "Stop if the re-read does not match the expected state: a person reviews it; nothing is retried.",
)

UPDATE_TEXT = Workflow(
    workflow_id="figma-update-text",
    version=VERSION,
    summary="Change the characters of one TEXT node (localized write), with approval and re-read.",
    impact="local_write",
    inputs=(FILE_KEY, NODE_ID, WorkflowInput("text", "New characters of the TEXT node")),
    steps=lambda v: _write_steps(
        _node(v), "get_node", "set_text", {"text": v["text"]}, {"characters": v["text"]},
        "set its characters to the given text",
    ),
    objective=lambda v: f"Update the text of node {v['node_id']} in Figma file {v['file_key']}.",
    stop_conditions=WRITE_STOP,
)

SET_VARIABLE = Workflow(
    workflow_id="figma-set-variable",
    version=VERSION,
    summary="Set the value of one variable (shared write: other nodes and files may use it).",
    impact="shared_write",
    inputs=(FILE_KEY, VARIABLE_ID, WorkflowInput("value", "New value of the variable", scalar=True)),
    steps=lambda v: _write_steps(
        _variable(v), "get_variable", "set_variable_value", {"value": v["value"]}, {"value": v["value"]},
        "set its value to the given value",
    ),
    objective=lambda v: f"Set variable {v['variable_id']} in Figma file {v['file_key']}.",
    stop_conditions=WRITE_STOP,
)

WORKFLOWS = (INSPECT, UPDATE_TEXT, SET_VARIABLE)
