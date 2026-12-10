"""Sequential, bounded execution of plan steps through the engine (ADR-018).

The runner makes no decision an orchestrator should make (it does not plan, choose, or retry).
It enforces in code what must never depend on instructions:

* a plan grants nothing: every step is submitted to the ``Engine``, which authorizes it;
* limits (tasks, attempts, duration, operations, resources) and DESTRUCTIVE refusal;
* one step at a time per plan (OS lock), dependencies satisfied before a step runs;
* a step that was dispatched is never submitted again (no automatic retries, no repeated writes);
* a plan cannot change after its first step ran (fingerprint);
* write-ahead attempts (ADR-019): the intent of an attempt, with its run id, is on disk before
  the engine is called, and nothing is dispatched if it cannot be recorded. The outcome is
  recorded afterwards. An intent without an outcome means the result is UNKNOWN: the task may
  or may not have run. It is never dispatched again; a write in that state can only be
  resolved by a VERIFY step that covers it, or by a person. This is at-most-once dispatch per
  step, not exactly-once execution.

The ``next_action`` it returns is a classification of the result, not a command.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..adapters.registry import AdapterNotFound, AdapterRegistry
from ..contracts.enums import ErrorCode, ExecutionStatus, Operation, TaskState, VerificationStatus
from ..contracts.models import EffectiveConfig, ErrorDetail, TaskResult, format_timestamp, parse_timestamp
from ..core.engine import Engine, utc_now
from ..core.evidence import FileApprovalLedger, FileEvidenceStore
from ..security.approvals import InMemoryApprovalProvider
from ..security.policy import PolicyEngine
from . import approvals as appr
from .limits import OrchestrationLimits
from .plan import Plan, PlanStep
from ..core.evidence import EvidenceError
from .store import OrchestrationStore, RecordExists, StateCorrupt

# next_action values
CONTINUE = "continue"
VERIFY = "verify"
REQUEST_APPROVAL = "request_approval"
AWAIT_APPROVAL = "await_approval"
STOP = "stop"
DONE = "done"

REVIEW_REASONS = frozenset(
    {
        "invalid_result",
        "ambiguous_write",
        "review_required",
        "verification_failed",
        "engine_error",
        "outcome_unknown",
        "record_failed",
        "state_corrupt",
    }
)


@dataclass(frozen=True)
class StepCheck:
    step_id: str
    task_id: str
    task_fingerprint: str
    operation: str
    authorized: bool
    requires_approval: bool
    errors: tuple[ErrorDetail, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "step_id": self.step_id,
            "task_id": self.task_id,
            "task_fingerprint": self.task_fingerprint,
            "operation": self.operation,
            "authorized": self.authorized,
            "requires_approval": self.requires_approval,
            "errors": [error.to_dict() for error in self.errors],
        }


@dataclass(frozen=True)
class PlanCheck:
    plan_id: str
    plan_fingerprint: str
    steps: tuple[StepCheck, ...]
    errors: tuple[ErrorDetail, ...]

    @property
    def authorized(self) -> bool:
        return not self.errors and all(step.authorized for step in self.steps)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "plan_fingerprint": self.plan_fingerprint,
            "authorized": self.authorized,
            "steps": [step.to_dict() for step in self.steps],
            "errors": [error.to_dict() for error in self.errors],
            "note": "A plan grants no permission; the engine authorizes every task again when it runs.",
        }


@dataclass
class StepReport:
    plan_id: str
    step_id: str
    submitted: bool
    next_action: str
    reason: str
    result: TaskResult | None = None
    attempt: int | None = None
    approval_request_id: str | None = None
    errors: list[ErrorDetail] = field(default_factory=list)

    @property
    def review_required(self) -> bool:
        return self.reason in REVIEW_REASONS

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "step_id": self.step_id,
            "submitted": self.submitted,
            "attempt": self.attempt,
            "next_action": self.next_action,
            "reason": self.reason,
            "review_required": self.review_required,
            "approval_request_id": self.approval_request_id,
            "result": None if self.result is None else self.result.to_dict(),
            "errors": [error.to_dict() for error in self.errors],
        }


class PlanStateError(Exception):
    """The request conflicts with the recorded state of the plan. Nothing was written."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


def _denied(message: str, path: str | None = None) -> ErrorDetail:
    return ErrorDetail(ErrorCode.PERMISSION_DENIED, message, path)


def _evidence(message: str) -> ErrorDetail:
    return ErrorDetail(ErrorCode.EVIDENCE_ERROR, message)


def _codes(record: dict[str, Any]) -> set[str]:
    return set(record.get("error_codes", ()))


def _unverified_write(record: dict[str, Any] | None) -> bool:
    """A write that ran and reported success, whose effect still needs a VERIFY task."""
    return bool(
        record
        and record["operation"] in (Operation.WRITE.value, Operation.DESTRUCTIVE.value)
        and record["status"] == TaskState.REQUIRES_REVIEW.value
        and record["execution_status"] == ExecutionStatus.SUCCEEDED.value
        and record["verification_status"] == VerificationStatus.PENDING.value
        and _codes(record) == {ErrorCode.VERIFICATION_REQUIRED.value}
    )


def _outcome_unknown(record: dict[str, Any] | None) -> bool:
    """An attempt whose intent was recorded but whose outcome never was (crash or disk failure)."""
    return bool(record and not record.get("outcome_recorded", True))


_ENGINE_FAILURE = frozenset({ErrorCode.INTERNAL_ERROR.value, ErrorCode.EVIDENCE_ERROR.value})


def _may_have_run(record: dict[str, Any]) -> bool:
    """True unless the engine certainly did not dispatch this attempt.

    Execution status alone is not enough: an engine failure after the adapter returned can
    still report NOT_EXECUTED. Anything that is not a clean refusal counts as dispatched.
    """
    return bool(
        _outcome_unknown(record)
        or record["execution_status"] != ExecutionStatus.NOT_EXECUTED.value
        or record["status"] == TaskState.REQUIRES_REVIEW.value
        or _codes(record) & _ENGINE_FAILURE
    )


def _awaiting_verification(record: dict[str, Any] | None) -> bool:
    """A write whose effect only a VERIFY step can establish.

    Unverified (succeeded, verification pending), of unknown outcome, or ended for review after
    it may have run (an ambiguous write or an engine failure).
    """
    if _unverified_write(record):
        return True
    return bool(
        record
        and record["operation"] in (Operation.WRITE.value, Operation.DESTRUCTIVE.value)
        and _may_have_run(record)
        and record["status"] in (None, TaskState.REQUIRES_REVIEW.value)
    )


def _completed(record: dict[str, Any] | None) -> bool:
    return bool(record and record["status"] == TaskState.COMPLETED.value)


def _covers(verifier: PlanStep, target: PlanStep) -> bool:
    return set(target.task.resources) <= set(verifier.task.resources)


class PlanRunner:
    def __init__(
        self,
        config: EffectiveConfig,
        registry: AdapterRegistry,
        limits: OrchestrationLimits,
        *,
        clock: Callable[[], datetime] = utc_now,
        monotonic: Callable[[], float] = time.monotonic,
        new_run_id: Callable[[], str] = lambda: uuid.uuid4().hex,
    ) -> None:
        self.config = config
        self.registry = registry
        self.limits = limits
        self.store = OrchestrationStore(config.evidence_root, config.project_id)
        self._policy = PolicyEngine(config)
        self._clock = clock
        self._monotonic = monotonic
        self._new_run_id = new_run_id

    @staticmethod
    def store_for(config: EffectiveConfig) -> OrchestrationStore:
        return OrchestrationStore(config.evidence_root, config.project_id)

    # ------------------------------------------------------------------ preview

    def check_plan(self, plan: Plan) -> PlanCheck:
        """Preview authorization of every step without executing anything."""
        errors: list[ErrorDetail] = []
        if plan.project_id != self.config.project_id:
            errors.append(_denied("plan project_id does not match the configured project", "/project_id"))
        if len(plan.steps) > self.limits.max_tasks:
            errors.append(_denied(f"plan has more than max_tasks={self.limits.max_tasks} steps", "/steps"))
        return PlanCheck(plan.plan_id, plan.fingerprint, tuple(self._check_step(s) for s in plan.steps), tuple(errors))

    def _check_step(self, step: PlanStep) -> StepCheck:
        task = step.task
        problems: list[ErrorDetail] = []
        requires = task.operation.mutates_external_state
        if task.operation not in self.limits.allowed_operations:
            problems.append(_denied(f"operation {task.operation.value} is outside the orchestration limits", "/operation"))
        for index, resource in enumerate(task.resources):
            if not self.limits.resource_allowed(resource):
                problems.append(_denied("resource is outside the orchestration limits", f"/resources/{index}"))
        try:
            adapter = self.registry.get(task.adapter)
        except AdapterNotFound:
            problems.append(ErrorDetail(ErrorCode.ADAPTER_NOT_FOUND, "no adapter registered with that id", "/adapter"))
        else:
            decision = self._policy.evaluate(task, adapter.capabilities())
            requires = decision.requires_approval
            problems.extend(decision.errors)
        if step.requires_approval != requires:
            problems.append(
                _denied("requires_approval does not match the engine policy for this operation", "/requires_approval")
            )
        return StepCheck(step.step_id, task.task_id, task.fingerprint(), task.operation.value, not problems, requires, tuple(problems))

    # ------------------------------------------------------------------ state

    def _latest(self, attempts: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        for record in attempts:
            latest[record["step_id"]] = record
        return latest

    def _verified_by_later_step(self, plan: Plan, target: PlanStep, latest: dict[str, dict[str, Any]]) -> bool:
        for step in plan.steps:
            record = latest.get(step.step_id)
            if (
                step.task.operation is Operation.VERIFY
                and target.step_id in step.depends_on
                and _covers(step, target)
                and _completed(record)
                and record["verification_status"] == VerificationStatus.VERIFIED.value  # type: ignore[index]
            ):
                return True
        return False

    def _step_done(self, plan: Plan, step: PlanStep, latest: dict[str, dict[str, Any]]) -> bool:
        record = latest.get(step.step_id)
        if _completed(record):
            return True
        return _awaiting_verification(record) and self._verified_by_later_step(plan, step, latest)

    def _dependency_ok(self, plan: Plan, step: PlanStep, dep: PlanStep, latest: dict[str, dict[str, Any]]) -> bool:
        if self._step_done(plan, dep, latest):
            return True
        # A VERIFY step may run right after the write it checks, also to resolve an unknown outcome.
        return (
            step.task.operation is Operation.VERIFY
            and _covers(step, dep)
            and _awaiting_verification(latest.get(dep.step_id))
        )

    def _checked_attempts(self, plan: Plan) -> list[dict[str, Any]]:
        """Attempts of ``plan``; ``StateCorrupt`` if any record does not belong to this exact plan."""
        attempts = self.store.attempts(plan.plan_id)
        for record in attempts:
            step = plan.step(record["step_id"])
            if (
                step is None
                or record["plan_fingerprint"] != plan.fingerprint
                or record["task_fingerprint"] != step.task.fingerprint()
                or record["operation"] != step.task.operation.value
            ):
                raise StateCorrupt(f"attempt {record['attempt']:04d} does not belong to this plan")
        return attempts

    def status(self, plan: Plan) -> dict[str, Any]:
        record = self.store.plan_record(plan.plan_id)
        plan_changed = bool(record and record["plan_fingerprint"] != plan.fingerprint)
        limits_changed = bool(record and record.get("limits_fingerprint") != self.limits.fingerprint())
        if plan_changed or limits_changed:
            # Recorded attempts belong to another plan or other limits: report that, not corruption.
            return {
                "plan_id": plan.plan_id,
                "plan_fingerprint": plan.fingerprint,
                "started_at": record["started_at"],  # type: ignore[index]
                "plan_changed": plan_changed,
                "limits_changed": limits_changed,
                "attempts_used": None,
                "running": None,
                "limits": self.limits.to_dict(),
                "done": False,
                "next_step": None,
                "steps": [],
                "note": "use the plan and the limits it started with, or a new plan_id",
            }
        attempts = self._checked_attempts(plan) if record is not None else []
        # Probe the lock only when an attempt lacks its outcome: that is the only case where it
        # tells "still running" apart from "outcome unknown", and probing briefly takes the lock.
        running = any(_outcome_unknown(a) for a in attempts) and self.store.is_locked(plan.plan_id)
        latest = self._latest(attempts)
        steps = []
        next_step = None
        for step in plan.steps:
            last = latest.get(step.step_id)
            dispatched = any(a["step_id"] == step.step_id and _may_have_run(a) for a in attempts)
            done = self._step_done(plan, step, latest)
            request_id = approval = None
            if step.task.operation.mutates_external_state:
                request_id, approval = self._current_request(step)
            deps_ok = all(self._dependency_ok(plan, step, plan.steps[plan.index(d)], latest) for d in step.depends_on)
            if next_step is None and not done and not dispatched and deps_ok:
                next_step = step.step_id
            steps.append(
                {
                    "step_id": step.step_id,
                    "task_id": step.task.task_id,
                    "operation": step.task.operation.value,
                    "done": done,
                    "dispatched": dispatched,
                    "last_status": None if last is None else last["status"],
                    "last_reason": None if last is None else last["reason"],
                    "last_run_id": None if last is None else last["run_id"],
                    "attempts": sum(1 for a in attempts if a["step_id"] == step.step_id),
                    # Intent recorded, outcome not: it may or may not have run. Never re-dispatched.
                    "outcome_unknown": _outcome_unknown(last) and not running,
                    "in_progress": _outcome_unknown(last) and running,
                    "approval_request_id": request_id,
                    "approval": approval,
                }
            )
        return {
            "plan_id": plan.plan_id,
            "plan_fingerprint": plan.fingerprint,
            "started_at": None if record is None else record["started_at"],
            "plan_changed": False,
            "limits_changed": False,
            "attempts_used": len(attempts),
            "running": running,
            "limits": self.limits.to_dict(),
            "done": all(s["done"] for s in steps),
            "next_step": next_step,
            "steps": steps,
        }

    # ------------------------------------------------------------------ approvals

    def request_approval(self, plan: Plan, step_id: str, requested_by: str) -> dict[str, Any]:
        step = plan.step(step_id)
        if step is None:
            raise ValueError("unknown step")
        if not step.task.operation.mutates_external_state:
            raise ValueError("this step does not require an approval")
        problem = appr.name_problem(requested_by)
        if problem:
            raise ValueError(f"invalid requester name: {problem}")
        record = self.store.plan_record(plan.plan_id)
        if record is not None and record["plan_fingerprint"] != plan.fingerprint:
            raise PlanStateError("plan_changed", "the plan changed after its first step ran; use a new plan_id")
        if record is not None and record.get("limits_fingerprint") != self.limits.fingerprint():
            # The approval TTL is part of the limits bound to the plan.
            raise PlanStateError("limits_changed", "the orchestration limits differ from those the plan started with")
        generation, latest = self._latest_generation(step)
        status = self._current_request(step)[1]
        if generation == 0 or status == appr.EXPIRED:
            generation += 1
        elif status in (appr.PENDING, appr.APPROVED) and latest.get("limits_fingerprint") != self.limits.fingerprint():  # type: ignore[union-attr]
            # Requested under other limits: it can never be used, so ask again under these.
            # A rejection or a used approval stays final.
            generation += 1
        if generation > appr.MAX_GENERATIONS:
            raise ValueError("too many expired requests for this task")
        document = appr.build_request(
            plan,
            step,
            requested_by=requested_by,
            now=self._clock(),
            ttl_seconds=self.limits.approval_ttl_seconds,
            generation=generation,
            limits_fingerprint=self.limits.fingerprint(),
            shared_resources=self._shared_resources(step),
        )
        stored = self.store.create_request(document["request_id"], document)
        return {
            "request": stored,
            "status": self._current_request(step)[1],
            "confirmation_code": appr.confirmation_code(stored),
        }

    def _shared_resources(self, step: PlanStep) -> list[dict[str, str]]:
        """Resources of the step whose type the configured tool catalog marks as shared."""
        tools = self.config.tools
        if tools is None:
            return []
        return [r.to_dict() for r in step.task.resources if tools.catalog.is_shared(r.type)]

    def _latest_generation(self, step: PlanStep) -> tuple[int, dict[str, Any] | None]:
        """The newest request for this exact task, as (generation, request); (0, None) if none."""
        latest: tuple[int, dict[str, Any] | None] = (0, None)
        for generation in range(1, appr.MAX_GENERATIONS + 1):
            request = self.store.request(appr.request_id_for(step, generation))
            if request is None:
                break
            if request["task_fingerprint"] != step.task.fingerprint():
                raise StateCorrupt(f"approval request {request['request_id']} is not for this task")
            latest = (generation, request)
        return latest

    def _current_request(self, step: PlanStep) -> tuple[str | None, str]:
        request, _, status = self._approval_state(step)
        return (None if request is None else request["request_id"]), status

    def _approval_state(self, step: PlanStep) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str]:
        """The latest request for ``step``, its checked decision, and its status (read once)."""
        _, request = self._latest_generation(step)
        if request is None:
            return None, None, appr.NOT_REQUESTED
        request_id = request["request_id"]
        decision = self.store.decision(request_id)
        if decision is not None:
            problem = appr.decision_problem(request, decision)
            if problem is not None:
                raise StateCorrupt(f"decision for {request_id} is inconsistent: {problem}")
        approval = appr.approval_from_decision(decision)
        if approval is not None and self.store.approval_used(approval.approval_id):
            # A consumed approval is final: it is never renewed, even after it expires.
            return request, decision, appr.USED
        return request, decision, appr.approval_status(request, decision, self._clock())

    # ------------------------------------------------------------------ execution

    def run_step(self, plan: Plan, step_id: str) -> StepReport:
        step = plan.step(step_id)
        if step is None:
            return StepReport(plan.plan_id, step_id, False, STOP, "unknown_step", errors=[_denied("unknown step", "/step")])
        check = self.check_plan(plan)
        if not check.authorized:
            errors = list(check.errors) + [e for s in check.steps for e in s.errors]
            return StepReport(plan.plan_id, step_id, False, STOP, "plan_not_authorized", errors=errors)
        try:
            with self.store.lock(plan.plan_id) as held:
                if not held:
                    return StepReport(
                        plan.plan_id, step_id, False, STOP, "plan_busy", errors=[_denied("another step of this plan is running")]
                    )
                return self._run_locked(plan, step)
        except StateCorrupt as exc:
            # Never skip or rebuild a record: a person must look at it (nothing was dispatched).
            return StepReport(plan.plan_id, step_id, False, STOP, "state_corrupt", errors=[_evidence(str(exc))])
        except EvidenceError as exc:
            return StepReport(plan.plan_id, step_id, False, STOP, "state_unavailable", errors=[_evidence(str(exc))])

    def _refuse(self, plan: Plan, step: PlanStep, reason: str, message: str, request_id: str | None = None) -> StepReport:
        return StepReport(plan.plan_id, step.step_id, False, STOP, reason, approval_request_id=request_id, errors=[_denied(message)])

    def _run_locked(self, plan: Plan, step: PlanStep) -> StepReport:
        now = self._clock()
        record = self.store.begin_plan(
            plan.plan_id,
            {
                "plan_id": plan.plan_id,
                "plan_fingerprint": plan.fingerprint,
                "limits_fingerprint": self.limits.fingerprint(),
                "started_at": format_timestamp(now),
            },
        )
        if record["plan_fingerprint"] != plan.fingerprint:
            return self._refuse(plan, step, "plan_changed", "the plan changed after its first step ran; use a new plan_id")
        if record.get("limits_fingerprint") != self.limits.fingerprint():
            # Limits are bound to the plan when it starts: they cannot be dropped or swapped later.
            return self._refuse(
                plan, step, "limits_changed", "the orchestration limits differ from those the plan started with"
            )
        elapsed = (now - parse_timestamp(record["started_at"])).total_seconds()
        if elapsed >= self.limits.max_duration_seconds:
            return self._refuse(plan, step, "limit_max_duration", "max_duration_seconds reached for this plan")
        attempts = self._checked_attempts(plan)
        latest = self._latest(attempts)
        if _outcome_unknown(latest.get(step.step_id)):
            return self._outcome_unknown_report(plan, step)
        if len(attempts) >= self.limits.max_steps:
            return self._refuse(plan, step, "limit_max_steps", "max_steps reached for this plan")
        if any(a["step_id"] == step.step_id and _may_have_run(a) for a in attempts):
            return self._refuse(
                plan, step, "step_already_dispatched", "this step was already dispatched; it is never submitted again"
            )
        for dep in step.depends_on:
            if not self._dependency_ok(plan, step, plan.steps[plan.index(dep)], latest):
                return self._refuse(plan, step, "dependency_not_satisfied", f"dependency {dep} is not complete")

        request_id = None
        provider = InMemoryApprovalProvider(record_use=FileApprovalLedger(self.config.evidence_root, self.config.project_id).consume)
        approval_id = None
        if step.task.operation.mutates_external_state:
            request, decision, status = self._approval_state(step)
            request_id = None if request is None else request["request_id"]
            if status == appr.REJECTED:
                return self._refuse(plan, step, "approval_rejected", "a person rejected this task", request_id)
            if status == appr.PENDING:
                # Nobody decided yet: submitting would only be refused again. Asking again does
                # not use up max_steps and records nothing.
                return StepReport(
                    plan.plan_id, step.step_id, False, AWAIT_APPROVAL, "approval_pending",
                    approval_request_id=request_id,
                )
            if request is not None and request.get("limits_fingerprint") != self.limits.fingerprint():
                # The approval (and its TTL) was requested under other limits than this plan runs with.
                return self._refuse(
                    plan, step, "limits_changed", "the approval was requested under different orchestration limits",
                    request_id,
                )
            approval = appr.approval_from_decision(decision)
            if approval is not None:
                provider.add(approval)
                approval_id = approval.approval_id

        number = len(attempts) + 1
        run_id = self._new_run_id()
        intent = {
            "attempt": number,
            "plan_id": plan.plan_id,
            "plan_fingerprint": plan.fingerprint,
            "step_id": step.step_id,
            "task_id": step.task.task_id,
            "task_fingerprint": step.task.fingerprint(),
            "operation": step.task.operation.value,
            "run_id": run_id,
            "approval_request_id": request_id,
            "approval_id": approval_id,
            "dispatched_at": format_timestamp(self._clock()),
        }
        try:
            # Write-ahead: if this cannot be made durable, the task is not dispatched at all.
            self.store.record_intent(plan.plan_id, intent)
        except (RecordExists, EvidenceError) as exc:
            detail = "attempt already exists" if isinstance(exc, RecordExists) else str(exc)
            return StepReport(
                plan.plan_id, step.step_id, False, STOP, "record_failed", None, None, request_id,
                [_evidence(f"the attempt could not be recorded before dispatch; nothing was dispatched ({detail})")],
            )

        engine = Engine(
            self.config,
            self.registry,
            provider,
            FileEvidenceStore(self.config.evidence_root),
            clock=self._clock,
            monotonic=self._monotonic,
            new_run_id=lambda: run_id,
        )
        result = engine.submit(step.task.to_dict())
        record_doc = {
            "attempt": number,
            "plan_id": plan.plan_id,
            "plan_fingerprint": plan.fingerprint,
            "step_id": step.step_id,
            "task_id": step.task.task_id,
            "task_fingerprint": step.task.fingerprint(),
            "operation": step.task.operation.value,
            "run_id": run_id,
            "status": result.status.value,
            "execution_status": result.execution_status.value,
            "verification_status": result.verification_status.value,
            "error_codes": sorted({error.code.value for error in result.errors}),
            "approval_request_id": request_id,
            # The approval id is recorded whenever the engine consumed it, even if nothing ran.
            "approval_id": approval_id
            if approval_id and (
                result.execution_status is not ExecutionStatus.NOT_EXECUTED or self.store.approval_used(approval_id)
            )
            else None,
            "recorded_at": format_timestamp(self._clock()),
        }
        latest[step.step_id] = record_doc
        try:
            next_action, reason = self._classify(plan, step, record_doc, latest, request_id)
        except StateCorrupt:
            next_action, reason = STOP, "state_corrupt"  # the outcome is still recorded below
        except EvidenceError:
            next_action, reason = STOP, "state_unavailable"
        record_doc["next_action"] = next_action
        record_doc["reason"] = reason
        try:
            self.store.record_attempt(plan.plan_id, record_doc)
        except (RecordExists, EvidenceError) as exc:
            # The task ran (or may have); its outcome is not on disk. The next call sees an
            # attempt of unknown outcome and never dispatches it again.
            detail = "outcome record already exists" if isinstance(exc, RecordExists) else str(exc)
            return StepReport(
                plan.plan_id, step.step_id, True, STOP, "record_failed", result, number, request_id,
                [_evidence(f"the outcome could not be recorded; review before continuing ({detail})")],
            )
        return StepReport(plan.plan_id, step.step_id, True, next_action, reason, result, number, request_id)

    def _outcome_unknown_report(self, plan: Plan, step: PlanStep) -> StepReport:
        """The last attempt of ``step`` was dispatched but its outcome was never recorded."""
        verifier = None
        if step.task.operation.mutates_external_state:
            verifier = next(
                (
                    s.step_id
                    for s in plan.steps
                    if s.task.operation is Operation.VERIFY and step.step_id in s.depends_on and _covers(s, step)
                ),
                None,
            )
        message = (
            "the last attempt of this step started but its outcome was never recorded; it may or may "
            "not have run and it is never dispatched again"
        )
        if verifier is not None:
            message += f"; run the VERIFY step {verifier} to establish the result"
        return StepReport(
            plan.plan_id, step.step_id, False, VERIFY if verifier else STOP, "outcome_unknown", errors=[_denied(message)]
        )

    def _classify(
        self, plan: Plan, step: PlanStep, record: dict[str, Any], latest: dict[str, dict[str, Any]], request_id: str | None
    ) -> tuple[str, str]:
        codes = _codes(record)
        status = record["status"]
        if codes & {ErrorCode.INTERNAL_ERROR.value, ErrorCode.EVIDENCE_ERROR.value}:
            return STOP, "engine_error"
        if status == TaskState.COMPLETED.value:
            done = all(self._step_done(plan, s, latest) for s in plan.steps)
            return (DONE, "plan_complete") if done else (CONTINUE, "step_completed")
        if status == TaskState.BLOCKED.value:
            if ErrorCode.APPROVAL_REQUIRED.value in codes:
                if self._current_request(step)[1] == appr.PENDING:
                    return AWAIT_APPROVAL, "approval_pending"
                return REQUEST_APPROVAL, "approval_required"
            if ErrorCode.INVALID_APPROVAL.value in codes:
                if self._current_request(step)[1] == appr.EXPIRED:
                    # The approval lapsed unused: a person may be asked again.
                    return REQUEST_APPROVAL, "approval_expired"
                return STOP, "approval_invalid"
            return STOP, "policy_denied"
        if status == TaskState.FAILED.value:
            for code, reason in (
                (ErrorCode.USAGE_LIMIT, "usage_limit"),
                (ErrorCode.INVALID_RESULT, "invalid_result"),
                (ErrorCode.EXECUTION_TIMEOUT, "execution_timeout"),
            ):
                if code.value in codes:
                    return STOP, reason
            return STOP, "execution_failed"
        # REQUIRES_REVIEW
        if step.task.operation.mutates_external_state:
            return (VERIFY, "verification_required") if _unverified_write(record) else (STOP, "ambiguous_write")
        if record["verification_status"] == VerificationStatus.FAILED.value:
            return STOP, "verification_failed"
        return STOP, "review_required"
