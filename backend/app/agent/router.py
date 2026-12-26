"""HTTP endpoints for Genie: POST /api/chat streams a turn as Server-Sent Events (G1)."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_user
from ..db import Conversation, SessionLocal, User, get_db
from .confirm import make_judge
from .genie import display_messages, run_turn
from .llm import LLMUnavailable, OpenAICompatLLM

router = APIRouter(prefix="/api/chat", tags=["genie"])

# Tests (and the eval script, optionally) can swap the LLM.
llm_factory = OpenAICompatLLM
judge_factory = make_judge  # the separate "is this a yes?" check (D44)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = None


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


@router.post("")
async def chat(body: ChatIn, request: Request, user: User = Depends(current_user)):
    token = request.headers.get("authorization", "")[7:].strip()
    with SessionLocal() as db:
        conv = None
        if body.conversation_id:
            conv = db.scalar(select(Conversation).where(Conversation.id == body.conversation_id,
                                                        Conversation.user_id == user.id))
            if conv is None:
                raise HTTPException(404, "Conversation not found")
        if conv is None:
            conv = Conversation(user_id=user.id, messages=[], state={}, title=body.message[:60])
            db.add(conv)
            db.commit()
        conv_id, messages, state = conv.id, list(conv.messages or []), dict(conv.state or {})

    try:
        llm = llm_factory()
    except LLMUnavailable as e:
        raise HTTPException(503, f"Genie is not configured: {e}") from e

    async def stream():
        yield _sse({"type": "conversation", "id": conv_id})
        try:
            async for event in run_turn(llm=llm, token=token, messages=messages, state=state, user_text=body.message,
                                      judge=judge_factory()):
                yield _sse(event)
        except Exception as e:  # noqa: BLE001 - always end the stream cleanly for the UI
            yield _sse({"type": "error", "message": f"Something went wrong: {e.__class__.__name__}: {e}"})
        finally:
            with SessionLocal() as db:
                c = db.get(Conversation, conv_id)
                if c is not None:
                    c.messages = messages
                    c.state = state
                    db.commit()

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("")
def list_conversations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    convs = db.scalars(select(Conversation).where(Conversation.user_id == user.id)
                       .order_by(Conversation.updated_at.desc()).limit(20))
    return [{"id": c.id, "title": c.title, "updated_at": c.updated_at} for c in convs]


@router.get("/{conversation_id}")
def get_conversation(conversation_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = db.scalar(select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user.id))
    if c is None:
        raise HTTPException(404, "Conversation not found")
    return {"id": c.id, "title": c.title, "messages": display_messages(c.messages or []),
            "pending_confirmation": bool((c.state or {}).get("pending"))}
