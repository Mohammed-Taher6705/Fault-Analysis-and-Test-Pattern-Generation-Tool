from pathlib import Path

import pytest

from tests import c17_golden


@pytest.fixture
def c17_golden_values():
    """The golden c17 numbers (see tests/c17_golden.py)."""
    return c17_golden


@pytest.fixture
def c17_path(tmp_path: Path) -> Path:
    """The spec's c17 netlist written to a temporary .bench file."""
    path = tmp_path / "c17.bench"
    path.write_text(c17_golden.C17_BENCH)
    return path
