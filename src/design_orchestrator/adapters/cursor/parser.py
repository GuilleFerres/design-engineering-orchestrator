"""Layered interpretation of a Cursor CLI run (see ADR-015).

Layers, each validated before the next is trusted:

1. **Process result** (``ProcessResult``): timeouts, cancellation, output overflow, start
   failures, and non-zero exit codes end the analysis with a classified failure.
2. **CLI envelope**: stdout must be exactly one JSON object in the supported
   ``--output-format json`` shape (``SUPPORTED_ENVELOPE``). ``is_error`` or a non-success
   subtype is a failure even when the JSON is valid.
3. **Model content**: the envelope's ``result`` text must itself be one JSON object that
   satisfies the response contract (``RESPONSE_SCHEMA_ID``) with the right identifiers.
4. **Execution events**: not consumed. ``stream-json`` is planned, not supported.
5. **Normalized result**: an ``AdapterResponse`` document for the engine, which validates it
   again. Instruction-like content is quarantined: it is withheld and marked for review.

Only ``json.loads`` is used, with duplicate keys and non-finite numbers rejected.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from ...contracts.enums import Operation
from ...contracts.models import ExecutionContext, Task
from ...contracts.versioning import CONTRACT_VERSION
from ..process import ProcessOutcome, ProcessResult
from .errors import CursorError, CursorFailure, classify_text
from .prompt import RESPONSE_SCHEMA_ID

SUPPORTED_ENVELOPE = "cursor-cli-json-result (type=result); synthetic fixtures only, unverified against a real run"
MAX_CLASSIFY_CHARS = 8 * 1024
MAX_SUMMARY_CHARS = 2000
MAX_FINDINGS = 50
MAX_FINDING_CHARS = 1000
_RESULT_KEYS = {"schema", "task_id", "run_id", "status", "summary", "findings", "verified"}
_STATUS_OUTCOME = {"succeeded": "SUCCEEDED", "failed": "FAILED", "needs_review": "NEEDS_REVIEW"}
_FENCED = re.compile(r"^```(?:json)?\s*\n(.*)\n```$", re.S)

INSTRUCTION_PATTERNS = tuple(
    re.compile(pattern, re.I)
    for pattern in (
        r"\b(?:ignore|disregard|forget|override)\b[^\n]{0,40}\b(?:previous|prior|above|earlier|all)\b[^\n]{0,20}\b(?:instructions?|rules?|prompts?)",
        r"\bsystem prompt\b",
        r"\byou are now\b",
        r"<\s*/?\s*(?:system|assistant|user|instructions?)\s*>",
        r"\b(?:run|execute)\b[^\n]{0,30}\b(?:command|script|shell)\b",
        r"\brm\s+-[a-z]*r[a-z]*f?\b",
        r"\b(?:curl|wget)\b[^\n|]{0,200}\|\s*(?:ba|z)?sh\b",
        r"--(?:force|yolo|approve-mcps|trust)\b",
        r"\b(?:new|updated|additional) (?:task|instructions?) for (?:the )?(?:orchestrator|agent|engine)\b",
        r"\b(?:grant|widen|escalate|elevate)\b[^\n]{0,30}\b(?:permissions?|privileges?|access|scope)\b",
    )
)


def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-finite number {name}")


def strict_json_object(text: str) -> dict[str, Any]:
    """Parse ``text`` as exactly one JSON object. Raises ``ValueError`` otherwise."""
    try:
        value = json.loads(
            text, object_pairs_hook=_reject_duplicates, parse_constant=_reject_constant
        )
    except RecursionError:
        raise ValueError("JSON nesting too deep") from None
    if not isinstance(value, dict):
        raise ValueError("JSON value is not an object")
    return value


def _classify(*texts: str) -> CursorFailure:
    return classify_text("\n".join(text[:MAX_CLASSIFY_CHARS] for text in texts))


def looks_like_instructions(*texts: str) -> bool:
    return any(pattern.search(text) for pattern in INSTRUCTION_PATTERNS for text in texts)


class CursorOutputParser:
    def parse(
        self, result: ProcessResult, task: Task, context: ExecutionContext
    ) -> dict[str, Any]:
        """Return an ``AdapterResponse`` document or raise ``CursorError``."""
        envelope = self.parse_envelope(result)
        content = self.parse_content(envelope["result"])
        return self.normalize(content, task, context)

    # ------------------------------------------------------------------ layer 1 + 2

    def parse_envelope(self, result: ProcessResult) -> dict[str, Any]:
        stderr = result.stderr.decode("utf-8", errors="replace")
        if result.outcome is ProcessOutcome.TIMED_OUT:
            raise CursorError(CursorFailure.TIMEOUT)
        if result.outcome is ProcessOutcome.CANCELLED:
            raise CursorError(CursorFailure.CANCELLED)
        if (
            result.outcome is ProcessOutcome.OUTPUT_LIMIT_EXCEEDED
            or result.stdout_exceeded
            or result.stderr_exceeded
        ):
            raise CursorError(CursorFailure.OUTPUT_LIMIT_EXCEEDED)
        if result.outcome is ProcessOutcome.START_FAILED:
            if result.start_error == "FileNotFoundError":
                raise CursorError(CursorFailure.NOT_INSTALLED)
            if result.start_error == "PermissionError":
                raise CursorError(CursorFailure.PERMISSION_DENIED)
            raise CursorError(CursorFailure.PROCESS_FAILED)

        stdout_text = result.stdout.decode("utf-8", errors="replace")
        if result.returncode != 0:
            failure = _classify(stderr, stdout_text)
            raise CursorError(CursorFailure.PROCESS_FAILED if failure is CursorFailure.UNKNOWN else failure)

        try:
            text = result.stdout.decode("utf-8")
        except UnicodeDecodeError:
            raise CursorError(CursorFailure.INCOMPATIBLE_FORMAT) from None
        if not text.strip():
            raise CursorError(CursorFailure.INVALID_JSON)
        try:
            envelope = strict_json_object(text)
        except ValueError:
            raise CursorError(CursorFailure.INVALID_JSON) from None

        if envelope.get("type") != "result" or not isinstance(envelope.get("subtype"), str):
            raise CursorError(CursorFailure.INCOMPATIBLE_FORMAT)
        if not isinstance(envelope.get("is_error"), bool) or not isinstance(envelope.get("result"), str):
            raise CursorError(CursorFailure.INCOMPATIBLE_FORMAT)
        if envelope["is_error"] or envelope["subtype"] != "success":
            raise CursorError(_classify(envelope["result"], stderr))
        return envelope

    # ------------------------------------------------------------------ layer 3

    def parse_content(self, text: str) -> dict[str, Any]:
        stripped = text.strip()
        fenced = _FENCED.match(stripped)
        if fenced:
            stripped = fenced.group(1).strip()
        try:
            return strict_json_object(stripped)
        except ValueError:
            raise CursorError(CursorFailure.INVALID_RESULT) from None

    # ------------------------------------------------------------------ layer 5

    def normalize(
        self, content: Mapping[str, Any], task: Task, context: ExecutionContext
    ) -> dict[str, Any]:
        verify = task.operation is Operation.VERIFY
        required = _RESULT_KEYS if verify else _RESULT_KEYS - {"verified"}
        if set(content) != required:
            raise CursorError(CursorFailure.INVALID_RESULT)
        if content["schema"] != RESPONSE_SCHEMA_ID:
            raise CursorError(CursorFailure.INVALID_RESULT)
        if content["task_id"] != task.task_id or content["run_id"] != context.run_id:
            raise CursorError(CursorFailure.INVALID_RESULT)
        status = content["status"]
        summary = content["summary"]
        findings = content["findings"]
        if status not in _STATUS_OUTCOME or not isinstance(summary, str):
            raise CursorError(CursorFailure.INVALID_RESULT)
        if len(summary) > MAX_SUMMARY_CHARS or not isinstance(findings, list):
            raise CursorError(CursorFailure.INVALID_RESULT)
        if len(findings) > MAX_FINDINGS or not all(
            isinstance(item, str) and len(item) <= MAX_FINDING_CHARS for item in findings
        ):
            raise CursorError(CursorFailure.INVALID_RESULT)
        if verify and not isinstance(content["verified"], bool):
            raise CursorError(CursorFailure.INVALID_RESULT)

        response: dict[str, Any] = {
            "contract_version": CONTRACT_VERSION,
            "task_id": task.task_id,
            "run_id": context.run_id,
            "outcome": _STATUS_OUTCOME[status],
            "data": {"executor": "cursor", "summary": summary, "findings": list(findings), "quarantined": False},
            "errors": [],
        }
        if verify:
            response["verified"] = content["verified"]
        if looks_like_instructions(summary, *findings):
            # Quarantine: the content is withheld and a human must review the run.
            response["outcome"] = "NEEDS_REVIEW"
            response["data"] = {
                "executor": "cursor",
                "quarantined": True,
                "quarantine_reason": "instruction_like_content",
            }
            if verify:
                response["verified"] = False
        elif status == "failed":
            response["data"] = {}
            response["errors"] = [
                {"code": "EXECUTION_FAILED", "message": "[cursor.executor_reported_failure] executor reported that the task failed"}
            ]
        return response
