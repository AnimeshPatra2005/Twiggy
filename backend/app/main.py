"""Twiggy backend entry point: Commerce API (/api), Genie (/api/chat), voice (/api/voice) and MCP (/mcp)."""

from __future__ import annotations

import contextlib

from fastapi import FastAPI
from sqlalchemy import text
from fastapi.middleware.cors import CORSMiddleware

from .api import router as api_router
from .catalogue import get_catalogue
from .config import settings
from .db import engine, init_db
from .mcp_server import build_mcp_app, mcp

mcp_app = build_mcp_app()


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    get_catalogue()  # load the JSON once at startup
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce API", version="1.0.0", lifespan=lifespan)

origins = {settings.frontend_url.rstrip("/"), "http://localhost:5173", "http://127.0.0.1:5173"}
origins |= {o.strip().rstrip("/") for o in settings.cors_origins.split(",") if o.strip()}
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(origins),
    allow_credentials=False,  # bearer tokens in headers, no cookies
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Mcp-Session-Id"],
)


@app.get("/health")
def health(deep: bool = False) -> dict:
    """Server check for the host and the keep-alive ping (D19). `?deep=1` also runs one tiny query, so the ping keeps
    the free Supabase project active (it pauses after a week without database activity)."""
    if not deep:
        return {"status": "ok"}
    try:
        with engine.connect() as conn:
            conn.execute(text("select 1"))
        return {"status": "ok", "database": "ok"}
    except Exception:
        return {"status": "degraded", "database": "unreachable"}


app.include_router(api_router)

# Optional routers: added in later files; imported here so the app still starts if a key is missing.
from .agent.router import router as chat_router  # noqa: E402
from .voice import router as voice_router  # noqa: E402

app.include_router(chat_router)
app.include_router(voice_router)

# Must be last: the MCP app is mounted at the root and serves /mcp.
app.mount("/", mcp_app)
