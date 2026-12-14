import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core import config  # noqa: E402


@pytest.fixture
def cfg():
    return config.defaults()


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREGAP_DB", str(tmp_path / "test.db"))
    return tmp_path / "test.db"


@pytest.fixture
def cfg2(cfg):
    return copy.deepcopy(cfg)
