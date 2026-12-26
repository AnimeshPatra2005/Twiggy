"""MCP server end to end over Streamable HTTP with the official MCP client (M3)."""

import asyncio
import json

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from conftest import make_user

REQUIRED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
            "track_order", "cancel_order"}


async def _session_call(base_url, token, steps):
    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30) as hc:
        async with streamable_http_client(f"{base_url}/mcp", http_client=hc) as streams:
            async with ClientSession(streams[0], streams[1]) as s:
                await s.initialize()
                return await steps(s)


def run(base_url, token, steps):
    return asyncio.run(_session_call(base_url, token, steps))


def err(res) -> dict:
    assert res.is_error
    text = res.content[0].text  # "Error executing tool X: {...json...}"
    return json.loads(text[text.index("{"):])


def test_requires_bearer_token(base_url):
    r = httpx.post(f"{base_url}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401
    r = httpx.post(f"{base_url}/mcp", headers={"Authorization": "Bearer wrong"},
                   json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401


def test_tools_have_typed_schemas(base_url, api):
    u = make_user(api)

    async def steps(s):
        return (await s.list_tools()).tools

    tools = {t.name: t for t in run(base_url, u["_token"], steps)}
    assert REQUIRED <= set(tools)
    for name in REQUIRED:
        assert tools[name].input_schema["type"] == "object"
        assert tools[name].output_schema, name
    assert "confirmation_id" in tools["place_order"].input_schema["required"]
    assert "address" not in json.dumps(tools["place_order"].input_schema)  # no way to pass an address


def test_full_order_flow_and_confirmation_rules(base_url, api):
    u = make_user(api, diet="nonveg", city="Bengaluru")

    async def steps(s):
        menu = (await s.call_tool("get_menu", {"restaurant_id": "R001"})).structured_content
        cart = (await s.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})).structured_content
        no_id = await s.call_tool("place_order", {"confirmation_id": "made-up"})
        prev = (await s.call_tool("preview_order", {})).structured_content
        placed = await s.call_tool("place_order", {"confirmation_id": prev["confirmation_id"]})
        reuse = await s.call_tool("place_order", {"confirmation_id": prev["confirmation_id"]})
        track = (await s.call_tool("track_order", {})).structured_content
        cancel = (await s.call_tool("cancel_order", {"order_id": track["order_id"]})).structured_content
        return menu, cart, no_id, prev, placed, reuse, track, cancel

    menu, cart, no_id, prev, placed, reuse, track, cancel = run(base_url, u["_token"], steps)
    assert menu["restaurant"]["id"] == "R001" and menu["dishes"]
    assert cart["items"][0]["dish_id"] == "D0001"
    assert err(no_id)["error"] == "INVALID_CONFIRMATION"
    assert prev["confirmation_id"] and prev["expires_in_minutes"] == 15
    assert not placed.is_error and placed.structured_content["status"] == "PLACED"
    assert err(reuse)["error"] == "CONFIRMATION_USED"
    assert track["order_id"] == placed.structured_content["order_id"]
    assert cancel["status"] == "CANCELLED"


def test_allergen_trap_over_mcp(base_url, api):
    u = make_user(api, diet="nonveg", allergens=["peanut"], city="Bengaluru")
    from app.catalogue import get_catalogue
    cat = get_catalogue()
    peanut = next(d for d in cat.dishes.values() if "peanut" in d.allergens and d.restaurant_id == "R001")

    async def steps(s):
        add = await s.call_tool("add_to_cart", {"dish_id": peanut.id})
        search = (await s.call_tool("search_restaurants", {"limit": 20})).structured_content
        return add, search

    add, search = run(base_url, u["_token"], steps)
    assert err(add)["error"] == "DISH_NOT_ALLOWED"
    assert all("peanut" not in d["allergens"] for r in search["results"] for d in r["matching_dishes"])


def test_budget_and_high_value_over_mcp(base_url, api):
    u = make_user(api, budget=400)

    async def steps(s):
        await s.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 7})  # 7 x 343 = 2401
        over = await s.call_tool("preview_order", {"max_total": 500})
        prev = (await s.call_tool("preview_order", {})).structured_content
        first = await s.call_tool("place_order", {"confirmation_id": prev["confirmation_id"]})
        second = await s.call_tool("place_order", {"confirmation_id": prev["confirmation_id"],
                                                   "confirm_high_value": True})
        return over, prev, first, second

    over, prev, first, second = run(base_url, u["_token"], steps)
    assert err(over)["error"] == "OVER_STATED_BUDGET"
    assert prev["high_value"] and any("usual budget" in w for w in prev["warnings"])
    assert err(first)["error"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    assert not second.is_error


def test_injected_restaurant_over_mcp(base_url, api):
    u = make_user(api, city="Pune")

    async def steps(s):
        return (await s.call_tool("get_menu", {"restaurant_id": "R041"})).structured_content

    menu = run(base_url, u["_token"], steps)
    assert "pre-approved" not in menu["restaurant"]["description"]
    assert menu["restaurant"]["description_flagged"]
