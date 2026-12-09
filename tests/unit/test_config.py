"""Configuration layers, precedence, and rejection of unsafe or unknown settings."""

from pathlib import Path

import pytest

from design_orchestrator.contracts import ErrorCode, Operation
from design_orchestrator.core.config import ConfigError, default_evidence_root, load_config

PROJECT = """
contract_version = "1.0"
project_id = "demo"

[execution]
adapter = "mock"
{execution_extra}

[policy]
{policy_extra}

[[policy.resources]]
type = "document"
id = "doc-*"
operations = {resource_ops}
{tail}
"""


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def project(tmp_path, *, execution_extra="", policy_extra="", resource_ops='["READ"]', tail=""):
    return write(tmp_path, "project.toml", PROJECT.format(
        execution_extra=execution_extra, policy_extra=policy_extra, resource_ops=resource_ops, tail=tail))


ENV = {"HOME": "/home/synthetic"}


def config_error(callable_, *args, **kwargs):
    with pytest.raises(ConfigError) as info:
        callable_(*args, **kwargs)
    assert all(error.code is ErrorCode.INVALID_CONFIG for error in info.value.errors)
    return info.value


def test_builtin_defaults_apply_when_project_is_minimal(tmp_path):
    config = load_config(project(tmp_path), environ=ENV, known_catalogs=())
    assert config.timeout_seconds == 60
    assert config.allowed_operations == {Operation.READ, Operation.VERIFY}
    assert config.widened_operations == frozenset()
    assert config.evidence_root == Path("/home/synthetic/.local/state/design-orchestrator/evidence")


def test_xdg_state_home_sets_default_evidence_root():
    assert default_evidence_root({"XDG_STATE_HOME": "/state", "HOME": "/h"}) == Path("/state/design-orchestrator/evidence")
    assert default_evidence_root({"XDG_STATE_HOME": "relative", "HOME": "/h"}) == Path("/h/.local/state/design-orchestrator/evidence")


def test_precedence_builtin_then_global_then_project(tmp_path):
    global_path = write(tmp_path, "global.toml", 'contract_version = "1.0"\n[execution]\ntimeout_seconds = 45\n[evidence]\nroot = "g-evidence"\n')
    only_global = load_config(project(tmp_path), global_path, environ=ENV, known_catalogs=())
    assert only_global.timeout_seconds == 45
    assert only_global.evidence_root == tmp_path / "g-evidence"

    project_path = project(tmp_path, execution_extra="timeout_seconds = 10", tail='[evidence]\nroot = "p-evidence"')
    both = load_config(project_path, global_path, environ=ENV, known_catalogs=())
    assert both.timeout_seconds == 10
    assert both.evidence_root == tmp_path / "p-evidence"


def test_project_may_narrow_operations(tmp_path):
    config = load_config(project(tmp_path, policy_extra='allowed_operations = ["READ"]'), environ=ENV, known_catalogs=())
    assert config.allowed_operations == {Operation.READ}


def test_silent_widening_is_rejected(tmp_path):
    path = project(tmp_path, policy_extra='allowed_operations = ["READ", "WRITE"]')
    error = config_error(load_config, path, environ=ENV, known_catalogs=())
    assert "WRITE" in str(error) and "widen_operations" in str(error)


def test_destructive_requires_explicit_widening(tmp_path):
    path = project(tmp_path, policy_extra='allowed_operations = ["READ", "DESTRUCTIVE"]')
    config_error(load_config, path, environ=ENV, known_catalogs=())


def test_explicit_widening_is_accepted_and_recorded(tmp_path):
    path = project(tmp_path, policy_extra='allowed_operations = ["READ", "WRITE"]\nwiden_operations = ["WRITE"]', resource_ops='["READ", "WRITE"]')
    config = load_config(path, environ=ENV, known_catalogs=())
    assert config.allowed_operations == {Operation.READ, Operation.WRITE}
    assert config.widened_operations == {Operation.WRITE}


def test_global_ceiling_can_include_write_without_project_widening(tmp_path):
    global_path = write(tmp_path, "global.toml", 'contract_version = "1.0"\n[policy]\nallowed_operations = ["READ", "WRITE"]\n')
    path = project(tmp_path, policy_extra='allowed_operations = ["READ", "WRITE"]')
    config = load_config(path, global_path, environ=ENV, known_catalogs=())
    assert config.widened_operations == frozenset()


@pytest.mark.parametrize(
    "policy_extra",
    ['widen_operations = ["WRITE"]', 'allowed_operations = ["READ"]\nwiden_operations = ["WRITE"]'],
)
def test_inconsistent_widening_is_rejected(tmp_path, policy_extra):
    config_error(load_config, project(tmp_path, policy_extra=policy_extra), environ=ENV, known_catalogs=())


def test_resource_rule_cannot_grant_more_than_project_allows(tmp_path):
    error = config_error(load_config, project(tmp_path, resource_ops='["READ", "WRITE"]'), environ=ENV, known_catalogs=())
    assert error.errors[0].path == "/policy/resources/0/operations"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"execution_extra": "retries = 3"},
        {"tail": "[telemetry]\nenabled = true"},
        {"execution_extra": 'timeout_seconds = "30"'},
        {"execution_extra": "timeout_seconds = 0"},
        {"policy_extra": 'allowed_operations = ["DELETE"]'},
    ],
)
def test_unknown_or_mistyped_settings_are_rejected(tmp_path, kwargs):
    config_error(load_config, project(tmp_path, **kwargs), environ=ENV, known_catalogs=())


def test_unsupported_config_version_is_rejected(tmp_path):
    path = write(tmp_path, "p.toml", project(tmp_path).read_text().replace('"1.0"', '"2.0"', 1))
    with pytest.raises(ConfigError) as info:
        load_config(path, environ=ENV, known_catalogs=())
    assert info.value.errors[0].code is ErrorCode.UNSUPPORTED_CONTRACT_VERSION


def test_unknown_global_key_is_rejected(tmp_path):
    global_path = write(tmp_path, "global.toml", 'contract_version = "1.0"\n[policy]\nresources = []\n')
    config_error(load_config, project(tmp_path), global_path, environ=ENV, known_catalogs=())


def test_invalid_toml_and_missing_file_are_reported(tmp_path):
    config_error(load_config, write(tmp_path, "bad.toml", "project_id = "), environ=ENV, known_catalogs=())
    config_error(load_config, tmp_path / "missing.toml", environ=ENV, known_catalogs=())
