import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from generate_dataset import generate  # noqa: E402
from memory import MemoryStore  # noqa: E402
from semantic_layer import SemanticLayer  # noqa: E402


@pytest.fixture(scope="session")
def lab_db(tmp_path_factory):
    db = tmp_path_factory.mktemp("data") / "lab.db"
    counts = generate(db, seed=42, scale=0.5)
    assert counts["test_runs"] > 100
    return db


@pytest.fixture(scope="session")
def layer(lab_db):
    return SemanticLayer(lab_db)


@pytest.fixture()
def store(tmp_path):
    return MemoryStore(tmp_path / "memory.db")
