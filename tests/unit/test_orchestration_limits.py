"""Orchestration limits narrow the project policy and never widen it."""

import pytest
from helpers import make_config
from orchestration_support import DOCS_CONFIG, DOCS_LIMITS

from design_orchestrator.contracts import Operation, Resource
from design_orchestrator.core.config import load_config
from design_orchestrator.orchestration import LimitsError, default_limits, load_limits
from design_orchestrator.orchestration.limits import parse_limits

CONFIG = make_config()


def base(**limits):
    return {"config_version": "1.0", "project_id": "demo", "limits": limits}


def test_defaults_exclude_destructive_and_follow_the_project():
    limits = default_limits(make_config(allowed_operations=frozenset(Operation)))
    assert Operation.DESTRUCTIVE not in limits.allowed_operations
    assert limits.max_tasks == 10 and limits.max_steps == 20 and limits.resources is None
    assert limits.source == "built-in defaults"


def test_example_limits_load_for_the_demo_project():
    config = load_config(DOCS_CONFIG, known_catalogs=())
    limits = load_limits(DOCS_LIMITS, config)
    assert limits.max_tasks == 5 and limits.max_steps == 10 and limits.approval_ttl_seconds == 900
    assert limits.resource_allowed(Resource("document", "doc-intro"))
    assert not limits.resource_allowed(Resource("component", "cmp-button"))


@pytest.mark.parametrize(
    "document, fragment",
    [
        (base(allowed_operations=["READ", "DESTRUCTIVE"]), "DESTRUCTIVE"),
        ({**base(), "project_id": "other"}, "project_id"),
        ({**base(), "config_version": "2.0"}, "config_version"),
        ({**base(), "extra": 1}, "unknown"),
        (base(max_steps=0), "max_steps"),
        (base(max_tasks=True), "max_tasks"),
        (base(max_duration_seconds=10**9), "max_duration_seconds"),
        (base(resources=[{"type": "document"}]), "type and an id"),
        (base(allowed_operations=["READ", "TELEPORT"]), "unknown operation"),
    ],
)
def test_invalid_limits_are_rejected(document, fragment):
    with pytest.raises(LimitsError) as info:
        parse_limits(document, CONFIG, "test")
    assert fragment in str(info.value)


def test_limits_cannot_enable_an_operation_the_project_denies():
    config = make_config(allowed_operations=frozenset({Operation.READ}))
    with pytest.raises(LimitsError) as info:
        parse_limits(base(allowed_operations=["READ", "WRITE"]), config, "test")
    assert "exceed the project policy" in str(info.value)


def test_missing_limits_file_stops_safely(tmp_path):
    with pytest.raises(LimitsError):
        load_limits(tmp_path / "missing.toml", CONFIG)
