"""Test setup: a fresh SQLite database and one real uvicorn server on a free port for the whole run.

REST, MCP and Genie tests all talk to that live server over HTTP, exactly like real clients do.
"""

from __future__ import annotations

import os
import socket
import tempfile
import threading
import time
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="twiggy-tests-"))


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT = _free_port()
BASE = f"http://127.0.0.1:{PORT}"

# Must be set before any app module is imported (settings are read at import time).
# TEST_DATABASE_URL runs the suite on a real Postgres (e.g. Supabase, in a separate schema); default: a temp SQLite.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["MCP_INTERNAL_URL"] = f"{BASE}/mcp"
os.environ["PUBLIC_BASE_URL"] = BASE
os.environ["EVAL_TOKEN_RATE_PER_MINUTE"] = "100000"
os.environ["GROQ_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["GRADIUM_API_KEY"] = ""

import httpx  # noqa: E402
import pytest  # noqa: E402
import uvicorn  # noqa: E402

from app.main import app  # noqa: E402

_server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
_thread = threading.Thread(target=_server.run, daemon=True)
_thread.start()
for _ in range(100):
    try:
        if httpx.get(f"{BASE}/health", timeout=1).status_code == 200:
            break
    except httpx.HTTPError:
        time.sleep(0.1)


@pytest.fixture(scope="session")
def base_url() -> str:
    return BASE


@pytest.fixture()
def api():
    with httpx.Client(base_url=BASE, timeout=30) as c:
        yield c


def make_user(api: httpx.Client, **profile) -> dict:
    """Create an eval user through the required contract and return auth headers."""
    body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500}
    body.update(profile)
    r = api.post("/api/eval/token", json=body)
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    return {"Authorization": f"Bearer {token}", "_token": token}


def headers(u: dict) -> dict:
    return {"Authorization": u["Authorization"]}
