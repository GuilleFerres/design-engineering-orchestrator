"""Defense-in-depth scrubbing of free-text messages.

The primary protection is data minimization: evidence stores an allowlist of structured fields
and never objectives, parameters, or adapter data. These patterns only reduce the risk of
well-known secret formats leaking through messages; they cannot detect arbitrary secrets.
"""

from __future__ import annotations

import re

REDACTED = "[REDACTED]"
MAX_MESSAGE_LENGTH = 500

_PATTERNS = (
    # key=value / key: value pairs whose key names a credential
    re.compile(
        r"(?i)\b(api[_-]?key|access[_-]?token|auth[_-]?token|client[_-]?secret|secret|"
        r"password|passwd|pwd|token|private[_-]?key)\b(\s*[:=]\s*)(\"[^\"]*\"|'[^']*'|\S+)"
    ),
    re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S),
    # long opaque tokens (base64 / hex / url-safe) are treated as secrets
    re.compile(r"\b[A-Za-z0-9+/_-]{40,}={0,2}"),
)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def redact_text(text: str) -> str:
    """Replace well-known secret shapes in ``text`` with ``[REDACTED]``."""
    for index, pattern in enumerate(_PATTERNS):
        if index == 0:
            text = pattern.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", text)
        else:
            text = pattern.sub(REDACTED, text)
    return text


def sanitize_message(text: str, max_length: int = MAX_MESSAGE_LENGTH) -> str:
    """Untrusted message -> single-line, redacted, length-bounded text."""
    cleaned = _CONTROL.sub(" ", text).replace("\n", " ").replace("\r", " ")
    cleaned = redact_text(cleaned)
    if len(cleaned) > max_length:
        cleaned = cleaned[: max_length - 1] + "…"
    return cleaned
