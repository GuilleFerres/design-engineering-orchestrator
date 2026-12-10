"""Phase 4 acceptance: Figma workflows read, write and verify through the engine (ADR-020-022).

Everything is simulated: the ``figma-sim`` adapter works on a copy of a local JSON fixture. No real
Figma file, no Figma MCP server, no model, no network. The person deciding approvals is simulated
with a fake interactive terminal.
"""

import io
import json
import shutil

import pytest
from helpers import EXAMPLES
from orchestration_support import TTYInput

from design_orchestrator.cli import main

FIGMA = EXAMPLES / "projects" / "demo-figma"
READONLY = EXAMPLES / "projects" / "demo-figma-readonly" / "design-orchestrator.toml"
FIXTURE = EXAMPLES / "figma" / "design-file.json"
NODE = "figma_node:FILEKEY1/1:2"
VARIABLE = "figma_variable:FILEKEY1/VariableID:1:4"


@pytest.fixture(autouse=True)
def isolated_state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))


@pytest.fixture
def fixture(tmp_path):
    path = tmp_path / "design-file.json"
    shutil.copy(FIXTURE, path)
    return path


def cli(*args, stdin=None):
    out, err = io.StringIO(), io.StringIO()
    code = main([str(a) for a in args], stdout=out, stderr=err, stdin=stdin or io.StringIO(""))
    return code, json.loads(out.getvalue()) if out.getvalue() else None, err.getvalue()


class Project:
    def __init__(self, tmp_path, fixture, config=FIGMA / "design-orchestrator.toml", limits=FIGMA / "orchestration.toml"):
        self.tmp_path, self.fixture = tmp_path, fixture
        self.options = ["--config", config, "--figma-fixture", fixture]
        if limits is not None:
            self.options += ["--limits", limits]
        self.config = config

    def plan(self, workflow, *inputs, project_id="demo-figma"):
        args = [f"--input={item}" for item in inputs]
        code, plan, _ = cli("build-plan", "--workflow", workflow, "--project-id", project_id, *args)
        assert code == 0, plan
        path = self.tmp_path / f"{workflow}.json"
        path.write_text(json.dumps(plan), encoding="utf-8")
        return path

    def run(self, plan, step):
        return cli("run-step", plan, "--step", step, *self.options)

    def approve(self, plan, step, by="Ana"):
        code, requested, _ = cli("request-approval", plan, "--step", step, *self.options)
        assert code == 0, requested
        code, decision, err = cli(
            "decide-approval", requested["request"]["request_id"], "--approve", "--by", by,
            "--config", self.config, stdin=TTYInput(requested["confirmation_code"] + "\n"),
        )
        assert code == 0, decision
        return requested, err

    def evidence(self, report):
        code, document, _ = cli("show-evidence", report["result"]["run_id"], "--config", self.config)
        assert code == 0
        return document["evidence"] if "evidence" in document else document

    def node_text(self):
        return json.loads(self.fixture.read_text())["files"]["FILEKEY1"]["nodes"]["1:2"]["characters"]


def text_plan(project, text="Hola"):
    return project.plan("figma-update-text", "file_key=FILEKEY1", "node_id=1:2", f"text={text}")


# ------------------------------------------------------------------ A1: read without write permission


def test_a1_read_workflow_runs_without_write_permission(tmp_path, fixture):
    project = Project(tmp_path, fixture, config=READONLY, limits=None)
    code, config, _ = cli("validate-config", READONLY)
    assert code == 0 and "WRITE" not in config["effective_config"]["allowed_operations"]
    plan = project.plan("figma-inspect", "file_key=FILEKEY1", "node_id=1:2", project_id="demo-figma-readonly")
    task = json.loads(plan.read_text())["steps"][0]["task"]
    assert task["operation"] == "READ" and task["tools"] == ["get_node"]
    code, report, _ = project.run(plan, "read")
    assert code == 0 and report["result"]["status"] == "COMPLETED"
    assert report["result"]["data"]["resources"][NODE]["characters"] == "Hello"


def test_a1_write_workflow_is_not_authorized_in_a_read_only_project(tmp_path, fixture):
    project = Project(tmp_path, fixture, config=READONLY, limits=None)
    plan = project.plan("figma-update-text", "file_key=FILEKEY1", "node_id=1:2", "text=Hola",
                        project_id="demo-figma-readonly")
    code, check, _ = cli("validate-plan", plan, *project.options)
    steps = {s["step_id"]: s for s in check["steps"]}
    assert code == 4 and not steps["write"]["authorized"] and steps["read"]["authorized"]


# ------------------------------------------------------------------ A2, A3: approval, single write, verify


def test_a2_write_needs_approval_runs_once_and_is_verified_by_rereading(tmp_path, fixture):
    project = Project(tmp_path, fixture)
    plan = text_plan(project)
    assert project.run(plan, "read")[0] == 0
    code, report, _ = project.run(plan, "write")
    assert code == 4 and report["result"]["errors"][0]["code"] == "APPROVAL_REQUIRED"
    assert project.node_text() == "Hello"

    project.approve(plan, "write")
    code, report, _ = project.run(plan, "write")
    assert code == 6 and report["next_action"] == "verify"  # not done until VERIFY
    assert project.node_text() == "Hola"
    assert project.run(plan, "write")[1]["reason"] == "step_already_dispatched"  # written once

    code, report, _ = project.run(plan, "verify")
    assert code == 0 and report["result"]["verification_status"] == "VERIFIED"
    assert report["next_action"] == "done"


def test_a3_mismatch_after_reread_requires_review_and_is_not_retried(tmp_path, fixture):
    project = Project(tmp_path, fixture)
    plan = text_plan(project)
    project.run(plan, "read")
    project.approve(plan, "write")
    project.run(plan, "write")
    # Someone else changes the node between the write and the re-read.
    document = json.loads(fixture.read_text())
    document["files"]["FILEKEY1"]["nodes"]["1:2"]["characters"] = "Changed elsewhere"
    fixture.write_text(json.dumps(document))

    code, report, _ = project.run(plan, "verify")
    assert code == 6 and report["result"]["status"] == "REQUIRES_REVIEW"
    assert report["result"]["verification_status"] == "FAILED"  # although figma-sim claims verified
    assert report["review_required"] and report["next_action"] == "stop"
    assert project.run(plan, "verify")[1]["reason"] == "step_already_dispatched"
    assert project.evidence(report)["trace"]["comparison"] == "MISMATCHED"


# ------------------------------------------------------------------ A4: destructive denied by default


def destructive_task(tools=("get_node",)):
    return {
        "contract_version": "1.1",
        "task_id": "delete-1",
        "project_id": "demo-figma",
        "operation": "DESTRUCTIVE",
        "objective": "Delete a node.",
        "adapter": "figma-sim",
        "resources": [{"type": "figma_node", "id": "FILEKEY1/1:2"}],
        "tools": list(tools),
        "created_at": "2026-12-09T09:00:00Z",
    }


def widened_config(tmp_path, extra_tools=""):
    text = (FIGMA / "design-orchestrator.toml").read_text()
    text = text.replace('allowed_operations = ["READ", "WRITE", "VERIFY"]',
                        'allowed_operations = ["READ", "WRITE", "VERIFY", "DESTRUCTIVE"]')
    text = text.replace('widen_operations = ["WRITE"]', 'widen_operations = ["WRITE", "DESTRUCTIVE"]')
    text = text.replace('operations = ["READ", "WRITE", "VERIFY"]', 'operations = ["READ", "WRITE", "VERIFY", "DESTRUCTIVE"]')
    text = text.replace('"set_variable_value"]', f'"set_variable_value"{extra_tools}]')
    path = tmp_path / "widened.toml"
    path.write_text(text)
    return path


def test_a4_destructive_is_denied_in_engine_even_when_the_project_widens_it(tmp_path, fixture):
    task = tmp_path / "task.json"
    task.write_text(json.dumps(destructive_task()))
    code, result, _ = cli("run", task, "--config", widened_config(tmp_path), "--figma-fixture", fixture)
    assert code == 4 and result["status"] == "BLOCKED" and result["execution_status"] == "NOT_EXECUTED"
    assert result["errors"][0]["code"] in ("PERMISSION_DENIED", "UNSUPPORTED_OPERATION")
    assert project_unchanged(fixture)


def test_a4_destructive_tool_cannot_be_enabled_in_the_catalog(tmp_path):
    code, result, _ = cli("validate-config", widened_config(tmp_path, ', "delete_node"'))
    assert code == 3 and "not authorizable" in result["errors"][0]["message"]


def test_a4_destructive_plan_step_is_refused(tmp_path, fixture):
    project = Project(tmp_path, fixture)
    plan = {
        "contract_version": "1.0", "plan_id": "delete-plan", "project_id": "demo-figma",
        "objective": "Delete.", "created_at": "2026-12-09T09:00:00Z", "stop_conditions": [],
        "steps": [{"step_id": "s1", "task": destructive_task(), "depends_on": [], "expected_result": "x",
                   "success_criteria": ["x"], "requires_approval": True}],
    }
    path = tmp_path / "delete-plan.json"
    path.write_text(json.dumps(plan))
    code, check, _ = cli("validate-plan", path, *project.options)
    assert code == 4 and not check["steps"][0]["authorized"]


def project_unchanged(fixture):
    return json.loads(fixture.read_text()) == json.loads(FIXTURE.read_text())


# ------------------------------------------------------------------ A5: tools denied before execution


@pytest.mark.parametrize(
    "operation,tools,words",
    [
        ("READ", ["invented_tool"], "not in the tool catalog"),
        ("READ", ["set_text"], "exceeds"),
        ("WRITE", ["delete_node"], "not authorizable"),
    ],
)
def test_a5_unknown_or_excessive_tools_are_denied_before_execution(tmp_path, fixture, operation, tools, words):
    task = {**destructive_task(tools), "operation": operation, "task_id": "t-1"}
    if operation == "WRITE":
        task["parameters"] = {"text": "x"}
    path = tmp_path / "task.json"
    path.write_text(json.dumps(task))
    code, result, _ = cli("run", path, "--config", FIGMA / "design-orchestrator.toml", "--figma-fixture", fixture)
    assert code == 4 and result["execution_status"] == "NOT_EXECUTED"
    assert words in result["errors"][0]["message"]
    assert project_unchanged(fixture)


def test_a5_tool_not_allowed_by_the_project_is_denied(tmp_path, fixture):
    task = {**destructive_task(["get_variable"]), "operation": "READ",
            "resources": [{"type": "figma_variable", "id": "FILEKEY1/VariableID:1:4"}]}
    path = tmp_path / "task.json"
    path.write_text(json.dumps(task))
    readonly = READONLY.read_text().replace('project_id = "demo-figma-readonly"', 'project_id = "demo-figma"')
    readonly += '\n[[policy.resources]]\ntype = "figma_variable"\nid = "FILEKEY1/*"\noperations = ["READ"]\n'
    config = tmp_path / "ro.toml"
    config.write_text(readonly.replace("[tools]", "[tools]", 1))
    code, result, _ = cli("run", path, "--config", config, "--figma-fixture", fixture)
    assert code == 4 and "not allowed by the project" in result["errors"][0]["message"]


# ------------------------------------------------------------------ A6: project cannot widen the catalog


@pytest.mark.parametrize(
    "allowed,words",
    [('"get_node", "invented_tool"', "not in the catalog"), ('"set_text"', "not allowed for the project")],
)
def test_a6_project_config_cannot_go_beyond_the_catalog(tmp_path, allowed, words):
    text = READONLY.read_text().replace('allowed = ["get_file", "get_node"]', f"allowed = [{allowed}]")
    path = tmp_path / "project.toml"
    path.write_text(text)
    code, result, _ = cli("validate-config", path)
    assert code == 3 and words in result["errors"][0]["message"]


# ------------------------------------------------------------------ A7: shared resources


def test_a7_shared_write_is_marked_and_verified(tmp_path, fixture):
    project = Project(tmp_path, fixture)
    plan = project.plan("figma-set-variable", "file_key=FILEKEY1", "variable_id=VariableID:1:4", "value=#FF0000")
    project.run(plan, "read")
    requested, err = project.approve(plan, "write")
    assert requested["request"]["shared_resources"] == [{"type": "figma_variable", "id": "FILEKEY1/VariableID:1:4"}]
    assert requested["request"]["risks"][0].startswith("SHARED RESOURCE")
    assert "SHARED:" in err
    code, report, _ = project.run(plan, "write")
    assert code == 6 and project.evidence(report)["trace"]["impact"] == "shared_write"
    code, report, _ = project.run(plan, "verify")
    assert code == 0 and report["result"]["verification_status"] == "VERIFIED"


def test_a7_a_node_rule_does_not_cover_a_shared_variable(tmp_path, fixture):
    text = (FIGMA / "design-orchestrator.toml").read_text()
    head, _, _ = text.partition("# A shared resource needs its own rule")
    config = tmp_path / "nodes-only.toml"
    config.write_text(head + '[tools]\ncatalog = "figma-mcp"\nallowed = ["get_variable", "set_variable_value"]\n')
    project = Project(tmp_path, fixture, config=config)
    plan = project.plan("figma-set-variable", "file_key=FILEKEY1", "variable_id=VariableID:1:4", "value=#FF0000")
    code, check, _ = cli("validate-plan", plan, *project.options)
    write = next(s for s in check["steps"] if s["step_id"] == "write")
    assert code == 4 and not write["authorized"]
    assert any("not authorized for WRITE" in e["message"] for e in write["errors"])


# ------------------------------------------------------------------ A8: planned resource types


@pytest.mark.parametrize("resource_type", ["figma_component", "figma_style", "figma_page"])
def test_a8_planned_resource_types_are_rejected(tmp_path, fixture, resource_type):
    task = {**destructive_task(), "operation": "READ", "resources": [{"type": resource_type, "id": "FILEKEY1/1:9"}]}
    path = tmp_path / "task.json"
    path.write_text(json.dumps(task))
    code, result, _ = cli("run", path, "--config", FIGMA / "design-orchestrator.toml", "--figma-fixture", fixture)
    assert code == 4 and result["errors"][0]["code"] == "UNSUPPORTED_OPERATION"


# ------------------------------------------------------------------ A11: traceability without values


def test_a11_evidence_traces_workflow_tools_impact_and_comparison_without_values(tmp_path, fixture):
    project = Project(tmp_path, fixture)
    plan = text_plan(project, text="Secret-ish copy")
    read = project.run(plan, "read")[1]
    project.approve(plan, "write")
    write = project.run(plan, "write")[1]
    verify = project.run(plan, "verify")[1]
    traces = [project.evidence(report) for report in (read, write, verify)]
    for evidence in traces:
        assert evidence["contract_version"] == "1.1"
        assert evidence["trace"]["workflow"] == {"id": "figma-update-text", "version": "1.0"}
        assert evidence["trace"]["tool_catalog"] == {"id": "figma-mcp", "version": "1.0"}
        assert "Secret-ish copy" not in json.dumps(evidence)
    assert [e["trace"]["tools"] for e in traces] == [["get_node"], ["set_text"], ["get_node"]]
    assert [e["trace"]["impact"] for e in traces] == ["read", "local_write", "read"]
    assert traces[2]["trace"]["comparison"] == "MATCHED"
    assert traces[2]["trace"]["expected_fingerprint"] is not None


def test_list_workflows_command():
    code, listed, _ = cli("list-workflows")
    assert code == 0
    assert [w["id"] for w in listed["workflows"]] == ["figma-inspect", "figma-set-variable", "figma-update-text"]


def test_build_plan_rejects_bad_inputs():
    code, result, _ = cli("build-plan", "--workflow", "figma-update-text", "--project-id", "demo-figma",
                          "--input", "file_key=FILEKEY1", "--input", "node_id=1:2")
    assert code == 3 and "missing input: text" in result["errors"][0]["message"]


VARIABLE_INPUTS = ("--input", "file_key=FILEKEY1", "--input", "variable_id=VariableID:1:4")


def build_variable_plan(*value_args):
    return cli("build-plan", "--workflow", "figma-set-variable", "--project-id", "demo-figma",
               *VARIABLE_INPUTS, *value_args)


def written_and_expected(plan):
    steps = {s["step_id"]: s["task"] for s in plan["steps"]}
    return steps["write"]["parameters"]["value"], steps["verify"]["expected"][VARIABLE]["value"]


def test_build_plan_plain_input_is_always_text():
    code, plan, _ = build_variable_plan("--input", "value=8")
    assert code == 0 and written_and_expected(plan) == ("8", "8")


@pytest.mark.parametrize("raw, value", [("8", 8), ("0.5", 0.5), ("true", True), ('"#FF0000"', "#FF0000")])
def test_build_plan_json_input_keeps_the_scalar_type(raw, value):
    # Review finding R3-cli-variable-value-always-string: numbers and booleans must not become text.
    code, plan, _ = build_variable_plan("--input-json", f"value={raw}")
    assert code == 0
    written, expected = written_and_expected(plan)
    assert (written, expected) == (value, value) and type(written) is type(value) and type(expected) is type(value)


def test_numeric_variable_is_written_and_verified_with_its_type(tmp_path, fixture):
    project = Project(tmp_path, fixture)
    code, plan, _ = build_variable_plan("--input-json", "value=8")
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    project.run(path, "read")
    project.approve(path, "write")
    assert project.run(path, "write")[0] == 6
    code, report, _ = project.run(path, "verify")
    assert code == 0 and report["result"]["verification_status"] == "VERIFIED"
    stored = json.loads(fixture.read_text())["files"]["FILEKEY1"]["variables"]["VariableID:1:4"]["value"]
    assert stored == 8 and type(stored) is int


@pytest.mark.parametrize("raw, words", [
    ("[1]", "must be a JSON string, number or boolean"),
    ("null", "must be a JSON string, number or boolean"),
    ('{"a": 1}', "must be a JSON string, number or boolean"),
    ("NaN", "is not valid JSON"),
    ("nope", "is not valid JSON"),
])
def test_build_plan_json_input_rejects_what_is_not_a_scalar(raw, words):
    code, result, _ = build_variable_plan("--input-json", f"value={raw}")
    assert code == 3 and words in result["errors"][0]["message"]


def test_json_input_for_a_text_only_input_is_rejected():
    code, result, _ = cli("build-plan", "--workflow", "figma-update-text", "--project-id", "demo-figma",
                          "--input", "file_key=FILEKEY1", "--input", "node_id=1:2", "--input-json", "text=true")
    assert code == 3 and "input text must be a string" in result["errors"][0]["message"]


@pytest.mark.parametrize("args, words", [
    (("--input", "value"), "inputs are NAME=VALUE"),
    (("--input", "=8"), "inputs are NAME=VALUE"),
    (("--input-json", "value"), "inputs are NAME=VALUE"),
    (("--input", "value=1", "--input", "value=2"), "input value given twice"),
    (("--input", "value=1", "--input-json", "value=2"), "input value given twice"),
])
def test_build_plan_rejects_malformed_or_repeated_inputs(args, words):
    # Review finding R3-build-plan-input-parsing-untested.
    code, result, _ = build_variable_plan(*args)
    assert code == 3 and words in result["errors"][0]["message"]


def test_omitting_tools_section_never_bypasses_the_tool_rules(tmp_path, fixture):
    # Verifier finding: a project without [tools] must not reach the executor with Figma resources.
    config = tmp_path / "no-tools.toml"
    config.write_text((FIGMA / "design-orchestrator.toml").read_text()
                      .replace('contract_version = "1.1"', 'contract_version = "1.0"')
                      .partition("# A subset of the central catalog")[0])
    assert cli("validate-config", config)[0] == 0
    task = {**destructive_task(), "contract_version": "1.0", "operation": "WRITE", "parameters": {"text": "x"}}
    del task["tools"]
    path = tmp_path / "task.json"
    path.write_text(json.dumps(task))
    code, result, _ = cli("run", path, "--config", config, "--figma-fixture", fixture)
    assert code == 4 and result["execution_status"] == "NOT_EXECUTED"
    assert "configure [tools]" in result["errors"][0]["message"]
    assert project_unchanged(fixture)
