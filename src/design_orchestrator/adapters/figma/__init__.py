"""Figma executor integrations. Phase 4: simulated only (``figma-sim``), no real Figma access.

The real integration through Figma MCP is planned for phase 5, together with executor isolation
(ADR-022, ADR-014).
"""

from .simulated import ADAPTER_ID, FigmaSimAdapter, load_fixture

__all__ = ["ADAPTER_ID", "FigmaSimAdapter", "load_fixture"]
