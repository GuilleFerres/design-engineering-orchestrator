"""Design Engineering Orchestrator.

Agent-agnostic engine that executes, validates, and records work delegated by an
orchestrating agent (Claude Code) to executor agents (e.g. Cursor CLI) through
JSON contracts.

Phase 0 (foundation) status: this package only defines its structure. No runtime
behavior exists yet. See ROADMAP.md for what each subpackage will contain and when.
"""

__version__ = "0.1.0.dev0"

__all__ = ["__version__"]
