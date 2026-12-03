"""Design Engineering Orchestrator.

Agent-agnostic engine that executes, validates, and records work delegated by an
orchestrating agent (Claude Code) to executor agents (e.g. Cursor CLI) through
JSON contracts.

Phase 1 status: contracts, configuration, policy, lifecycle, evidence, and the CLI are
implemented; the only adapter (``adapters.mock``) and the approvals are simulated.
``workflows`` and ``skills`` are still placeholders. See ROADMAP.md.
"""

__version__ = "0.1.0.dev0"

__all__ = ["__version__"]
