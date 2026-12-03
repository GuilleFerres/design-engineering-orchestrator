"""PolicyEngine: deny by default, resources, capabilities, approvals required."""

import pytest
from helpers import make_config, make_task

from design_orchestrator.adapters.mock import MockAdapter
from design_orchestrator.contracts import ErrorCode, Operation, ResourceRule
from design_orchestrator.core.config import DEFAULT_ALLOWED_OPERATIONS
from design_orchestrator.security.policy import PolicyEngine

CAPS = MockAdapter(operations=list(Operation)).capabilities()


def decide(task, config=None, caps=CAPS):
    return PolicyEngine(config or make_config()).evaluate(task, caps)


def denied(decision, code):
    assert not decision.allowed
    assert [error.code for error in decision.errors] == [code]


def test_authorized_read_is_allowed_without_approval():
    decision = decide(make_task())
    assert decision.allowed and not decision.requires_approval


@pytest.mark.parametrize("operation", ["WRITE", "DESTRUCTIVE"])
def test_mutating_operations_require_approval(operation):
    config = make_config(allowed_operations=frozenset(Operation),
                         resources=(ResourceRule("document", "doc-*", frozenset(Operation)),))
    decision = decide(make_task(operation=operation), config)
    assert decision.allowed and decision.requires_approval


def test_default_policy_denies_write_and_destructive():
    config = make_config(allowed_operations=DEFAULT_ALLOWED_OPERATIONS, widened_operations=frozenset())
    denied(decide(make_task(operation="WRITE"), config), ErrorCode.PERMISSION_DENIED)
    denied(decide(make_task(operation="DESTRUCTIVE"), config), ErrorCode.PERMISSION_DENIED)


def test_empty_resource_rules_deny_everything():
    denied(decide(make_task(), make_config(resources=())), ErrorCode.PERMISSION_DENIED)


@pytest.mark.parametrize(
    "resources",
    [
        [{"type": "document", "id": "other-1"}],
        [{"type": "component", "id": "cmp-2"}],
        [{"type": "document", "id": "doc-1"}, {"type": "asset", "id": "a-1"}],
    ],
)
def test_unauthorized_resources_are_denied(resources):
    denied(decide(make_task(resources=resources)), ErrorCode.PERMISSION_DENIED)


def test_resource_rule_operations_are_enforced():
    # cmp-1 is authorized for READ only.
    resources = [{"type": "component", "id": "cmp-1"}]
    assert decide(make_task(resources=resources)).allowed
    denied(decide(make_task(operation="WRITE", resources=resources)), ErrorCode.PERMISSION_DENIED)


def test_prefix_rule_matches_prefix_only():
    assert decide(make_task(resources=[{"type": "document", "id": "doc-anything"}])).allowed
    denied(decide(make_task(resources=[{"type": "document", "id": "xdoc-1"}])), ErrorCode.PERMISSION_DENIED)


def test_project_and_adapter_must_match_configuration():
    denied(decide(make_task(project_id="other")), ErrorCode.PERMISSION_DENIED)
    denied(decide(make_task(adapter="other")), ErrorCode.PERMISSION_DENIED)


def test_adapter_capabilities_are_checked():
    read_only = MockAdapter(operations=[Operation.READ], resource_types=["component"]).capabilities()
    denied(decide(make_task(operation="VERIFY"), caps=read_only), ErrorCode.UNSUPPORTED_OPERATION)
    denied(decide(make_task(), caps=read_only), ErrorCode.UNSUPPORTED_OPERATION)
