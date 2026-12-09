"""The core must not depend on concrete adapters, specific tools, or network access."""

import ast
from pathlib import Path

import design_orchestrator

PACKAGE = Path(design_orchestrator.__file__).parent
AGNOSTIC_DIRS = ["core", "contracts", "security", "orchestration"]
FORBIDDEN_NETWORK = {"socket", "subprocess", "urllib", "http", "requests", "httpx", "asyncio"}
# The single module allowed to start processes (ADR-013). Network modules stay forbidden everywhere.
PROCESS_MODULE = PACKAGE / "adapters" / "process.py"


def python_files(*dirs):
    for name in dirs:
        yield from (PACKAGE / name).rglob("*.py")


def imported_modules(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield ("." * node.level) + (node.module or "")


def test_core_imports_only_the_adapter_interface_and_registry():
    for path in python_files(*AGNOSTIC_DIRS):
        for module in imported_modules(path):
            if "adapters" in module:
                assert module.endswith(("adapters.base", "adapters.registry")), f"{path}: {module}"


def test_agnostic_modules_do_not_mention_specific_agents_or_tools():
    for path in python_files(*AGNOSTIC_DIRS):
        text = path.read_text(encoding="utf-8").lower()
        for name in ("cursor", "figma", "claude", "mock"):
            assert name not in text, f"{path} mentions {name}"


def test_package_imports_no_network_or_process_modules():
    for path in PACKAGE.rglob("*.py"):
        forbidden = FORBIDDEN_NETWORK - {"subprocess"} if path == PROCESS_MODULE else FORBIDDEN_NETWORK
        for module in imported_modules(path):
            assert module.split(".")[0] not in forbidden, f"{path}: {module}"


def test_only_the_process_module_may_start_processes():
    for path in PACKAGE.rglob("*.py"):
        if path == PROCESS_MODULE:
            continue
        text = path.read_text(encoding="utf-8")
        for needle in ("os.system", "os.popen", "os.exec", "os.spawn", "Popen("):
            assert needle not in text, f"{path} uses {needle}"


def test_process_module_never_uses_a_shell():
    tree = ast.parse(PROCESS_MODULE.read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and getattr(node.func, "attr", None) in {"Popen", "run", "call", "check_output"}
        and getattr(node.func, "value", None) is not None and getattr(node.func.value, "id", None) == "subprocess"
    ]
    assert len(calls) == 1
    shell = [kw for kw in calls[0].keywords if kw.arg == "shell"]
    assert len(shell) == 1 and isinstance(shell[0].value, ast.Constant) and shell[0].value.value is False


def test_core_does_not_import_the_process_runner():
    for path in python_files(*AGNOSTIC_DIRS):
        for module in imported_modules(path):
            assert not module.endswith("process"), f"{path}: {module}"
