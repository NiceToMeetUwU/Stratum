"""Shared pytest fixtures.

The environment is configured at import time, BEFORE the app is imported, so
tests always run against a throwaway SQLite file (never backend/stratum.db).

Fixtures:
  client  - session-wide TestClient (lifespan runs: migrate + seed)
  auth    - auth("u_an") -> {"Authorization": "Bearer ..."}
  db      - a raw sqlite3 connection to the test DB (for direct inserts)
"""
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_TMP_DIR = tempfile.mkdtemp(prefix="stratum-test-")
os.environ["STRATUM_DB_PATH"] = os.path.join(_TMP_DIR, "test.db")
os.environ["STRATUM_DEMO_AUTOREPLY"] = "0"
os.environ["STRATUM_RESET_DB"] = "0"

from fastapi.testclient import TestClient  # noqa: E402

from backend.app.core.db import get_conn  # noqa: E402
from backend.app.main import create_app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(create_app()) as c:  # context manager -> lifespan startup runs
        yield c
    shutil.rmtree(_TMP_DIR, ignore_errors=True)


@pytest.fixture(scope="session")
def auth(client):
    tokens = {}

    def _auth(user_id: str) -> dict:
        if user_id not in tokens:
            res = client.post("/api/v1/auth/demo-login", json={"user_id": user_id})
            assert res.status_code == 200, res.text
            tokens[user_id] = res.json()["token"]
        return {"Authorization": f"Bearer {tokens[user_id]}"}

    return _auth


@pytest.fixture
def db(client):
    conn = get_conn()
    try:
        yield conn
    finally:
        conn.close()
