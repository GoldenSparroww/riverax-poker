import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def client_script() -> Path:
    path = ROOT / "app" / "client" / "main.py"
    assert path.exists(), f"{path} not found"
    return path


@pytest.fixture(scope="session")
def python() -> str:
    return sys.executable
