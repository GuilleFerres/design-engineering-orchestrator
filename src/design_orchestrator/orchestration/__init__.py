"""Generic, agent-agnostic orchestration support: plans, limits, step ledger, approvals.

Any orchestrator (a person, a script, or an AI agent) drives it through the CLI. It does not
plan or reason: it validates, bounds, records, and delegates every task to the engine
(ADR-017, ADR-018).
"""

from .plan import Plan, PlanStep, parse_plan

__all__ = [
    "Plan",
    "PlanStep",
    "parse_plan",
]
