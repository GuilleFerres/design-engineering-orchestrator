"""Simulated Figma executor: fixture-backed tools, no network, tool restriction (ADR-022)."""

import json
import shutil
from pathlib import Path

import pytest
from helpers import REPO_ROOT, make_task

from design_orchestrator.adapters.base import AdapterError
from design_orchestrator.adapters.figma import FigmaSimAdapter, load_fixture
from design_orchestrator.contracts import ErrorCode, Operation
from design_orchestrator.contracts.models import ExecutionContext
from design_orchestrator.workflows.catalogs import catalog_ids, load_catalog

FIXTURE = REPO_ROOT / "tests" / "fixtures" / "figma" / "design-file.json"
NODE = {"type": "figma_node", "id": "FILEKEY1/1:2"}
VARIABLE = {"type": "figma_variable", "id": "FILEKEY1/VariableID:1:4"}


def adapter(**kwargs):
    return FigmaSimAdapter(load_fixture(FIXTURE), **kwargs)


def task(operation="READ", tools=("get_node",), resources=(NODE,), **overrides):
    return make_task(
        contract_version="1.1",
        adapter="figma-sim",
        operation=operation,
        tools=list(tools),
        resources=list(resources),
        **overrides,
    )


def run(sim, t):
    context = ExecutionContext("0" * 32, t.project_id, t.fingerprint(), t.operation, 30, None)
    return sim.execute(t, context)


def failure(sim, t, words):
    with pytest.raises(AdapterError) as info:
        run(sim, t)
    assert info.value.code is ErrorCode.EXECUTION_FAILED
    assert words in info.value.message


def test_capabilities_cover_only_operative_types_and_no_destructive():
    caps = adapter().capabilities()
    assert caps.adapter_id == "figma-sim"
    assert caps.operations == frozenset({Operation.READ, Operation.WRITE, Operation.VERIFY})
    assert caps.resource_types == frozenset({"figma_file", "figma_node", "figma_variable"})


def test_packaged_catalog_matches_the_simulated_tools():
    catalog = load_catalog("figma-mcp")
    assert "figma-mcp" in catalog_ids() and catalog.ref == ("figma-mcp", "1.0")
    authorizable = {name for name, spec in catalog.tools.items() if spec.authorizable}
    assert authorizable == set(FigmaSimAdapter.TOOLS)
    assert {name for name, spec in catalog.resource_types.items() if not spec.operative} == {
        "figma_component", "figma_style", "figma_page"}
    assert catalog.is_shared("figma_variable") and not catalog.is_shared("figma_node")


def test_read_node_file_and_variable():
    sim = adapter()
    node = run(sim, task())
    assert node["data"]["resources"]["figma_node:FILEKEY1/1:2"]["characters"] == "Hello"
    file_ = run(sim, task(tools=("get_file",), resources=({"type": "figma_file", "id": "FILEKEY1"},)))
    assert file_["data"]["resources"]["figma_file:FILEKEY1"]["nodes"] == ["1:2", "1:3"]
    var = run(sim, task(tools=("get_variable",), resources=(VARIABLE,)))
    assert var["data"]["resources"]["figma_variable:FILEKEY1/VariableID:1:4"]["value"] == "#0055FF"


def test_write_then_verify_observes_the_change():
    sim = adapter()
    write = run(sim, task("WRITE", tools=("set_text",), parameters={"text": "Hola"}))
    assert write["outcome"] == "SUCCEEDED" and write["data"]["changed"] == ["figma_node:FILEKEY1/1:2"]
    verify = run(sim, task("VERIFY"))
    assert verify["verified"] is True
    assert verify["observed"]["figma_node:FILEKEY1/1:2"]["characters"] == "Hola"


def test_set_variable_value():
    sim = adapter()
    run(sim, task("WRITE", tools=("set_variable_value",), resources=(VARIABLE,), parameters={"value": "#FF0000"}))
    observed = run(sim, task("VERIFY", tools=("get_variable",), resources=(VARIABLE,)))["observed"]
    assert observed["figma_variable:FILEKEY1/VariableID:1:4"]["value"] == "#FF0000"


def test_lost_write_fault_reports_success_but_changes_nothing():
    sim = adapter(faults={"lost_write"})
    assert run(sim, task("WRITE", tools=("set_text",), parameters={"text": "Hola"}))["outcome"] == "SUCCEEDED"
    assert run(sim, task("VERIFY"))["observed"]["figma_node:FILEKEY1/1:2"]["characters"] == "Hello"


def test_tool_unknown_to_the_executor_is_refused():
    failure(adapter(), task(tools=("delete_node",)), "not available")


def test_write_tool_is_refused_outside_write_tasks():
    failure(adapter(), task("READ", tools=("set_text",)), "only in WRITE")


def test_resource_without_a_named_tool_is_refused():
    failure(adapter(), task(tools=("get_variable",)), "no named tool")


@pytest.mark.parametrize(
    "resources,parameters,words",
    [
        (({"type": "figma_node", "id": "FILEKEY1/1:3"},), {"text": "x"}, "not a TEXT node"),
        (({"type": "figma_node", "id": "FILEKEY1/9:9"},), {"text": "x"}, "not found"),
        ((NODE,), {}, "parameter 'text'"),
    ],
)
def test_invalid_writes_are_refused(resources, parameters, words):
    failure(adapter(), task("WRITE", tools=("set_text",), resources=resources, parameters=parameters), words)


def test_file_backed_state_persists_across_instances(tmp_path):
    path = tmp_path / "file.json"
    shutil.copy(FIXTURE, path)
    run(FigmaSimAdapter.from_file(path), task("WRITE", tools=("set_text",), parameters={"text": "Hola"}))
    observed = run(FigmaSimAdapter.from_file(path), task("VERIFY"))["observed"]
    assert observed["figma_node:FILEKEY1/1:2"]["characters"] == "Hola"
    assert json.loads(path.read_text())["files"]["FILEKEY1"]["nodes"]["1:2"]["characters"] == "Hola"


def test_invalid_fixture_is_rejected(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text('{"files": {"K": {"nodes": []}}}')
    with pytest.raises(ValueError):
        load_fixture(path)
