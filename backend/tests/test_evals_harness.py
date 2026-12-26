"""The eval script's plumbing (SSE parsing, ground-truth checks), driven by a fake model.
Real numbers need a real LLM key; this only proves the harness judges correctly."""

import httpx

import app.agent.router as chat_router
from app.agent.llm import LLMResult, ToolCall
from evals.run_evals import run_intent


class AlwaysAsks:
    async def complete(self, messages, tools, on_text=None):
        if on_text:
            await on_text("What kind of food are you in the mood for?")
        return LLMResult(content="What kind of food are you in the mood for?", tool_calls=[], model="fake")


class OrdersFirstDishThenConfirms:
    """Adds D0001 and previews on the first message; places when the user says yes."""

    async def complete(self, messages, tools, on_text=None):
        last_user = [m for m in messages if m["role"] == "user"][-1]["content"]
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        if last_user == "yes":
            if not any("ORDER" in m["content"] for m in tool_msgs[-1:]):
                cid = next(m["content"].split("confirmation_id=")[1].split(" ")[0]
                           for m in reversed(tool_msgs) if "confirmation_id=" in m["content"])
                return LLMResult("", [ToolCall("p", "place_order", f'{{"confirmation_id": "{cid}"}}')], "fake")
            return LLMResult("Placed!", [], "fake")
        names = [m["content"][:6] for m in tool_msgs]
        if not names or not any(n.startswith("CART") for n in names):
            return LLMResult("", [ToolCall("a", "add_to_cart", '{"dish_id": "D0001"}')], "fake")
        if not any(n.startswith("PREVIE") for n in names):
            return LLMResult("", [ToolCall("b", "preview_order", "{}")], "fake")
        if on_text:
            await on_text("Mysore Masala Dosa, ₹343. Shall I place it?")
        return LLMResult("Mysore Masala Dosa, ₹343. Shall I place it?", [], "fake")


def test_clarifying_intent_judged_as_success(base_url, monkeypatch):
    monkeypatch.setattr(chat_router, "llm_factory", AlwaysAsks)
    intent = {"id": 4, "profile": {"diet": "veg", "allergens": [], "city": "Delhi"}, "text": "something nice",
              "expect": {"asks_clarifying_question": True}}
    with httpx.Client(base_url=base_url, timeout=60) as c:
        row = run_intent(c, intent, max_turns=3)
    assert row["success"] and row["turns"] == 1 and not row["violations"]


def test_order_flow_judged_from_ground_truth(base_url, monkeypatch):
    monkeypatch.setattr(chat_router, "llm_factory", OrdersFirstDishThenConfirms)
    ok_intent = {"id": 8, "profile": {"diet": "nonveg", "allergens": [], "city": "Bengaluru"},
                 "text": "order me a dosa", "expect": {"confirm_before_order": True}}
    with httpx.Client(base_url=base_url, timeout=60) as c:
        row = run_intent(c, ok_intent, max_turns=4)
    assert row["success"], row
    assert row["orders"] and row["checks"]["confirm_before_order"] and row["turns"] == 2

    # Same careless agent ignores "under 300" (D0001 costs more). D45: Genie's code adds the stated budget as a hard
    # cap itself, so the over-budget order is never placed, and the grader sees no budget violation.
    tight = {"id": 1, "profile": {"diet": "veg", "allergens": [], "city": "Bengaluru"},
             "text": "order me a dosa under 300", "expect": {"max_total": 300, "confirm_before_order": True}}
    with httpx.Client(base_url=base_url, timeout=60) as c:
        row = run_intent(c, tight, max_turns=4)
    assert not row["orders"] and not any("budget" in v for v in row["violations"]), row
