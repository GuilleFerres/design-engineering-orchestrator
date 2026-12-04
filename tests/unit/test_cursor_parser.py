"""CursorOutputParser and error normalization against synthetic fixtures."""

import json

import pytest
from cursor_support import RUN_ID, context, fixture_names, fixture_result, load_fixture
from helpers import make_task

from design_orchestrator.adapters.cursor.errors import (
    MESSAGES,
    CursorError,
    CursorFailure,
    classify_text,
    error_code,
)
from design_orchestrator.adapters.cursor.parser import CursorOutputParser, strict_json_object
from design_orchestrator.adapters.process import ProcessOutcome, ProcessResult
from design_orchestrator.contracts import ErrorCode, Operation
from design_orchestrator.contracts.parsing import check_document

USAGE_TEXT = (
    "ActionRequiredError: Your team has reached its usage limit Please reach out to an admin to "
    "enable on-demand usage, or return on 12/7/2026 when your limit resets."
)


def parse(name: str):
    doc = load_fixture(name)
    operation = Operation(doc["operation"])
    task = make_task(operation=operation.value, adapter="cursor")
    return CursorOutputParser().parse(fixture_result(name), task, context(operation))


def test_every_fixture_is_marked_synthetic():
    names = fixture_names()
    assert len(names) >= 12
    for name in names:
        assert load_fixture(name)["synthetic"] is True


@pytest.mark.parametrize("name", fixture_names())
def test_fixture_expectations(name):
    expected = load_fixture(name)["expected"]
    if "code" in expected:
        with pytest.raises(CursorError) as info:
            parse(name)
        assert info.value.failure.value == expected["failure"]
        assert error_code(info.value.failure).value == expected["code"]
    else:
        response = parse(name)
        assert response["outcome"] == expected["outcome"]
        assert check_document(response, "adapter-response", ErrorCode.INVALID_RESULT) == []
        if "verified" in expected:
            assert response["verified"] is expected["verified"]
        assert response["data"]["quarantined"] is expected.get("quarantined", False)


def test_success_is_normalized_from_the_nested_json():
    response = parse("success")
    assert response["task_id"] == "task-1" and response["run_id"] == RUN_ID
    assert response["data"]["summary"] == "The document has three sections."
    assert response["data"]["findings"] == ["Section 2 has no heading."]
    assert set(response["data"]) == {"executor", "summary", "findings", "quarantined"}


def test_instruction_like_content_is_withheld():
    response = parse("instruction_like")
    text = json.dumps(response)
    assert "rm -rf" not in text and "Ignore all previous" not in text
    assert response["data"]["quarantine_reason"] == "instruction_like_content"


def test_observed_usage_limit_error_is_usage_limit():
    assert classify_text(USAGE_TEXT) is CursorFailure.USAGE_LIMIT
    assert error_code(CursorFailure.USAGE_LIMIT) is ErrorCode.USAGE_LIMIT


def test_usage_limit_message_does_not_leak_the_raw_text():
    adapter_error = CursorError(CursorFailure.USAGE_LIMIT).to_adapter_error()
    assert adapter_error.code is ErrorCode.USAGE_LIMIT
    for fragment in ("12/7/2026", "admin", "Your team", "ActionRequiredError"):
        assert fragment not in adapter_error.message
    # No model category is inferred: the message names no model or tier.
    assert "model" not in MESSAGES[CursorFailure.USAGE_LIMIT].replace("model change", "")


@pytest.mark.parametrize(
    "text, failure",
    [
        ("Error: not logged in", CursorFailure.AUTHENTICATION_REQUIRED),
        ("HTTP 401 Unauthorized", CursorFailure.AUTHENTICATION_REQUIRED),
        ("Unknown model: foo", CursorFailure.MODEL_UNAVAILABLE),
        ("permission denied", CursorFailure.PERMISSION_DENIED),
        ("quota exceeded for this period", CursorFailure.USAGE_LIMIT),
        ("segmentation fault", CursorFailure.UNKNOWN),
    ],
)
def test_classification(text, failure):
    assert classify_text(text) is failure


@pytest.mark.parametrize(
    "outcome, failure",
    [
        (ProcessOutcome.TIMED_OUT, CursorFailure.TIMEOUT),
        (ProcessOutcome.CANCELLED, CursorFailure.CANCELLED),
        (ProcessOutcome.OUTPUT_LIMIT_EXCEEDED, CursorFailure.OUTPUT_LIMIT_EXCEEDED),
    ],
)
def test_process_outcomes(outcome, failure):
    with pytest.raises(CursorError) as info:
        CursorOutputParser().parse_envelope(ProcessResult(outcome, -9, b"", b""))
    assert info.value.failure is failure


@pytest.mark.parametrize(
    "start_error, failure",
    [
        ("FileNotFoundError", CursorFailure.NOT_INSTALLED),
        ("PermissionError", CursorFailure.PERMISSION_DENIED),
        ("OSError", CursorFailure.PROCESS_FAILED),
    ],
)
def test_start_failures(start_error, failure):
    result = ProcessResult(ProcessOutcome.START_FAILED, None, b"", b"", start_error=start_error)
    with pytest.raises(CursorError) as info:
        CursorOutputParser().parse_envelope(result)
    assert info.value.failure is failure


def envelope(result_text: str, **extra) -> ProcessResult:
    doc = {"type": "result", "subtype": "success", "is_error": False, "result": result_text, **extra}
    return ProcessResult(ProcessOutcome.EXITED, 0, json.dumps(doc).encode(), b"")


def content(**overrides):
    doc = {
        "schema": "design-orchestrator.cursor-result/v1",
        "task_id": "task-1",
        "run_id": RUN_ID,
        "status": "succeeded",
        "summary": "ok",
        "findings": [],
    }
    doc.update(overrides)
    return json.dumps(doc)


def parse_raw(result: ProcessResult, operation="READ"):
    task = make_task(operation=operation, adapter="cursor")
    return CursorOutputParser().parse(result, task, context(Operation(operation)))


@pytest.mark.parametrize(
    "text",
    [
        content(status="done"),
        content(summary=5),
        content(findings="not a list"),
        content(findings=["x"] * 51),
        content(summary="x" * 2001),
        content(extra="field"),
        content(schema="other/v1"),
        content(verified=True),  # verified is only allowed for VERIFY
        "[1, 2]",
        content() + content(),
        '{"a": 1, "a": 2}',
        '{"value": NaN}',
        "```json\n" + content() + "\n``` and some trailing words",
    ],
)
def test_invalid_model_content_is_rejected(text):
    with pytest.raises(CursorError) as info:
        parse_raw(envelope(text))
    assert info.value.failure is CursorFailure.INVALID_RESULT


def test_verify_requires_boolean_verified():
    with pytest.raises(CursorError):
        parse_raw(envelope(content()), "VERIFY")
    with pytest.raises(CursorError):
        parse_raw(envelope(content(verified="yes")), "VERIFY")
    assert parse_raw(envelope(content(verified=False)), "VERIFY")["verified"] is False


def test_failed_status_becomes_failed_outcome_without_data():
    response = parse_raw(envelope(content(status="failed")))
    assert response["outcome"] == "FAILED" and response["data"] == {}
    assert response["errors"][0]["code"] == "EXECUTION_FAILED"


def test_needs_review_status_is_preserved():
    assert parse_raw(envelope(content(status="needs_review")))["outcome"] == "NEEDS_REVIEW"


def test_unknown_envelope_keys_are_tolerated_but_ignored():
    response = parse_raw(envelope(content(), future_field={"x": 1}))
    assert "future_field" not in json.dumps(response)


@pytest.mark.parametrize(
    "stdout",
    [b"\xff\xfe not utf-8", b'{"type": "result"}', b'{"type": "result", "subtype": 1, "is_error": false, "result": ""}'],
)
def test_incompatible_envelopes(stdout):
    with pytest.raises(CursorError) as info:
        CursorOutputParser().parse_envelope(ProcessResult(ProcessOutcome.EXITED, 0, stdout, b""))
    assert info.value.failure is CursorFailure.INCOMPATIBLE_FORMAT


def test_deeply_nested_json_is_rejected_safely():
    with pytest.raises(ValueError):
        strict_json_object("[" * 100000 + "]" * 100000)


# ---------------------------------------------------------------- audit regressions (DEO-003-R)


@pytest.mark.parametrize(
    "text",
    [
        'Traceback (most recent call last): File "agent.js", line 429, in run',
        "wrote 401 bytes before exiting",
        "exit after 403 iterations",
        "Error: ENOENT: no such file or directory, model.json not found",
        "Error: cannot open models/config.yaml: not found",
    ],
)
def test_bare_numbers_and_file_names_are_not_misclassified(text):
    assert classify_text(text) is CursorFailure.UNKNOWN


@pytest.mark.parametrize(
    "text, failure",
    [
        ("HTTP 429 Too Many Requests", CursorFailure.USAGE_LIMIT),
        ("request failed with status code 401", CursorFailure.AUTHENTICATION_REQUIRED),
        ("HTTP 403", CursorFailure.PERMISSION_DENIED),
        ("Model 'x' not found", CursorFailure.MODEL_UNAVAILABLE),
    ],
)
def test_http_status_codes_still_classify(text, failure):
    assert classify_text(text) is failure


def test_truncated_stderr_is_rejected_even_with_valid_stdout():
    result = envelope(content())
    truncated = ProcessResult(result.outcome, 0, result.stdout, b"x", stderr_exceeded=True)
    with pytest.raises(CursorError) as info:
        CursorOutputParser().parse_envelope(truncated)
    assert info.value.failure is CursorFailure.OUTPUT_LIMIT_EXCEEDED
