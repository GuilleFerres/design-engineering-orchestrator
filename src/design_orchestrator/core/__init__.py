"""Execution engine core.

``engine.Engine`` coordinates validation, authorization, approvals, dispatch, result
validation, lifecycle, and evidence. ``config`` loads configuration layers, ``lifecycle`` holds
the task state machine, and ``evidence`` persists allowlisted evidence and JSONL logs.
The core never imports concrete adapters and never calls AI models.
"""
