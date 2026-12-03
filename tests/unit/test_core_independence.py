"""The core must not depend on concrete adapters, specific tools, or network access."""

import ast
from pathlib import Path

import design_orchestrator

PACKAGE = Path(design_orchestrator.__file__).parent
AGNOSTIC_DIRS = ["core", "contracts", "security"]
FORBIDDEN_NETWORK = {"socket", "subprocess", "urllib", "http", "requests", "httpx", "asyncio"}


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
        for module in imported_modules(path):
            assert module.split(".")[0] not in FORBIDDEN_NETWORK, f"{path}: {module}"
