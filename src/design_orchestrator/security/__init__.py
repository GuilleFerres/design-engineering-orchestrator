"""Security policy: deny-by-default authorization, approvals, and secret minimization.

Enforcement lives in code, never in prompts. The policy is not a sandbox; executor isolation
is planned for phase 5 (see SECURITY.md).
"""

from .approvals import ApprovalProvider, InMemoryApprovalProvider, check_approval
from .policy import PolicyDecision, PolicyEngine
from .redaction import redact_text, sanitize_message

__all__ = [
    "ApprovalProvider",
    "InMemoryApprovalProvider",
    "PolicyDecision",
    "PolicyEngine",
    "check_approval",
    "redact_text",
    "sanitize_message",
]
