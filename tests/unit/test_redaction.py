"""Defense-in-depth secret scrubbing for free-text messages."""

import pytest

from design_orchestrator.security.redaction import MAX_MESSAGE_LENGTH, redact_text, sanitize_message


@pytest.mark.parametrize(
    "secret_text, secret",
    [
        ("api_key=abc123def456", "abc123def456"),
        ("password: 'hunter2hunter2'", "hunter2hunter2"),
        ("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig", "eyJhbGciOiJIUzI1NiJ9"),
        ("key sk-abcdefghijklmnopqrstuvwx", "sk-abcdefghijklmnopqrstuvwx"),
        ("token ghp_abcdefghijklmnopqrstuvwxyz0123", "ghp_abcdefghijklmnopqrstuvwxyz0123"),
        ("aws AKIAABCDEFGHIJKLMNOP", "AKIAABCDEFGHIJKLMNOP"),
        ("blob " + "A" * 48, "A" * 48),
    ],
)
def test_known_secret_shapes_are_redacted(secret_text, secret):
    assert secret not in redact_text(secret_text)
    assert "[REDACTED]" in redact_text(secret_text)


def test_ordinary_text_is_preserved():
    assert redact_text("simulated execution error on doc-1") == "simulated execution error on doc-1"


def test_sanitize_flattens_and_bounds_untrusted_messages():
    text = sanitize_message("line1\nline2\x00" + "x" * 2000)
    assert "\n" not in text and "\x00" not in text
    assert len(text) <= MAX_MESSAGE_LENGTH
