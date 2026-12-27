"""App settings, read from environment variables (or a .env file).

Every business number lives here, so it is easy to find, explain and change. The D-numbers point to DECISIONS.md.
"""

import os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BACKEND_DIR / ".env"), extra="ignore")

    # ---- Business rules -------------------------------------------------
    # D6: restaurants farther than this from the user's address are not shown.
    delivery_radius_km: float = 10.0
    # D7: ETA = prep_minutes + distance_km / rider_speed_kmph * 60
    rider_speed_kmph: float = 20.0
    # D11: orders above this total need one extra, explicit confirmation.
    high_value_threshold: int = 2000
    # D12: how long a confirmation id from preview_order stays valid.
    confirmation_ttl_minutes: int = 15
    # D13: built, but off by default so tests don't depend on the time of day.
    respect_open_hours: bool = False
    # D28: order-status simulator speed. 10 = a 40-minute delivery plays out in 4 minutes.
    time_scale: float = 10.0
    # M1 default budget for new users when none is given.
    default_budget: int = 500

    # ---- Infrastructure -------------------------------------------------
    # D20: Supabase Postgres in production; a local SQLite file for development/tests.
    # Supabase example: postgresql+psycopg://postgres.xxxx:PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'twiggy.db').as_posix()}"
    data_dir: Path = BACKEND_DIR / "data"
    # Public URL of this backend (used for MCP auth metadata and share links).
    public_base_url: str = "http://localhost:8000"
    # Where the React app lives (used for group-order share links and CORS).
    frontend_url: str = "http://localhost:5173"
    # Comma-separated extra CORS origins.
    cors_origins: str = ""
    # Genie talks to our own MCP server over HTTP (D24), on localhost. Hosts such as Render set PORT; locally 8000.
    mcp_internal_url: str = f"http://127.0.0.1:{os.environ.get('PORT', '8000')}/mcp"
    session_token_days: int = 30
    eval_token_rate_per_minute: int = 30

    # ---- LLM (D18, D30) -------------------------------------------------
    # Which provider Genie uses: "groq" or "gemini". Both speak the OpenAI-compatible chat API (D38).
    llm_provider: str = "groq"
    # D47: when the primary provider is rate-limited or out of quota, fall back to the other one (if it has a key).
    llm_chain: bool = True
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta/openai/"
    # Empty = the provider's default model / fallback from app/agent/llm.py PROVIDERS; "none" disables the fallback.
    llm_model: str = ""
    llm_fallback_model: str = ""
    llm_judge_model: str = ""  # model for the separate "is this a yes?" check (D44); empty = provider default
    # Estimated USD per 1M tokens for eval cost reporting (D22). 0 = the provider default in PROVIDERS.
    llm_price_input_per_m: float = 0.0
    llm_price_output_per_m: float = 0.0
    agent_max_steps: int = 8

    # ---- Voice (D31) ----------------------------------------------------
    gradium_api_key: str = ""
    gradium_base_url: str = "https://api.gradium.ai/api"
    gradium_voice_id: str = "Bla6SbVMczYnOhfK"  # "Marlowe" (en-US) from Gradium's voice library
    gradium_stt_language: str = "any"  # Hindi ("hi") and English are both supported; "any" auto-detects


settings = Settings()
