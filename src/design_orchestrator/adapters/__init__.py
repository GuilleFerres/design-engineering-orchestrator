"""Executor adapters.

``base`` defines the provider-independent ``AgentAdapter`` interface and ``registry`` the
``AdapterRegistry``. ``mock`` is a simulated adapter; ``cursor`` delegates to Cursor CLI through
``process.ProcessRunner`` (real execution is blocked in phase 2). The core imports only ``base``
and ``registry``.
"""
