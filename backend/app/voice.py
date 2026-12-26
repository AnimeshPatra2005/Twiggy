"""Bonus: voice ordering through Gradium (D31), proxied so the API key never reaches the browser.

- POST /api/voice/stt : body = WAV audio (the browser converts its recording to WAV, which Gradium accepts)
                        -> {"text": "..."}
- POST /api/voice/tts : {"text": "..."} -> audio/wav

Docs used: docs.gradium.ai (REST /speech/asr and /speech/tts, x-api-key header).
If no key is configured these return 503 and the frontend falls back to the browser's own speech APIs.
"""

from __future__ import annotations

import json
import re

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .auth import current_user
from .config import settings
from .db import User

router = APIRouter(prefix="/api/voice", tags=["voice"])
MAX_AUDIO_BYTES = 10 * 1024 * 1024


def _need_key():
    if not settings.gradium_api_key:
        raise HTTPException(503, "Voice service not configured (GRADIUM_API_KEY); use the browser fallback")


@router.get("/status")
def status():
    return {"gradium": bool(settings.gradium_api_key)}


@router.post("/stt")
async def speech_to_text(request: Request, user: User = Depends(current_user)):
    _need_key()
    audio = await request.body()
    if not audio:
        raise HTTPException(400, "Empty audio")
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio too long")
    ctype = request.headers.get("content-type", "audio/wav").split(";")[0]
    if ctype not in ("audio/wav", "audio/x-wav", "audio/ogg", "audio/opus", "audio/pcm"):
        raise HTTPException(415, "Send WAV or Ogg/Opus audio")
    params = {"json_config": json.dumps({"language": settings.gradium_stt_language})}
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(f"{settings.gradium_base_url}/speech/asr", params=params, content=audio,
                                  headers={"x-api-key": settings.gradium_api_key,
                                           "Content-Type": "audio/wav" if ctype == "audio/x-wav" else ctype})
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Voice service unreachable: {e.__class__.__name__}") from e
    if r.status_code != 200:
        raise HTTPException(502, f"Voice service error {r.status_code}: {r.text[:200]}")
    # Newline-delimited JSON; transcript pieces are in messages of type "text".
    parts = []
    for line in r.text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if msg.get("type") == "text" and msg.get("text"):
            parts.append(msg["text"].strip())
    return {"text": re.sub(r"\s+", " ", " ".join(parts)).strip()}


class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=1500)


def _speakable(text: str) -> str:
    """Strip markdown and make rupee amounts read naturally."""
    t = re.sub(r"[*_`#>|]", " ", text)
    t = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", t)
    t = re.sub(r"(?:₹|Rs\.?)\s?(\d[\d,]*)", r"\1 rupees", t)
    return re.sub(r"\s+", " ", t).strip()[:1200]


@router.post("/tts")
async def text_to_speech(body: TTSIn, user: User = Depends(current_user)):
    _need_key()
    payload = {"text": _speakable(body.text), "voice_id": settings.gradium_voice_id, "output_format": "wav",
               "only_audio": True}
    try:
        async with httpx.AsyncClient(timeout=60) as client:
            r = await client.post(f"{settings.gradium_base_url}/speech/tts", json=payload,
                                  headers={"x-api-key": settings.gradium_api_key})
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Voice service unreachable: {e.__class__.__name__}") from e
    if r.status_code != 200:
        raise HTTPException(502, f"Voice service error {r.status_code}: {r.text[:200]}")
    return Response(content=r.content, media_type=r.headers.get("content-type", "audio/wav"))
