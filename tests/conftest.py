from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def dicts():
    from lsxy_capture.dictionaries import DictionarySet

    return DictionarySet(ROOT / "data" / "dictionaries")


@pytest.fixture(scope="session")
def fixture_dir() -> Path:
    return FIXTURES
