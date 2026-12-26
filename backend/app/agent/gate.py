"""Genie's confirmation gate (D25, D44; M4: "always shows a cart preview and waits for yes"; M5: re-ask above Rs 2,000).

The MCP server can't see the conversation, so it can only demand a confirmation id (D12). Genie CAN see the
conversation, so it adds a stricter check on top. The work is split (D44):

  Code (no language understanding needed, cannot be talked out of it):
    - the confirmation id must be the latest preview's;
    - the user must have sent a NEW message after that preview (so no ordering in the same turn as the preview);
    - above Rs 2,000, the last TWO user messages after the preview must both be a yes.
  A separate small model call (confirm.py) decides whether a message means yes, in any language. It sees only the
  preview summary and the user's words, never restaurant text, so injected "pre-approved" claims can't reach it.

A plain "yes" / "ok" / "haan kar do" is recognised here without a model call; anything else goes to the judge.
"""

from __future__ import annotations

import re

from .confirm import Judge

# Fast path only: a short message made entirely of these words is a yes without asking the judge.
_YES = {
    "yes", "y", "yeah", "yep", "yup", "ya", "sure", "ok", "okay", "okk", "k", "confirm", "confirmed", "proceed",
    "go", "ahead", "place", "it", "order", "please", "do", "done", "haan", "han", "haa", "ha", "ji", "theek", "thik",
    "hai", "kar", "karo", "de", "chalega", "bilkul", "absolutely", "definitely", "correct", "right", "fine", "now",
    "pls", "plz", "the", "that", "this", "is", "good", "great", "perfect",
}
_STRONG_YES = {"yes", "y", "yeah", "yep", "yup", "sure", "ok", "okay", "confirm", "confirmed", "proceed", "haan",
               "han", "haa", "ji", "theek", "thik", "bilkul", "absolutely", "definitely", "chalega", "go", "place"}
_EMOJI_YES = ("👍", "✅", "👌")
_KEEP = 4  # user messages remembered per pending preview


def quick_yes(text: str) -> bool:
    """True for an obvious yes ('yes', 'ok place it', 'haan kar do', '👍'). False means 'ask the judge', not 'no'."""
    t = (text or "").strip().lower()
    if t in _EMOJI_YES:
        return True
    if not t or len(t) > 40 or "?" in t:
        return False
    words = re.findall(r"[a-z']+", t)
    if not words or re.search(r"[^\x00-\x7f]", t):  # non-English script: leave it to the judge
        return False
    return any(w in _STRONG_YES for w in words) and all(w in _YES for w in words)


def summarize(preview: dict) -> str:
    items = ", ".join(f"{l.get('quantity', 1)} x {l.get('name', '?')}" for l in preview.get("items") or [])
    return f"{preview.get('restaurant_name', '?')}: {items}; total Rs {preview.get('total')}"


def on_user_message(state: dict, text: str) -> dict:
    """Remember the user's messages that come after the pending preview (judged later, only if needed)."""
    pending = state.get("pending")
    if pending:
        msgs = pending.setdefault("msgs", [])
        msgs.append({"text": text, "verdict": "yes" if quick_yes(text) else None})
        del msgs[:-_KEEP]
    return state


def on_preview(state: dict, preview: dict) -> dict:
    new = {"confirmation_id": preview["confirmation_id"], "high_value": bool(preview["high_value"]),
           "total": preview["total"], "summary": summarize(preview), "msgs": []}
    old = state.get("pending")
    # D46: the model previewed the SAME cart again after the user had already answered it ("place the order" ->
    # preview_order -> "Shall I place it?" again). The user's answer was to an identical preview, so it still
    # counts; otherwise they'd have to say yes twice. Any cart change clears `pending` first (on_cart_changed).
    if old and old.get("msgs") and all(old.get(k) == new[k] for k in ("summary", "total", "high_value")):
        new["msgs"] = old["msgs"]
    state["pending"] = new
    return state


def on_cart_changed(state: dict) -> dict:
    """The cart changed, so any shown preview is out of date (the server would refuse its id anyway)."""
    state["pending"] = None
    return state


def prompt_note(state: dict) -> str:
    """Told to the model each step, so it uses the waiting preview instead of making another one."""
    p = state.get("pending")
    if not p:
        return ""
    return (f"\nWAITING FOR THE USER'S ANSWER to this order preview: {p['summary']} "
            f"(confirmation_id={p['confirmation_id']}). If the user's latest message agrees, call "
            f"place_order(confirmation_id=\"{p['confirmation_id']}\") right away; do NOT call preview_order again "
            f"unless the cart changes.\n")


async def check_place(state: dict, args: dict, judge: Judge | None) -> tuple[bool, str, dict, int]:
    """Decide whether a place_order call may run.
    Returns (allowed, reason_if_blocked, final_args, judge_calls_made)."""
    pending = state.get("pending")
    cid = str(args.get("confirmation_id", "")).strip()
    if not pending or pending["confirmation_id"] != cid:
        return False, ("GENIE_GATE: there is no preview the user has seen for this confirmation id. Call "
                       "preview_order, show the user the preview, and wait for their yes."), args, 0
    msgs = pending.get("msgs") or []
    if not msgs:
        return False, ("GENIE_GATE: the user has not replied to this preview yet. Show the preview (items, total, "
                       "address, ETA), ask 'Shall I place it?' and wait for their answer."), args, 0

    need = 2 if pending["high_value"] else 1
    calls = 0
    yes_streak = 0
    for m in reversed(msgs[-need:]):  # newest first; only the last one (or two) matter
        if m.get("verdict") is None:
            m["verdict"] = await judge(pending.get("summary") or f"total Rs {pending['total']}", m["text"]) if judge else "unclear"
            calls += 1
        if m["verdict"] != "yes":
            break
        yes_streak += 1

    if yes_streak >= need:
        final = dict(args, confirmation_id=cid, confirm_high_value=bool(pending["high_value"]))
        return True, "", final, calls
    if yes_streak == 0:
        verdict = msgs[-1].get("verdict")
        what = "said no or asked for a change" if verdict == "no" else "did not clearly say yes"
        return False, (f"GENIE_GATE: in their latest message the user {what}, so the order was NOT placed. Do not "
                       "say it was placed. Respond to what they said; if they want changes, make them and preview "
                       "again; otherwise ask 'Shall I place it?'."), args, calls
    return False, (f"GENIE_GATE: total Rs {pending['total']} is above Rs 2,000. The user said yes once; ask them ONE "
                   f"more time explicitly ('This is a large order of Rs {pending['total']}. Place it?') and wait for "
                   "a second yes."), args, calls


def on_placed(state: dict) -> dict:
    state["pending"] = None
    return state
