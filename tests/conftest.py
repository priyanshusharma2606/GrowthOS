"""Shared fixtures. Tests never touch the app database: they build their own in a temp folder."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["GROWTHOS_OFFLINE"] = "1"  # tests never call Wikipedia; test_webdata feeds recorded wikitext instead

from growthos import db, seed  # noqa: E402


@pytest.fixture(scope="session")
def db_path(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("gdb") / "growthos_test.db"
    seed.write_database(p)
    return p


@pytest.fixture()
def conn(db_path):
    c = db.connect(db_path)
    yield c
    c.close()


@pytest.fixture()
def mutable_db(tmp_path, db_path):
    """A private copy that a test may modify."""
    import shutil
    p = tmp_path / "copy.db"
    shutil.copy(db_path, p)
    c = db.connect(p)
    yield c
    c.close()
