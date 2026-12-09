"""Pytest fixtures. Helpers live in ``tests/helpers.py``."""

from pathlib import Path

import pytest
from helpers import Harness


@pytest.fixture
def harness(tmp_path: Path) -> Harness:
    return Harness(tmp_path)
