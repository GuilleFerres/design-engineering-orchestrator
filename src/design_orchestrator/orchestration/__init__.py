"""Generic, agent-agnostic orchestration support: plans, limits, step ledger, approvals.

Any orchestrator (a person, a script, or an AI agent) drives it through the CLI. It does not
plan or reason: it validates, bounds, records, and delegates every task to the engine
(ADR-017, ADR-018).
"""

from .limits import LimitsError, OrchestrationLimits, default_limits, load_limits
from .plan import Plan, PlanStep, parse_plan
from .runner import PlanCheck, PlanRunner, StepReport

__all__ = [
    "LimitsError",
    "OrchestrationLimits",
    "Plan",
    "PlanCheck",
    "PlanRunner",
    "PlanStep",
    "StepReport",
    "default_limits",
    "load_limits",
    "parse_plan",
]
