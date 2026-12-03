"""Security policy enforcement (minimal deny-by-default in Phase 1, hardened in Phase 5).

Will enforce separated read / write / verify permissions, deny external writes and
destructive operations by default, require explicit approval, and redact secrets
from logs and evidence. Enforcement lives in code, never only in prompts.

Status: placeholder boundary only; no policy implemented.
"""
