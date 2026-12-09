"""Simulated Figma executor backed by a local JSON fixture (ADR-022).

No network, no processes, no real Figma file. It runs the operative tools of the ``figma-mcp``
catalog on an in-memory document; with ``from_file`` the document is a local file that writes
update in place, so separate CLI invocations see each other's changes.

It only uses tools the task names and refuses any tool it does not know: the simulated stand-in
for the tool restriction a real executor must enforce in phase 5. ``faults`` inject failures for
tests: ``lost_write`` makes writes report success without changing anything.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ...contracts.enums import ErrorCode, Operation
from ...contracts.models import AgentCapabilities, ExecutionContext, Resource, Task
from ..base import AdapterError

ADAPTER_ID = "figma-sim"
RESOURCE_TYPES = ("figma_file", "figma_node", "figma_variable")
FAULTS = frozenset({"lost_write"})
_SCALAR = (str, int, float, bool)


def _fail(message: str) -> AdapterError:
    return AdapterError(ErrorCode.EXECUTION_FAILED, message)


def load_fixture(path: Path) -> dict[str, Any]:
    """Read and check a fixture file. Raises ``ValueError`` if it is not a valid fixture."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read the Figma fixture: {exc}") from None
    check_fixture(document)
    return document


def check_fixture(document: Any) -> None:
    files = document.get("files") if isinstance(document, dict) else None
    if not isinstance(files, dict) or not files:
        raise ValueError("fixture must have a non-empty 'files' object")
    for key, file_ in files.items():
        if not isinstance(file_, dict) or not isinstance(file_.get("name", ""), str):
            raise ValueError(f"fixture file {key} must be an object")
        for section in ("nodes", "variables"):
            entries = file_.get(section, {})
            if not isinstance(entries, dict) or not all(isinstance(v, dict) for v in entries.values()):
                raise ValueError(f"fixture file {key}: '{section}' must map ids to objects")


class FigmaSimAdapter:
    # tool -> (operation class, resource type). Mirrors the authorizable tools of the catalog.
    TOOLS: Mapping[str, tuple[Operation, str]] = {
        "get_file": (Operation.READ, "figma_file"),
        "get_node": (Operation.READ, "figma_node"),
        "get_variable": (Operation.READ, "figma_variable"),
        "set_text": (Operation.WRITE, "figma_node"),
        "set_variable_value": (Operation.WRITE, "figma_variable"),
    }

    def __init__(
        self,
        fixture: Mapping[str, Any],
        *,
        state_path: Path | None = None,
        faults: Iterable[str] = (),
    ) -> None:
        check_fixture(fixture)
        unknown = set(faults) - FAULTS
        if unknown:
            raise ValueError(f"unknown fault: {sorted(unknown)[0]}")
        self._document = copy.deepcopy(dict(fixture))
        self._state_path = state_path
        self._faults = frozenset(faults)
        self._capabilities = AgentCapabilities(
            adapter_id=ADAPTER_ID,
            operations=frozenset({Operation.READ, Operation.WRITE, Operation.VERIFY}),
            resource_types=frozenset(RESOURCE_TYPES),
        )
        self.calls: list[tuple[str, str]] = []

    @classmethod
    def from_file(cls, path: Path, *, faults: Iterable[str] = ()) -> FigmaSimAdapter:
        """Use the fixture file at ``path`` as the simulated file; writes update it in place."""
        return cls(load_fixture(path), state_path=Path(path), faults=faults)

    @property
    def adapter_id(self) -> str:
        return ADAPTER_ID

    def capabilities(self) -> AgentCapabilities:
        return self._capabilities

    # ------------------------------------------------------------------ execution

    def execute(self, task: Task, context: ExecutionContext) -> Mapping[str, Any]:
        self.calls.append((task.task_id, context.run_id))
        if self._state_path is not None:
            self._document = load_fixture(self._state_path)
        if not task.tools:
            raise _fail("the simulated executor needs the task to name its tools")
        for tool in task.tools:
            if tool not in self.TOOLS:
                raise _fail(f"tool {tool} is not available in the simulated executor")
            if self.TOOLS[tool][0] is Operation.WRITE and task.operation is not Operation.WRITE:
                raise _fail(f"tool {tool} can be used only in WRITE tasks")

        response: dict[str, Any] = {
            "contract_version": "1.1",
            "task_id": task.task_id,
            "run_id": context.run_id,
            "outcome": "SUCCEEDED",
            "errors": [],
        }
        if task.operation is Operation.WRITE:
            changed = [self._write(task, resource) for resource in task.resources]
            if self._state_path is not None and "lost_write" not in self._faults:
                self._save()
            response["data"] = {"simulated": True, "changed": changed}
            return response

        views = {_key(r): self._read(task, r) for r in task.resources}
        response["data"] = {"resources": views}
        if task.operation is Operation.VERIFY:
            # The executor's own claim. The engine compares "observed" with what it expected.
            response["verified"] = True
            response["observed"] = copy.deepcopy(views)
        return response

    def _tool_for(self, task: Task, resource: Resource, operation: Operation) -> str:
        for tool in task.tools:
            if self.TOOLS[tool] == (operation, resource.type):
                return tool
        raise _fail(f"no named tool can {operation.value} {resource.type}")

    def _read(self, task: Task, resource: Resource) -> dict[str, Any]:
        self._tool_for(task, resource, Operation.READ)
        file_key, item = self._locate(resource)
        file_ = self._document["files"][file_key]
        if resource.type == "figma_file":
            return {
                "name": file_.get("name", ""),
                "nodes": sorted(file_.get("nodes", {})),
                "variables": sorted(file_.get("variables", {})),
            }
        return copy.deepcopy(item)

    def _write(self, task: Task, resource: Resource) -> str:
        tool = self._tool_for(task, resource, Operation.WRITE)
        _, item = self._locate(resource)
        if tool == "set_text":
            value = task.parameters.get("text")
            if not isinstance(value, str):
                raise _fail("set_text needs the string parameter 'text'")
            if item.get("type") != "TEXT":
                raise _fail(f"{resource.id} is not a TEXT node")
            field = "characters"
        else:
            value = task.parameters.get("value")
            if not isinstance(value, _SCALAR):
                raise _fail("set_variable_value needs a scalar parameter 'value'")
            field = "value"
        if "lost_write" not in self._faults:
            item[field] = value
        return _key(resource)

    def _locate(self, resource: Resource) -> tuple[str, dict[str, Any]]:
        file_key, _, local_id = resource.id.partition("/")
        file_ = self._document["files"].get(file_key)
        if file_ is None:
            raise _fail(f"file {file_key} not found in the fixture")
        if resource.type == "figma_file":
            return file_key, file_
        section = "nodes" if resource.type == "figma_node" else "variables"
        item = file_.get(section, {}).get(local_id)
        if item is None:
            raise _fail(f"{resource.type} {resource.id} not found in the fixture")
        return file_key, item

    def _save(self) -> None:
        assert self._state_path is not None
        directory = self._state_path.parent
        fd, tmp = tempfile.mkstemp(dir=directory, prefix=".figma-sim-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(self._document, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
            os.replace(tmp, self._state_path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


def _key(resource: Resource) -> str:
    return f"{resource.type}:{resource.id}"
