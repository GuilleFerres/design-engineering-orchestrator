"""Phase 0 smoke tests: the package is importable and its metadata is consistent."""

import importlib
import tomllib
from pathlib import Path

import pytest

import design_orchestrator

PROJECT_ROOT = Path(__file__).resolve().parents[2]

SUBPACKAGES = ["core", "adapters", "contracts", "workflows", "security", "skills"]


def test_package_is_importable() -> None:
    assert design_orchestrator.__name__ == "design_orchestrator"


def test_version_matches_pyproject() -> None:
    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert design_orchestrator.__version__ == pyproject["project"]["version"]


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_is_importable(name: str) -> None:
    module = importlib.import_module(f"design_orchestrator.{name}")
    assert module.__doc__, f"{name} must document its responsibility"


def test_runtime_dependencies_are_only_those_approved_by_adr() -> None:
    # Phase 0 asserted zero dependencies; ADR-007 approves jsonschema as the only one.
    pyproject = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["dependencies"] == ["jsonschema>=4.18,<5"]
