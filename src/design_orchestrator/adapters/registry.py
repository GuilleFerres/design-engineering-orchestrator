"""Registry of adapters. The core resolves adapters here and never imports concrete ones."""

from __future__ import annotations

from ..contracts.enums import ErrorCode
from ..contracts.schemas import validate
from .base import AgentAdapter


class AdapterNotFound(LookupError):
    pass


class AdapterRegistry:
    def __init__(self) -> None:
        self._adapters: dict[str, AgentAdapter] = {}

    def register(self, adapter: AgentAdapter) -> None:
        """Register ``adapter`` after checking its declared capabilities."""
        capabilities = adapter.capabilities()
        if capabilities.adapter_id != adapter.adapter_id:
            raise ValueError("capabilities.adapter_id must match adapter.adapter_id")
        errors = validate("agent-capabilities", capabilities.to_dict(), code=ErrorCode.INVALID_CONFIG)
        if errors:
            raise ValueError(f"invalid capabilities for {adapter.adapter_id}: {errors[0].message}")
        if adapter.adapter_id in self._adapters:
            raise ValueError(f"adapter {adapter.adapter_id} is already registered")
        self._adapters[adapter.adapter_id] = adapter

    def get(self, adapter_id: str) -> AgentAdapter:
        try:
            return self._adapters[adapter_id]
        except KeyError:
            raise AdapterNotFound(adapter_id) from None

    def ids(self) -> list[str]:
        return sorted(self._adapters)
