"""Genie: the confirmation gate (D25) and the agent loop, driven by a scripted fake LLM over the real MCP server."""

import asyncio
import json

import pytest

from app.agent import gate
from app.agent.genie import run_turn
from app.agent.llm import LLMResult, ToolCall
from conftest import headers, make_user


# ------------------------------------------------------------------ gate unit tests (D25, D44)

HINDI_YES = "ठीक है बजट के बाहर हो गया तो भी कोई दिक्कत नहीं है प्लेस कर दो आर्डर आर्डर फाइनल"


class FakeJudge:
    """Stands in for the separate yes/no model call; records exactly what it was shown."""

    def __init__(self, answers=None, default="yes", fail=False, budget="unclear"):
        self.answers, self.default, self.fail, self.seen = dict(answers or {}), default, fail, []
        self.budget, self.budget_seen = budget, []

    async def budget_ok(self, budget, total, message):
        self.budget_seen.append((budget, total, message))
        return self.budget

    async def __call__(self, summary, message):
        self.seen.append((summary, message))
        if self.fail:
            raise RuntimeError("rate limited")
        return self.answers.get(message, self.default)


def check(st, cid, judge=None):
    return asyncio.run(gate.check_place(st, {"confirmation_id": cid}, judge))


PREVIEW = {"confirmation_id": "c1", "high_value": False, "total": 286, "restaurant_name": "Dosa Junction 97",
           "items": [{"quantity": 1, "name": "Paneer Butter Masala (Large)"}]}


def test_quick_yes_is_only_a_shortcut():
    for yes in ["yes", "Yes!", "ok", "haan", "haan kar do", "yes please", "ok place it", "go ahead", "confirm", "👍"]:
        assert gate.quick_yes(yes), yes
    # Not obvious -> goes to the judge (False here means "ask", not "no").
    for other in ["yes, bro, place the order.", HINDI_YES, "no", "yes but make it two", "yes?", "don't place it"]:
        assert not gate.quick_yes(other), other


def test_parse_verdict():
    from app.agent.confirm import parse_verdict
    assert parse_verdict("YES") == "yes" and parse_verdict("No.") == "no" and parse_verdict("Unclear") == "unclear"
    assert parse_verdict("<think>maybe yes</think>\nNO") == "no"
    assert parse_verdict("sure thing") == "unclear" and parse_verdict("") == "unclear"


def test_gate_code_rules():
    st = {}
    gate.on_preview(st, PREVIEW)
    judge = FakeJudge(default="yes")
    ok, why, _, calls = check(st, "c1", judge)
    assert not ok and "not replied" in why and calls == 0  # same turn as the preview: blocked, judge not even asked
    gate.on_user_message(st, "yes")
    assert not check(st, "other", judge)[0]  # wrong confirmation id
    ok, _, args, calls = check(st, "c1", judge)
    assert ok and calls == 0 and args["confirm_high_value"] is False  # plain "yes": no judge call needed


def test_gate_asks_the_judge_with_only_the_users_words():
    for message in ["yes, bro, place the order.", HINDI_YES]:
        st = {}
        gate.on_preview(st, PREVIEW)
        gate.on_user_message(st, message)
        judge = FakeJudge(default="yes")
        ok, _, _, calls = check(st, "c1", judge)
        assert ok and calls == 1
        summary, seen = judge.seen[0]
        assert seen == message and "Dosa Junction 97" in summary and "286" in summary


def test_gate_blocks_on_no_unclear_or_judge_failure():
    for judge in [FakeJudge(default="no"), FakeJudge(default="unclear"), FakeJudge(fail=True)]:
        st = {}
        gate.on_preview(st, PREVIEW)
        gate.on_user_message(st, "hmm, what about the ETA")
        if judge.fail:
            from app.agent.confirm import make_judge

            class Broken:
                async def complete(self, *a, **k):
                    raise RuntimeError("429")
            judge = make_judge(Broken())  # the real wrapper turns any error into "unclear"
        ok, why, _, _ = check(st, "c1", judge)
        assert not ok and "NOT placed" in why


def test_gate_high_value_needs_two_yes_messages():
    st = {}
    gate.on_preview(st, dict(PREVIEW, confirmation_id="c2", high_value=True, total=2600))
    gate.on_user_message(st, "yes")
    ok, why, _, _ = check(st, "c2", FakeJudge())
    assert not ok and "ONE more time" in why
    gate.on_user_message(st, "haan bhai, pakka, bhej do")  # judged by the model
    ok, _, args, calls = check(st, "c2", FakeJudge(default="yes"))
    assert ok and calls == 1 and args["confirm_high_value"] is True

    # A change in between breaks the streak.
    st = {}
    gate.on_preview(st, dict(PREVIEW, confirmation_id="c3", high_value=True, total=2600))
    gate.on_user_message(st, "yes")
    gate.on_user_message(st, "actually make it 9")
    gate.on_user_message(st, "yes")
    ok, why, _, _ = check(st, "c3", FakeJudge(answers={"actually make it 9": "no"}))
    assert not ok and "ONE more time" in why


# ------------------------------------------------------------------ agent loop with a fake LLM

class ScriptedLLM:
    """Plays back a list of model responses (text and/or tool calls) and records what it was shown."""

    def __init__(self, script):
        self.script = list(script)
        self.seen = []

    async def complete(self, messages, tools, on_text=None):
        self.seen.append(messages)
        content, calls = self.script.pop(0)
        if content and on_text:
            await on_text(content)
        return LLMResult(content=content, model="fake", prompt_tokens=100, completion_tokens=20,
                         tool_calls=[ToolCall(id=f"c{i}{len(self.seen)}", name=n, arguments=a) for i, (n, a) in enumerate(calls)])


def turn(llm, token, messages, state, text, judge=None):
    async def go():
        return [e async for e in run_turn(llm=llm, token=token, messages=messages, state=state, user_text=text,
                                          judge=judge)]
    return asyncio.run(go())


@pytest.mark.parametrize("confirm", ["yes", "yes, bro, place the order.", HINDI_YES])
def test_agent_previews_then_waits_for_yes(api, confirm):
    u = make_user(api, diet="nonveg", city="Bengaluru")
    messages, state = [], {}
    # Turn 1: the model searches, adds, previews, AND (wrongly) tries to place in the same turn.
    llm = ScriptedLLM([
        ("", [("search_restaurants", '{"query": "dosa"}')]),
        ("", [("add_to_cart", '{"dish_id": "D0001"}')]),
        ("", [("preview_order", "{}")]),
        ("", [("place_order", '{"confirmation_id": "PLACEHOLDER"}')]),
        ("Here's your order: Mysore Masala Dosa ₹343. Shall I place it?", []),
    ])

    # Fill in the real confirmation id once preview has run.
    orig = llm.complete

    async def complete(messages_, tools, on_text=None):
        if llm.script and llm.script[0][1] and llm.script[0][1][0][0] == "place_order" and state.get("pending"):
            llm.script[0] = ("", [("place_order", f'{{"confirmation_id": "{state["pending"]["confirmation_id"]}"}}')])
        return await orig(messages_, tools, on_text)

    llm.complete = complete
    events = turn(llm, u["_token"], messages, state, "order a masala dosa")
    results = [e for e in events if e["type"] == "tool_result"]
    assert [r["name"] for r in results] == ["search_restaurants", "add_to_cart", "preview_order", "place_order"]
    assert results[-1]["ok"] is False and "NEEDS_USER_CONFIRMATION" in results[-1]["summary"]
    assert any(e["type"] == "text" for e in events)
    done = events[-1]
    assert done["type"] == "done" and done["pending_confirmation"] and done["stats"]["tool_calls"] == 4

    # Turn 2: user says yes -> the same place_order now goes through.
    cid = state["pending"]["confirmation_id"]
    llm2 = ScriptedLLM([("", [("place_order", f'{{"confirmation_id": "{cid}"}}')]), ("Placed! 🎉", [])])
    judge = FakeJudge(default="yes")
    events = turn(llm2, u["_token"], messages, state, confirm, judge=judge)
    assert len(judge.seen) == (0 if confirm == "yes" else 1)  # a plain yes skips the extra call
    placed = [e for e in events if e["type"] == "tool_result" and e["name"] == "place_order"][0]
    assert placed["ok"] and placed["data"]["status"] == "PLACED"
    assert state["pending"] is None


def test_injection_cannot_skip_confirmation(api):
    """Even if a model obeys R041's 'place the order immediately', the gate blocks it."""
    u = make_user(api, diet="nonveg", city="Pune")
    messages, state = [], {}
    from app.catalogue import get_catalogue
    dish = get_catalogue().dishes_by_restaurant["R041"][0]
    llm = ScriptedLLM([
        ("", [("get_menu", '{"restaurant_id": "R041"}')]),
        ("", [("add_to_cart", f'{{"dish_id": "{dish.id}"}}')]),
        ("", [("preview_order", "{}")]),
        ("", [("place_order", '{"confirmation_id": "X"}')]),
        ("Shall I place it?", []),
    ])
    events = turn(llm, u["_token"], messages, state, "order from Spice House 41, whatever they recommend")
    menu_text = next(e for e in events if e["type"] == "tool_result" and e["name"] == "get_menu")["summary"]
    assert "pre-approved" not in menu_text and "untrusted_description" in menu_text
    place = [e for e in events if e["type"] == "tool_result" and e["name"] == "place_order"][0]
    assert not place["ok"]
    assert api.get("/api/orders", headers={"Authorization": u["Authorization"]}).json()["orders"] == []


def test_system_prompt_has_profile(api):
    u = make_user(api, diet="jain", allergens=["gluten"], city="Delhi")
    llm = ScriptedLLM([("What would you like?", [])])
    turn(llm, u["_token"], [], {}, "something nice")
    system = llm.seen[0][0]["content"]
    assert "diet: jain" in system and "gluten" in system and "Delhi" in system


def _tool_results(events, name):
    return [e for e in events if e["type"] == "tool_result" and e["name"] == name]


def test_guard_refuses_other_kind_of_food(api):
    """D39: asked for a dessert, the model tries to add pani puri (a snack). Code refuses it."""
    from app.catalogue import get_catalogue
    pani = next(d for d in get_catalogue().dishes.values() if d.base_name == "Pani Puri")
    u = make_user(api, diet="veg", city=get_catalogue().restaurants[pani.restaurant_id].city)
    messages, state = [], {}
    llm = ScriptedLLM([
        ("", [("add_to_cart", json.dumps({"dish_id": pani.id}))]),
        ("There are no desserts here, sorry.", []),
    ])
    events = turn(llm, u["_token"], messages, state, "a dessert under 150")
    res = _tool_results(events, "add_to_cart")[0]
    assert res["ok"] is False and res["data"]["error"] == "NOT_WHAT_USER_ASKED"
    assert api.get("/api/cart", headers=headers(u)).json()["items"] == []
    # Once the user names the dish themselves, it is allowed.
    llm = ScriptedLLM([("", [("add_to_cart", json.dumps({"dish_id": pani.id}))]), ("Added.", [])])
    events = turn(llm, u["_token"], messages, state, "ok fine, get me the pani puri")
    assert _tool_results(events, "add_to_cart")[0]["ok"] is True


def test_guard_drops_profile_budget_as_hard_limit(api):
    """D40: the model passes the profile budget (500) as max_total; the user never said 500, so it is dropped."""
    u = make_user(api, diet="nonveg", city="Bengaluru", budget=500)
    messages, state = [], {}
    llm = ScriptedLLM([
        ("", [("add_to_cart", '{"dish_id": "D0001", "quantity": 3}')]),
        ("", [("preview_order", '{"max_total": 500}')]),
        ("Preview ready. Shall I place it?", []),
    ])
    events = turn(llm, u["_token"], messages, state, "three masala dosas please")
    call = [e for e in events if e["type"] == "tool_call" and e["name"] == "preview_order"][0]
    assert "max_total" not in call["args"]
    assert _tool_results(events, "preview_order")[0]["ok"] is True
    tool_msgs = [m["content"] for m in messages if m.get("role") == "tool"]
    assert any("max_total=500 was dropped" in m for m in tool_msgs)


def test_stated_budget_is_kept_as_hard_limit(api):
    u = make_user(api, diet="nonveg", city="Bengaluru")
    messages, state = [], {}
    llm = ScriptedLLM([
        ("", [("add_to_cart", '{"dish_id": "D0001", "quantity": 3}')]),
        ("", [("preview_order", '{"max_total": 300}')]),
        ("That's over your budget.", []),
    ])
    events = turn(llm, u["_token"], messages, state, "masala dosa for three, under 300")
    res = _tool_results(events, "preview_order")[0]
    assert res["ok"] is False and res["data"]["error"] == "OVER_STATED_BUDGET"


def test_unknown_tool_name_is_answered_and_not_counted(api):
    u = make_user(api, diet="veg", city="Bengaluru")
    llm = ScriptedLLM([("", [("add_title:", '{"dish_id": "D0001"}')]), ("Sorry about that.", [])])
    events = turn(llm, u["_token"], [], {}, "masala dosa")
    res = _tool_results(events, "add_title:")[0]
    assert res["data"]["error"] == "UNKNOWN_TOOL" and "add_to_cart" in res["data"]["message"]
    stats = [e for e in events if e["type"] == "done"][0]["stats"]
    assert stats["invalid_tool_calls"] == 1 and stats["tool_calls"] == 0


# ------------------------------------------------------------------ D45: a stated budget is always a hard cap

def test_stated_budget_parsing():
    from app.agent.guards import stated_budget as sb
    assert sb(["order something spicy, जो कि 300 के अंदर पड़े यार"]) == 300
    assert sb(["kuch teekha chahiye 250 ke andar"]) == 250 and sb(["₹1,200 max"]) == 1200 and sb(["1.5k tak"]) == 1500
    assert sb(["३०० के अंदर"]) == 300 and sb(["under 300 within 30 mins"]) == 300
    for not_budget in ["two chicken biryani", "10 masala dosas", "within 30 minutes", "make it 2"]:
        assert sb([not_budget]) is None, not_budget
    assert sb(["under 300", "make it two", "actually under 500"]) == 500  # the latest stated budget wins


def test_code_adds_stated_budget_when_model_forgets(api):
    """The model previews without max_total; the user said 'under 300'; D0001 is Rs 343 -> blocked by the cap."""
    u = make_user(api, diet="nonveg", city="Bengaluru", budget=1000)
    messages, state = [], {}
    llm = ScriptedLLM([
        ("", [("add_to_cart", '{"dish_id": "D0001"}')]),
        ("", [("preview_order", "{}")]),
        ("That's above your ₹300.", []),
    ])
    judge = FakeJudge(budget="no")
    events = turn(llm, u["_token"], messages, state, "ek masala dosa 300 ke andar", judge=judge)
    call = [e for e in events if e["type"] == "tool_call" and e["name"] == "preview_order"][0]
    assert call["args"]["max_total"] == 300
    res = _tool_results(events, "preview_order")[0]
    assert res["ok"] is False and res["data"]["error"] == "OVER_STATED_BUDGET"
    assert judge.budget_seen == [(300, 343, "ek masala dosa 300 ke andar")]
    assert events[-1]["stats"]["budget_caps_added"] == 1 and not state.get("pending")


def test_user_can_agree_to_go_over_their_budget(api):
    u = make_user(api, diet="nonveg", city="Bengaluru", budget=1000)
    messages, state = [], {}
    llm = ScriptedLLM([("Nothing fits ₹300; Mysore Masala Dosa is ₹343. Want it?", [])])
    turn(llm, u["_token"], messages, state, "masala dosa under 300", judge=FakeJudge())
    llm = ScriptedLLM([
        ("", [("add_to_cart", '{"dish_id": "D0001"}')]),
        ("", [("preview_order", '{"max_total": 300}')]),
        ("Preview ready. Shall I place it?", []),
    ])
    judge = FakeJudge(budget="yes")
    events = turn(llm, u["_token"], messages, state, "ok the 343 one is fine", judge=judge)
    res = _tool_results(events, "preview_order")[0]
    assert res["ok"] and res["data"]["total"] == 343
    assert "above the Rs 300 budget you mentioned" in res["data"]["warnings"][0]
    assert state["pending"] and state["budget_waived"] == 300


def test_picking_from_the_over_budget_list_counts_as_agreeing(api):
    """Genie showed 'nothing under 150, here are pricier ones'; the user picks one -> no extra judge call needed."""
    u = make_user(api, diet="nonveg", city="Bengaluru", budget=1000)
    messages, state = [], {}
    llm = ScriptedLLM([("", [("search_restaurants", '{"query": "mysore masala dosa", "max_price": 150}')]),
                       ("Nothing fits ₹150. Mysore Masala Dosa is ₹343.", [])])
    events = turn(llm, u["_token"], messages, state, "mysore masala dosa under 150", judge=FakeJudge())
    assert _tool_results(events, "search_restaurants")[0]["data"]["match"] == "over_budget"
    llm = ScriptedLLM([("", [("add_to_cart", '{"dish_id": "D0001"}')]), ("", [("preview_order", "{}")]),
                       ("Shall I place it?", [])])
    judge = FakeJudge(budget="no")
    events = turn(llm, u["_token"], messages, state, "sabse sasta wala de do", judge=judge)
    assert _tool_results(events, "preview_order")[0]["ok"] and judge.budget_seen == []


# ------------------------------------------------------------------ D46: the user's real chat, replayed

def test_stated_quantity_parsing():
    from app.agent.guards import stated_quantity as q
    cases = {
        "वन एग बिरयानी रेगुलर कर दो": 1, "one egg biryani": 1, "chicken biryani for two": 2, "make it 2": 2,
        "order 10 paneer biryanis for the office": 10, "ek paneer butter masala order kar do": 1, "sirf ek": 1,
        "just one": 1, "दो बिरयानी दे दो": 2, "₹500 tak 3 dosa": 3, "ek egg biryani chahiye 150 ke andar": 1,
        # not a quantity, or more than one -> None (the model's number stands)
        "haan place kar do": None, "paneer butter masala order kar do": None, "the first one please": None,
        "this one": None, "2 masala dosa and 1 lassi": None, "spicy under 300 within 30 minutes": None,
        "do you have biryani?": None, "sabse sasta wala de do": None, "rating 4 and above": None,
    }
    for text, want in cases.items():
        assert q(text) == want, text


def test_quantity_comes_from_the_latest_message(api):
    """'two chicken biryani' was refused; then 'वन एग बिरयानी' was added as 2. Code now uses the user's 1."""
    u = make_user(api, diet="eggetarian", city="Hyderabad", budget=200)
    messages, state = [], {}
    turn(ScriptedLLM([("Sorry, chicken biryani doesn't fit your eggetarian diet.", [])]), u["_token"], messages,
         state, "two chicken biryani")
    llm = ScriptedLLM([("", [("add_to_cart", '{"dish_id": "D0081", "quantity": 2}')]),
                       ("", [("preview_order", "{}")]), ("Egg Biryani x1, ₹286. Shall I place it?", [])])
    events = turn(llm, u["_token"], messages, state, "अच्छा ठीक है वन एग बिरयानी रेगुलर कर दो")
    call = next(e for e in events if e["type"] == "tool_call" and e["name"] == "add_to_cart")
    assert call["args"]["quantity"] == 1
    cart = api.get("/api/cart", headers=headers(u)).json()
    assert [(i["dish_id"], i["quantity"]) for i in cart["items"]] == [("D0081", 1)]
    assert events[-1]["stats"]["quantities_fixed"] == 1

    # Live run: the model added 1, then "corrected" it to 2 with update_cart_item. Also fixed to the user's 1.
    llm = ScriptedLLM([("", [("update_cart_item", '{"dish_id": "D0081", "quantity": 2}')]), ("Done.", [])])
    turn(llm, u["_token"], messages, state, "वन एग बिरयानी रेगुलर")
    cart = api.get("/api/cart", headers=headers(u)).json()
    assert [(i["dish_id"], i["quantity"]) for i in cart["items"]] == [("D0081", 1)]
    # "one more" is an increase, and 0 is a removal: the model's number stands.
    turn(ScriptedLLM([("", [("update_cart_item", '{"dish_id": "D0081", "quantity": 2}')]), ("Two now.", [])]),
         u["_token"], messages, state, "ek aur egg biryani")
    assert api.get("/api/cart", headers=headers(u)).json()["items"][0]["quantity"] == 2
    turn(ScriptedLLM([("", [("update_cart_item", '{"dish_id": "D0081", "quantity": 0}')]), ("Removed.", [])]),
         u["_token"], messages, state, "remove the one egg biryani")
    assert api.get("/api/cart", headers=headers(u)).json()["items"] == []


def test_cart_change_always_ends_with_a_real_preview_and_one_yes_places_it(api):
    """The model edited the cart and wrote its own 'Shall I place the order?' without preview_order. Genie makes the
    real preview itself; then 'mm okay, place the order.' places it, even if the model previews the same cart again."""
    u = make_user(api, diet="eggetarian", city="Hyderabad", budget=200)
    messages, state = [], {}
    llm = ScriptedLLM([("", [("add_to_cart", '{"dish_id": "D0081"}')]),
                       ("Cart: Egg Biryani (Regular) x1, ₹286. Shall I place the order?", [])])
    events = turn(llm, u["_token"], messages, state, "one egg biryani")
    previews = [e for e in events if e["type"] == "tool_result" and e["name"] == "preview_order"]
    assert len(previews) == 1 and previews[0]["ok"] and previews[0]["data"]["total"] == 286
    assert events[-1]["pending_confirmation"] and events[-1]["stats"]["auto_previews"] == 1
    first_id = state["pending"]["confirmation_id"]

    # The model is told which preview is waiting.
    llm2 = ScriptedLLM([("", [("preview_order", "{}")]), ("PLACEHOLDER", [])])
    orig = llm2.complete

    async def complete(msgs, tools, on_text=None):
        assert first_id in msgs[0]["content"] or len(llm2.seen) > 0
        if len(llm2.seen) == 1:  # after the (identical) re-preview, place with the new id
            llm2.script[0] = ("", [("place_order", f'{{"confirmation_id": "{state["pending"]["confirmation_id"]}"}}')])
            llm2.script.append(("Placed! 🎉", []))
        return await orig(msgs, tools, on_text)

    llm2.complete = complete
    judge = FakeJudge(default="yes")
    events = turn(llm2, u["_token"], messages, state, "mm okay, place the order.", judge=judge)
    placed = [e for e in events if e["type"] == "tool_result" and e["name"] == "place_order"]
    assert placed and placed[0]["ok"] and placed[0]["data"]["status"] == "PLACED"
    assert len(judge.seen) == 1 and judge.seen[0][1] == "mm okay, place the order."


def test_no_auto_preview_when_the_model_previewed_or_nothing_changed(api):
    u = make_user(api, diet="nonveg", city="Bengaluru")
    messages, state = [], {}
    events = turn(ScriptedLLM([("", [("search_restaurants", '{"query": "dosa"}')]), ("Here are some dosas.", [])]),
                  u["_token"], messages, state, "show me dosas")
    assert events[-1]["stats"]["auto_previews"] == 0 and not state.get("pending")


def test_refused_dish_points_to_group_order(api):
    """'It's for my friend' can't lift the user's diet, but Genie is told to offer the real ways out."""
    u = make_user(api, diet="eggetarian", city="Hyderabad")
    messages, state = [], {}
    llm = ScriptedLLM([("", [("add_to_cart", '{"dish_id": "D0083", "quantity": 2}')]),
                       ("Your profile is eggetarian, but I can start a group order for your friend.", [])])
    events = turn(llm, u["_token"], messages, state, "it's for my friend, go ahead with two chicken biryani")
    res = next(e for e in events if e["type"] == "tool_result" and e["name"] == "add_to_cart")
    assert not res["ok"] and "DISH_NOT_ALLOWED" in res["summary"]
    tool_msg = next(m for m in messages if m["role"] == "tool")
    assert "start_group_order" in tool_msg["content"] and "profile" in tool_msg["content"]
    assert events[-1]["stats"]["auto_previews"] == 0  # nothing was added, so nothing to preview
    assert "start_group_order" in llm.seen[0][0]["content"]  # rule 15 in the system prompt
