"""Shared fixtures for the One Slot, Two Projects spike tests (ADR-006)."""

import sys
from pathlib import Path

import pytest

_IMPLEMENTATION = Path(__file__).resolve().parents[3] / "implementation"
if str(_IMPLEMENTATION) not in sys.path:
    sys.path.insert(0, str(_IMPLEMENTATION))

from schema.db import connect, initialize  # noqa: E402
from spike.load_seed import build  # noqa: E402


@pytest.fixture
def conn(tmp_path):
    """A fresh on-disk programme database. The spike never uses :memory: (ADR-006 §6)."""
    connection = connect(str(tmp_path / "programme.db"))
    initialize(connection)
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def world(conn):
    """The seeded two-project workload: SEEK and SAGE with real evidence locators."""
    return build(conn)


@pytest.fixture
def ts():
    """A fixed evaluation clock for lease and exception arithmetic."""
    from datetime import datetime, timezone

    return datetime(2026, 12, 3, 12, 0, 0, tzinfo=timezone.utc)
