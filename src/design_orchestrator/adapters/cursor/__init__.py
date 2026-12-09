"""Cursor CLI adapter (phase 2). Validated only with simulations and local test processes.

Real execution is blocked at the composition root (the CLI registers it with
``BlockedProcessRunner``) until isolation controls exist (see SECURITY.md and ADR-014).
"""

from .adapter import ADAPTER_ID, BlockedProcessRunner, CursorAdapter, build_command
from .config import CursorConfig, CursorConfigError, load_cursor_config, parse_cursor_config
from .errors import CursorError, CursorFailure
from .parser import CursorOutputParser

__all__ = [
    "ADAPTER_ID",
    "BlockedProcessRunner",
    "CursorAdapter",
    "CursorConfig",
    "CursorConfigError",
    "CursorError",
    "CursorFailure",
    "CursorOutputParser",
    "build_command",
    "load_cursor_config",
    "parse_cursor_config",
]
