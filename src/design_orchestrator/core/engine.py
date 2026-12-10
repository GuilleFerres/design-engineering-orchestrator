"""Execution engine: validate -> authorize -> approve -> dispatch -> validate result -> record.

The engine is deterministic. It uses no AI model, makes no design decision, never retries,
and never runs tasks in parallel. It does not import concrete adapters: they come from the
``AdapterRegistry`` it receives.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from ..adapters.base import AdapterError, AgentAdapter
from ..adapters.registry import AdapterNotFound, AdapterRegistry
from ..contracts.enums import (
    AdapterOutcome,
    AuthorizationDecision,
    ErrorCode,
    ExecutionStatus,
    Operation,
    TaskState,
    VerificationStatus,
)
from ..contracts.models import (
    EffectiveConfig,
    ErrorDetail,
    Evidence,
    ExecutionContext,
    StateEntry,
    Task,
    TaskResult,
    canonical_json,
    format_timestamp,
)
from ..contracts.parsing import check_document, parse_task
from ..contracts.versioning import minor_of
from ..security.approvals import ApprovalProvider, check_approval
from ..security.policy import PolicyEngine
from ..security.redaction import sanitize_message
from ..security.tools import impact_of
from .evidence import EvidenceError, EvidenceStore
from .lifecycle import TaskLifecycle

S = TaskState


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _error(code: ErrorCode, message: str, path: str | None = None) -> ErrorDetail:
    return ErrorDetail(code, message, path)


def _matches(expected: Any, observed: Any) -> bool:
    """``expected`` is contained in ``observed`` (ADR-021).

    Objects match when every expected key is observed with a matching value (extra observed keys
    are ignored); any other value must be canonically equal, so lists compare whole and in order.
    """
    if isinstance(expected, dict):
        return isinstance(observed, dict) and all(
            key in observed and _matches(value, observed[key]) for key, value in expected.items()
        )
    return canonical_json(expected) == canonical_json(observed)


@dataclass
class _Run:
    """Mutable state of one run, kept out of the public contracts."""

    run_id: str
    lifecycle: TaskLifecycle
    evidence: Evidence
    started: float
    task: Task | None = None
    data: dict[str, Any] = field(default_factory=dict)
    # errors returned to the caller (may include sanitized adapter messages)
    errors: list[ErrorDetail] = field(default_factory=list)
    # engine-generated errors persisted in evidence (no adapter text)
    evidence_errors: list[ErrorDetail] = field(default_factory=list)
    execution: ExecutionStatus = ExecutionStatus.NOT_EXECUTED
    verification: VerificationStatus = VerificationStatus.NOT_REQUIRED
    log_failed: bool = False

    def fail(self, error: ErrorDetail, *, evidence_message: str | None = None) -> None:
        self.errors.append(error)
        self.evidence_errors.append(
            error if evidence_message is None else _error(error.code, evidence_message, error.path)
        )


class Engine:
    def __init__(
        self,
        config: EffectiveConfig,
        registry: AdapterRegistry,
        approvals: ApprovalProvider,
        evidence_store: EvidenceStore,
        *,
        clock: Callable[[], datetime] = utc_now,
        monotonic: Callable[[], float] = time.monotonic,
        new_run_id: Callable[[], str] = lambda: uuid.uuid4().hex,
    ) -> None:
        self._config = config
        self._registry = registry
        self._approvals = approvals
        self._store = evidence_store
        self._policy = PolicyEngine(config)
        self._clock = clock
        self._monotonic = monotonic
        self._new_run_id = new_run_id

    # ------------------------------------------------------------------ public API

    def submit(self, document: Any) -> TaskResult:
        """Run one task document through the full lifecycle and return a normalized result.

        Never raises for problems with the task, the policy, the adapter, or evidence: they
        are reported in the result. Unexpected engine bugs become ``INTERNAL_ERROR``.
        """
        run = self._start_run()
        try:
            return self._execute(run, document)
        except Exception as exc:  # noqa: BLE001 - last-resort normalization
            return self._internal_error(run, exc)

    # ------------------------------------------------------------------ lifecycle steps

    def _start_run(self) -> _Run:
        run_id = self._new_run_id()
        evidence = Evidence(
            run_id=run_id,
            project_id=self._config.project_id,
            started_at=self._clock(),
            widened_operations=self._config.widened_operations,
        )
        run = _Run(run_id, TaskLifecycle(self._clock), evidence, self._monotonic())
        run.lifecycle.on_transition = lambda old, new: self._log(run, old, new)
        self._log(run, None, S.RECEIVED)
        return run

    def _execute(self, run: _Run, document: Any) -> TaskResult:
        run.lifecycle.transition(S.VALIDATING)
        parsed = parse_task(document)
        if not parsed.ok:
            for error in parsed.errors:
                run.fail(error)
            return self._finish(run, S.FAILED)

        task = parsed.value
        assert task is not None
        run.task = task
        run.lifecycle.operation = task.operation
        run.evidence.task_id = task.task_id
        run.evidence.task_fingerprint = task.fingerprint()
        run.evidence.operation = task.operation
        run.evidence.adapter = task.adapter
        run.evidence.resources = task.resources
        if (minor_of(task.contract_version) or 0) >= 1:
            run.evidence.trace = self._trace(task)

        run.lifecycle.transition(S.AUTHORIZING)
        try:
            adapter = self._registry.get(task.adapter)
        except AdapterNotFound:
            run.evidence.decision = AuthorizationDecision.DENIED
            run.fail(_error(ErrorCode.ADAPTER_NOT_FOUND, "no adapter registered with that id", "/adapter"))
            return self._finish(run, S.BLOCKED)

        decision = self._policy.evaluate(task, adapter.capabilities())
        run.evidence.requires_approval = decision.requires_approval
        if not decision.allowed:
            run.evidence.decision = AuthorizationDecision.DENIED
            for error in decision.errors:
                run.fail(error)
            return self._finish(run, S.BLOCKED)

        approval_id = None
        if decision.requires_approval:
            run.lifecycle.transition(S.AWAITING_APPROVAL)
            approval_id = self._check_approval(run, task)
            if approval_id is None:
                run.evidence.decision = AuthorizationDecision.DENIED
                return self._finish(run, S.BLOCKED)
            run.evidence.approval_id = approval_id
        run.evidence.decision = AuthorizationDecision.ALLOWED

        # Fail closed: nothing is dispatched unless the authorization is on record first.
        try:
            self._checkpoint(run)
        except EvidenceError as exc:
            run.fail(_error(ErrorCode.EVIDENCE_ERROR, f"evidence checkpoint failed: {exc}"))
            return self._finish(run, S.FAILED)

        return self._dispatch(run, task, adapter, approval_id)

    def _trace(self, task: Task) -> dict[str, Any]:
        """Value-free trace of a 1.1 task (ADR-021): references, classes and fingerprints only."""
        tools = self._config.tools
        catalog = tools.catalog if tools is not None else None
        expected = None
        if task.expected is not None:
            expected = hashlib.sha256(canonical_json(task.expected).encode("utf-8")).hexdigest()
        return {
            "workflow": {"id": task.workflow[0], "version": task.workflow[1]} if task.workflow else None,
            "tool_catalog": {"id": catalog.catalog_id, "version": catalog.version} if catalog else None,
            "tools": list(task.tools),
            "impact": impact_of(task, catalog),
            "comparison": "NOT_APPLICABLE",
            "expected_fingerprint": expected,
        }

    def _check_approval(self, run: _Run, task: Task) -> str | None:
        """Return the approval id if a valid, unused approval exists; record why otherwise."""
        approval = self._approvals.find(task.task_id)
        if approval is None:
            run.fail(
                _error(
                    ErrorCode.APPROVAL_REQUIRED,
                    f"{task.operation.value} requires an approval for this exact task",
                )
            )
            return None
        problem = check_approval(approval, task, self._clock())
        if problem is not None:
            run.fail(problem)
            return None
        try:
            first_use = self._approvals.consume(approval.approval_id)
        except EvidenceError as exc:
            run.fail(_error(ErrorCode.EVIDENCE_ERROR, f"approval use could not be recorded: {exc}"))
            return None
        if not first_use:
            run.fail(_error(ErrorCode.INVALID_APPROVAL, "approval rejected: it was already used"))
            return None
        return approval.approval_id

    def _dispatch(
        self, run: _Run, task: Task, adapter: AgentAdapter, approval_id: str | None
    ) -> TaskResult:
        timeout = self._config.timeout_seconds
        if task.constraints.timeout_seconds is not None:
            timeout = min(timeout, task.constraints.timeout_seconds)
        context = ExecutionContext(
            run_id=run.run_id,
            project_id=task.project_id,
            task_fingerprint=task.fingerprint(),
            operation=task.operation,
            timeout_seconds=timeout,
            approval_id=approval_id,
        )

        run.lifecycle.transition(S.DISPATCHED)
        dispatched_at = self._monotonic()
        try:
            raw = adapter.execute(task, context)
        except AdapterError as exc:
            run.execution = ExecutionStatus.FAILED
            run.fail(
                _error(exc.code, sanitize_message(exc.message)),
                evidence_message="adapter reported an error",
            )
            return self._finish(run, self._after_failure(task))
        except Exception as exc:  # noqa: BLE001 - adapter bugs must not crash the engine
            run.execution = ExecutionStatus.FAILED
            run.fail(
                _error(
                    ErrorCode.EXECUTION_FAILED,
                    f"adapter raised an unexpected {type(exc).__name__}",
                )
            )
            return self._finish(run, self._after_failure(task))

        if self._monotonic() - dispatched_at > timeout:
            # In-process adapters cannot be preempted; an overrun result is not trusted.
            run.execution = ExecutionStatus.FAILED
            run.fail(_error(ErrorCode.EXECUTION_TIMEOUT, f"adapter exceeded {timeout}s"))
            return self._finish(run, self._after_failure(task))

        run.lifecycle.transition(S.VALIDATING_RESULT)
        return self._finish(run, self._interpret(run, task, raw))

    def _interpret(self, run: _Run, task: Task, raw: Any) -> TaskState:
        """Validate the untrusted adapter response and derive the final state."""
        try:
            # Plain JSON only: also detaches the response from adapter-owned objects.
            raw = json.loads(json.dumps(raw, allow_nan=False))
        except (TypeError, ValueError):
            raw = None
        problems = check_document(raw, "adapter-response", ErrorCode.INVALID_RESULT)
        if not problems and (raw["task_id"] != task.task_id or raw["run_id"] != run.run_id):
            problems = [
                _error(ErrorCode.INVALID_RESULT, "response identifiers do not match the task run")
            ]
        if not problems and task.operation is Operation.VERIFY and "verified" not in raw:
            problems = [
                _error(ErrorCode.INVALID_RESULT, "VERIFY response must state 'verified'", "/verified")
            ]
        if (
            not problems
            and task.expected is not None
            and raw["outcome"] != AdapterOutcome.FAILED.value
            and "observed" not in raw
        ):
            problems = [
                _error(ErrorCode.INVALID_RESULT, "VERIFY with 'expected' must return 'observed'", "/observed")
            ]
        if problems:
            run.execution = ExecutionStatus.FAILED
            for problem in problems:
                run.fail(problem)
            return self._after_failure(task)

        outcome = AdapterOutcome(raw["outcome"])
        for error in raw["errors"]:
            run.fail(
                _error(ErrorCode(error["code"]), sanitize_message(error["message"])),
                evidence_message="adapter reported an error",
            )
        if outcome is AdapterOutcome.FAILED:
            run.execution = ExecutionStatus.FAILED
            if not raw["errors"]:
                run.fail(_error(ErrorCode.EXECUTION_FAILED, "adapter reported failure"))
            return self._after_failure(task)

        run.execution = ExecutionStatus.SUCCEEDED
        run.data = dict(raw["data"])
        mutating = task.operation.mutates_external_state

        if outcome is AdapterOutcome.NEEDS_REVIEW:
            if mutating or task.operation is Operation.VERIFY:
                run.verification = VerificationStatus.PENDING
            return S.REQUIRES_REVIEW
        if task.operation is Operation.VERIFY:
            matched = True
            if task.expected is not None:
                # The engine decides from what was re-read, not from the executor's claim.
                matched = _matches(task.expected, raw["observed"])
                if run.evidence.trace is not None:
                    run.evidence.trace["comparison"] = "MATCHED" if matched else "MISMATCHED"
            if raw["verified"] and matched:
                run.verification = VerificationStatus.VERIFIED
                return S.COMPLETED
            run.verification = VerificationStatus.FAILED
            if raw["verified"] and not matched:
                # The executor's claim is contradicted by what it re-read (ADR-021).
                run.fail(
                    _error(
                        ErrorCode.VERIFICATION_REQUIRED,
                        "the observed state does not match the expected state; review it, "
                        "nothing is retried",
                        "/observed",
                    )
                )
            return S.REQUIRES_REVIEW
        if mutating:
            # Technical success is not proof of the external effect.
            self._require_verification(run)
            return S.REQUIRES_REVIEW
        return S.COMPLETED

    def _after_failure(self, task: Task) -> TaskState:
        """A failed write may still have changed something: it needs review, never a retry."""
        return S.REQUIRES_REVIEW if task.operation.mutates_external_state else S.FAILED

    @staticmethod
    def _require_verification(run: _Run) -> None:
        run.verification = VerificationStatus.PENDING
        run.fail(
            _error(
                ErrorCode.VERIFICATION_REQUIRED,
                "effects are not verified; run a VERIFY task before treating this as done",
            )
        )

    # ------------------------------------------------------------------ evidence

    def _checkpoint(self, run: _Run) -> None:
        run.evidence.states = list(run.lifecycle.history)
        run.evidence.errors = list(run.evidence_errors)
        self._store.write_run(run.evidence)

    def _finish(self, run: _Run, final: TaskState) -> TaskResult:
        task = run.task
        if (
            final is S.REQUIRES_REVIEW
            and task is not None
            and task.operation.mutates_external_state
            and run.verification is VerificationStatus.NOT_REQUIRED
        ):
            self._require_verification(run)

        run.lifecycle.transition(S.RECORDING_EVIDENCE)
        finished_at = self._clock()
        duration_ms = max(0, int((self._monotonic() - run.started) * 1000))
        evidence_ref: str | None = None

        evidence = run.evidence
        evidence.finished_at = finished_at
        evidence.duration_ms = duration_ms
        evidence.result_status = final
        evidence.execution_status = run.execution
        evidence.verification_status = run.verification
        evidence.errors = list(run.evidence_errors)
        evidence.states = [*run.lifecycle.history, StateEntry(final, finished_at)]
        try:
            evidence_ref = self._store.write_run(evidence)
        except EvidenceError as exc:
            run.errors.append(_error(ErrorCode.EVIDENCE_ERROR, f"evidence not recorded: {exc}"))
            if run.lifecycle.dispatched:
                final = S.REQUIRES_REVIEW
            elif final is S.COMPLETED:
                final = S.FAILED

        run.lifecycle.transition(final)
        if run.log_failed:
            run.errors.append(_error(ErrorCode.EVIDENCE_ERROR, "structured event log incomplete"))
        return TaskResult(
            run_id=run.run_id,
            task_id=task.task_id if task else None,
            status=final,
            execution_status=run.execution,
            verification_status=run.verification,
            data=run.data,
            errors=tuple(run.errors),
            duration_ms=duration_ms,
            evidence_ref=evidence_ref,
        )

    def _log(self, run: _Run, old: TaskState | None, new: TaskState) -> None:
        event = {
            "ts": format_timestamp(self._clock()),
            "run_id": run.run_id,
            "project_id": self._config.project_id,
            "event": "transition",
            "from": old.value if old else None,
            "to": new.value,
        }
        try:
            self._store.append_event(self._config.project_id, event)
        except EvidenceError:
            run.log_failed = True

    def _internal_error(self, run: _Run, exc: Exception) -> TaskResult:
        dispatched = run.lifecycle.dispatched
        status = S.REQUIRES_REVIEW if dispatched else S.FAILED
        error = _error(ErrorCode.INTERNAL_ERROR, f"internal engine error ({type(exc).__name__})")
        run.errors.append(error)
        run.evidence.errors = [*run.evidence_errors, error]
        run.evidence.result_status = status
        run.evidence.execution_status = run.execution
        run.evidence.verification_status = run.verification
        run.evidence.finished_at = self._clock()
        run.evidence.states = list(run.lifecycle.history)
        evidence_ref = None
        try:
            evidence_ref = self._store.write_run(run.evidence)
        except Exception:  # noqa: BLE001 - best effort while already failing
            evidence_ref = None
        return TaskResult(
            run_id=run.run_id,
            task_id=run.task.task_id if run.task else None,
            status=status,
            execution_status=run.execution,
            verification_status=run.verification,
            data={},
            errors=tuple(run.errors),
            duration_ms=max(0, int((self._monotonic() - run.started) * 1000)),
            evidence_ref=evidence_ref,
        )
