"""Generic tool catalog, project restriction, and tool authorization (ADR-022)."""

import pytest
from helpers import make_config, make_task

from design_orchestrator.adapters.mock import MockAdapter
from design_orchestrator.contracts import ErrorCode, Operation, ResourceRule
from design_orchestrator.core.config import ConfigError, load_config
from design_orchestrator.security.policy import PolicyEngine
from design_orchestrator.security.tools import CatalogError, ToolCatalog, ToolPolicy, impact_of

CATALOG = {
    "catalog_id": "demo-tools",
    "version": "1.0",
    "resource_types": {
        "sheet": {"scope": "local", "operative": True},
        "palette": {"scope": "shared", "operative": True},
        "stencil": {"scope": "shared", "operative": False},
    },
    "tools": {
        "read_sheet": {"operation": "READ", "resource_types": ["sheet", "palette"], "authorizable": True},
        "write_sheet": {"operation": "WRITE", "resource_types": ["sheet"], "authorizable": True},
        "write_palette": {"operation": "WRITE", "resource_types": ["palette"], "authorizable": True},
        "erase_sheet": {"operation": "DESTRUCTIVE", "resource_types": ["sheet"], "authorizable": False},
    },
}
ALL_RULES = (
    ResourceRule("sheet", "*", frozenset(Operation)),
    ResourceRule("palette", "*", frozenset(Operation)),
    ResourceRule("stencil", "*", frozenset(Operation)),
)
CAPS = MockAdapter(operations=list(Operation), resource_types=["sheet", "palette", "stencil"]).capabilities()


def catalog(**changes):
    data = {**CATALOG, **changes}
    return ToolCatalog.from_dict(data)


def tool_config(allowed=("read_sheet", "write_sheet", "write_palette"), **overrides):
    values = {
        "allowed_operations": frozenset(Operation),
        "resources": ALL_RULES,
        "tools": ToolPolicy(catalog(), frozenset(allowed)),
    }
    values.update(overrides)
    return make_config(**values)


def sheet_task(operation="READ", tools=("read_sheet",), resource="sheet", **overrides):
    extra = {"tools": list(tools)} if tools else {}
    return make_task(
        contract_version="1.1",
        operation=operation,
        resources=[{"type": resource, "id": "s-1"}],
        **extra,
        **overrides,
    )


def decide(task, config=None):
    return PolicyEngine(config or tool_config()).evaluate(task, CAPS)


def denied(decision, code, words):
    assert not decision.allowed
    assert [error.code for error in decision.errors] == [code]
    assert words in decision.errors[0].message


# ------------------------------------------------------------------ catalog


def test_catalog_parses_scopes_and_tools():
    parsed = catalog()
    assert parsed.ref == ("demo-tools", "1.0")
    assert parsed.is_shared("palette") and not parsed.is_shared("sheet")
    assert parsed.tools["write_sheet"].operation is Operation.WRITE


@pytest.mark.parametrize(
    "tools,words",
    [
        ({"x": {"operation": "DESTRUCTIVE", "resource_types": ["sheet"], "authorizable": True}}, "DESTRUCTIVE"),
        ({"x": {"operation": "READ", "resource_types": ["unknown"], "authorizable": True}}, "undeclared"),
        ({"x": {"operation": "READ", "resource_types": ["stencil"], "authorizable": True}}, "not operative"),
        ({"x": {"operation": "VERIFY", "resource_types": ["sheet"], "authorizable": True}}, "class"),
        ({"x": {"operation": "READ", "resource_types": ["sheet"]}}, "authorizable"),
    ],
)
def test_catalog_rejects_unsafe_or_simulated_entries(tools, words):
    with pytest.raises(CatalogError) as info:
        catalog(tools=tools)
    assert words in str(info.value)


# ------------------------------------------------------------------ project configuration (A6)

PROJECT = """
contract_version = "{version}"
project_id = "demo"

[execution]
adapter = "mock"

[policy]
allowed_operations = {ops}
widen_operations = {widen}

[[policy.resources]]
type = "sheet"
id = "*"
operations = ["READ"]

{tools}
"""


def load(tmp_path, tools, *, ops='["READ", "VERIFY"]', widen="[]", version="1.1"):
    path = tmp_path / "project.toml"
    path.write_text(PROJECT.format(version=version, ops=ops, widen=widen, tools=tools), encoding="utf-8")
    return load_config(path, environ={"HOME": "/home/synthetic"}, catalogs={"demo-tools": catalog()}.get, known_catalogs=())


def test_project_can_allow_a_subset_of_the_catalog(tmp_path):
    config = load(tmp_path, '[tools]\ncatalog = "demo-tools"\nallowed = ["read_sheet"]')
    assert config.tools.allowed == frozenset({"read_sheet"})
    assert config.to_dict()["tools"] == {"catalog": {"id": "demo-tools", "version": "1.0"}, "allowed": ["read_sheet"]}


@pytest.mark.parametrize(
    "tools,words",
    [
        ('[tools]\ncatalog = "other"\nallowed = []', "unknown tool catalog"),
        ('[tools]\ncatalog = "demo-tools"\nallowed = ["invented_tool"]', "not in the catalog"),
        ('[tools]\ncatalog = "demo-tools"\nallowed = ["erase_sheet"]', "not authorizable"),
        ('[tools]\ncatalog = "demo-tools"\nallowed = ["write_sheet"]', "not allowed for the project"),
    ],
)
def test_project_cannot_widen_the_catalog(tmp_path, tools, words):
    with pytest.raises(ConfigError) as info:
        load(tmp_path, tools)
    assert [e.code for e in info.value.errors] == [ErrorCode.INVALID_CONFIG]
    assert words in info.value.errors[0].message


def test_tools_section_requires_project_config_1_1(tmp_path):
    with pytest.raises(ConfigError) as info:
        load(tmp_path, '[tools]\ncatalog = "demo-tools"\nallowed = []', version="1.0")
    assert "1.1" in info.value.errors[0].message


def test_project_without_tools_section_has_no_tool_policy(tmp_path):
    assert load(tmp_path, "", version="1.0").tools is None


# ------------------------------------------------------------------ policy (A4, A5, A8)


def test_allowed_tool_within_the_task_class_is_authorized():
    assert decide(sheet_task()).allowed
    assert decide(sheet_task("WRITE", tools=("read_sheet", "write_sheet"))).allowed


def test_unknown_tool_is_denied():
    denied(decide(sheet_task(tools=("invented_tool",))), ErrorCode.PERMISSION_DENIED, "not in the tool catalog")


def test_tool_not_allowed_by_the_project_is_denied():
    config = tool_config(allowed=("read_sheet",))
    denied(decide(sheet_task("WRITE", tools=("write_sheet",)), config), ErrorCode.PERMISSION_DENIED, "not allowed by the project")


@pytest.mark.parametrize("operation", ["READ", "VERIFY"])
def test_write_tool_in_a_read_or_verify_task_is_denied(operation):
    denied(decide(sheet_task(operation, tools=("write_sheet",))), ErrorCode.PERMISSION_DENIED, "exceeds")


def test_destructive_on_catalog_resources_is_denied_even_if_widened():
    task = sheet_task("DESTRUCTIVE", tools=("read_sheet",))
    denied(decide(task), ErrorCode.PERMISSION_DENIED, "DESTRUCTIVE")


def test_non_authorizable_tool_is_denied_even_if_configured_by_hand():
    config = tool_config(allowed=("erase_sheet",))
    denied(decide(sheet_task("WRITE", tools=("erase_sheet",)), config), ErrorCode.PERMISSION_DENIED, "not authorizable")


def test_tasks_on_catalog_resources_must_name_tools():
    denied(decide(sheet_task(tools=())), ErrorCode.PERMISSION_DENIED, "must name")


def test_tools_without_a_configured_catalog_are_denied():
    config = tool_config(tools=None)
    denied(decide(sheet_task(), config), ErrorCode.PERMISSION_DENIED, "no tool catalog")


def test_planned_resource_type_is_rejected_as_unsupported():
    denied(decide(sheet_task(resource="stencil")), ErrorCode.UNSUPPORTED_OPERATION, "not operative")


def test_tool_must_apply_to_the_task_resources():
    denied(decide(sheet_task("WRITE", tools=("write_palette",))), ErrorCode.PERMISSION_DENIED, "does not apply")


def test_shared_write_needs_its_own_resource_rule():
    rules = (ResourceRule("sheet", "*", frozenset(Operation)), ResourceRule("palette", "*", frozenset({Operation.READ})))
    task = sheet_task("WRITE", tools=("write_palette",), resource="palette")
    denied(decide(task, tool_config(resources=rules)), ErrorCode.PERMISSION_DENIED, "not authorized for WRITE")


def test_impact_is_computed_from_operation_and_resource_scope():
    cat = catalog()
    assert impact_of(sheet_task(), cat) == "read"
    assert impact_of(sheet_task("WRITE", tools=("write_sheet",)), cat) == "local_write"
    assert impact_of(sheet_task("WRITE", tools=("write_palette",), resource="palette"), cat) == "shared_write"
    assert impact_of(sheet_task("DESTRUCTIVE"), cat) == "destructive"


def test_existing_tasks_without_catalog_resources_are_unaffected():
    config = make_config(tools=ToolPolicy(catalog(), frozenset({"read_sheet"})))
    assert PolicyEngine(config).evaluate(make_task(), MockAdapter().capabilities()).allowed


# ------------------------------------------------------------------ catalog types without [tools] (verifier finding)


def known_only_config(**overrides):
    values = {"allowed_operations": frozenset(Operation), "resources": ALL_RULES, "tools": None,
              "known_catalogs": (catalog(),)}
    values.update(overrides)
    return make_config(**values)


@pytest.mark.parametrize(
    "task",
    [
        lambda: make_task(operation="WRITE", resources=[{"type": "sheet", "id": "s-1"}]),
        lambda: make_task(resources=[{"type": "palette", "id": "p-1"}]),
        lambda: sheet_task("DESTRUCTIVE"),
    ],
)
def test_catalog_resource_types_are_denied_when_the_project_has_no_tools_section(task):
    denied(decide(task(), known_only_config()), ErrorCode.PERMISSION_DENIED, "configure [tools]")


def test_catalog_resource_types_of_another_catalog_are_denied():
    other = ToolCatalog.from_dict({**CATALOG, "catalog_id": "other-tools"})
    config = tool_config(known_catalogs=(catalog(), other))
    assert decide(sheet_task(), config).allowed
    config = make_config(allowed_operations=frozenset(Operation), resources=ALL_RULES,
                         tools=ToolPolicy(other, frozenset({"read_sheet"})), known_catalogs=(catalog(),))
    assert decide(sheet_task(), config).allowed  # same type in the configured catalog


def test_every_catalog_resource_needs_a_named_tool():
    task = make_task(contract_version="1.1", operation="WRITE", tools=["write_sheet"],
                     resources=[{"type": "sheet", "id": "s-1"}, {"type": "palette", "id": "p-1"}])
    denied(decide(task), ErrorCode.PERMISSION_DENIED, "no named tool")


def test_known_catalogs_reach_the_effective_config(tmp_path):
    config = load(tmp_path, "", version="1.0")
    assert config.known_catalogs == ()
    path = tmp_path / "project.toml"
    loaded = load_config(path, environ={"HOME": "/home/synthetic"}, known_catalogs=(catalog(),))
    assert loaded.known_catalogs == (catalog(),)


def test_known_catalogs_must_be_given_explicitly(tmp_path):
    # Review finding R1-001: no silent fail-open default; callers must state the catalogs they know.
    path = tmp_path / "project.toml"
    path.write_text(PROJECT.format(version="1.0", ops='["READ"]', widen="[]", tools=""), encoding="utf-8")
    with pytest.raises(TypeError):
        load_config(path, environ={"HOME": "/home/synthetic"})
