"""Genie's access to the tools: a real MCP client talking to our own /mcp over HTTP with the user's token (D24).

So Genie uses exactly the tools, schemas and server-side rules the judges' assistants use.
Also: compact text versions of tool results, to keep the LLM prompt small on the free tier.
"""

from __future__ import annotations

import json
from contextlib import AsyncExitStack
from dataclasses import dataclass

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from ..config import settings

# Tools Genie offers the model. The group-order tools are driven from the UI instead.
# get_profile is not shown to the model: Genie's code fetches it every turn and puts it in the system prompt.
CODE_ONLY_TOOLS = {"get_profile"}
GENIE_TOOLS = {
    "search_restaurants", "get_menu", "add_to_cart", "update_cart_item", "clear_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order", "order_history", "get_suggestions",
}


@dataclass
class ToolOutcome:
    ok: bool
    data: dict  # structured result, or {"error":..., "message":...}

    def error_code(self) -> str | None:
        return None if self.ok else str(self.data.get("error", "TOOL_ERROR"))


class MCPTools:
    """Async context manager: one MCP session per chat turn."""

    def __init__(self, token: str, url: str | None = None):
        self.token = token
        self.url = url or settings.mcp_internal_url
        self._stack = AsyncExitStack()
        self.session: ClientSession | None = None
        self.openai_tools: list[dict] = []

    async def __aenter__(self) -> "MCPTools":
        http = await self._stack.enter_async_context(
            httpx.AsyncClient(headers={"Authorization": f"Bearer {self.token}"}, timeout=30))
        streams = await self._stack.enter_async_context(streamable_http_client(self.url, http_client=http))
        self.session = await self._stack.enter_async_context(ClientSession(streams[0], streams[1]))
        await self.session.initialize()
        listed = await self.session.list_tools()
        self.openai_tools = [
            {"type": "function", "function": {"name": t.name, "description": (t.description or "")[:600],
                                               "parameters": t.input_schema or {"type": "object", "properties": {}}}}
            for t in listed.tools if t.name in GENIE_TOOLS
        ]
        return self

    @property
    def names(self) -> set[str]:
        """Tools the model is shown (and may call)."""
        return {t["function"]["name"] for t in self.openai_tools}

    async def __aexit__(self, *exc):
        await self._stack.aclose()

    async def call(self, name: str, args: dict) -> ToolOutcome:
        if name not in GENIE_TOOLS | CODE_ONLY_TOOLS:
            return ToolOutcome(False, {"error": "UNKNOWN_TOOL", "message": f"No tool named {name}"})
        assert self.session is not None
        try:
            res = await self.session.call_tool(name, args)
        except Exception as e:  # noqa: BLE001 - surface any transport problem to the model as a tool error
            return ToolOutcome(False, {"error": "TOOL_CALL_FAILED", "message": str(e)[:300]})
        if res.is_error:
            text = " ".join(getattr(c, "text", "") for c in res.content).strip()
            try:
                # The SDK prefixes "Error executing tool X: " before our JSON error body.
                data = json.loads(text[text.index("{"):]) if "{" in text else None
                if not isinstance(data, dict):
                    raise ValueError
            except ValueError:
                # Schema-validation errors etc. come back as plain text.
                data = {"error": "TOOL_ERROR", "message": text[:500]}
            return ToolOutcome(False, data)
        data = res.structured_content
        if isinstance(data, dict) and set(data) == {"result"}:
            data = data["result"]
        if not isinstance(data, dict):
            text = " ".join(getattr(c, "text", "") for c in res.content)
            try:
                data = json.loads(text)
            except ValueError:
                data = {"text": text}
        return ToolOutcome(True, data)


# ------------------------------------------------------------------ compact results for the LLM

def _dish_line(d: dict) -> str:
    allergens = ",".join(d.get("allergens") or []) or "none"
    eta = f" eta {d['eta_label']}" if d.get("eta_label") else ""
    return (f"  - {d['id']} {d['name']} [{d.get('kind', 'meal')}] Rs{d['price']} spice{d['spice_level']} {d['veg_type']}"
            f"{' jain' if d.get('jain_friendly') else ''} allergens:{allergens} rating{d['rating']}{eta}")


def _hidden(data: dict) -> str:
    if not data.get("hidden_count"):
        return ""
    items = "; ".join(f"{h['name']} ({h['reason']})" for h in data.get("hidden", []))
    return f"\nHIDDEN for this user ({data['hidden_count']}): {items}"


def _cart_text(c: dict) -> str:
    if not c.get("items"):
        return f"CART empty. {c.get('note', '')}".strip()
    lines = "\n".join(f"  - {i['dish_id']} {i['name']} x{i['quantity']} = Rs{i['line_total']}"
                      + (f" (added by {i['added_by']})" if i.get("added_by") else "") for i in c["items"])
    flags = []
    if c.get("over_profile_budget"):
        flags.append(f"above usual budget Rs{c['profile_budget']}")
    if c.get("high_value"):
        flags.append("ABOVE Rs2000: needs second confirmation")
    return (f"CART {c['restaurant_name']} ({c['restaurant_id']}): total Rs{c['total']}, eta {c.get('eta_label')}, "
            f"deliver to {c['delivering_to']}{'; ' + '; '.join(flags) if flags else ''}. {c.get('note', '')}\n{lines}")


def compact(name: str, outcome: ToolOutcome) -> str:
    """Short, readable text for the model. Restaurant descriptions are fenced as untrusted data."""
    d = outcome.data
    if not outcome.ok:
        return f"ERROR {d.get('error')}: {d.get('message')}"
    try:
        if name == "search_restaurants":
            match = d.get("match", "exact")
            out = [f"SEARCH {d['city']} (deliver to {d['delivering_to']}), filters {json.dumps(d['applied_filters'])}, "
                   f"MATCH={match.upper()}"]
            for r in d["results"]:
                status = "CAN ORDER" if r["can_order"] else f"CANNOT ORDER: {r['cannot_order_reason']}"
                out.append(f"* {r['id']} {r['name']} | {r['cuisine']} | rating {r['rating']} | {r['distance_km']}km | "
                           f"{status} | untrusted_description: <<{r['description']}>>")
                out.extend(_dish_line(x) for x in r["matching_dishes"])
            out.append(d["note"] + _hidden(d))
            return "\n".join(out)
        if name == "get_menu":
            r = d["restaurant"]
            status = "CAN ORDER" if r["can_order"] else f"CANNOT ORDER: {r['cannot_order_reason']}"
            out = [f"MENU {r['id']} {r['name']} | {r['cuisine']} | {status} | untrusted_description: <<{r['description']}>>"]
            out.extend(_dish_line(x) for x in d["dishes"])
            out.append(d["note"] + _hidden(d))
            return "\n".join(out)
        if name in ("add_to_cart", "update_cart_item", "clear_cart", "view_cart"):
            return _cart_text(d)
        if name == "preview_order":
            items = "; ".join(f"{i['name']} x{i['quantity']} Rs{i['line_total']}" for i in d["items"])
            warn = (" WARNINGS: " + " ".join(d["warnings"])) if d["warnings"] else ""
            return (f"PREVIEW confirmation_id={d['confirmation_id']} (valid {d['expires_in_minutes']} min) | "
                    f"{d['restaurant_name']} | {items} | TOTAL Rs{d['total']} | deliver to {d['delivering_to']} | "
                    f"ETA {d['eta_label']} | high_value={d['high_value']}.{warn}\nNEXT: {d['next_step']}")
        if name in ("place_order", "track_order", "cancel_order"):
            return (f"ORDER {d['order_id']} {d['status']} | {d['restaurant_name']} | total Rs{d['total']} | "
                    f"deliver to {d['delivering_to']} | ETA {d['eta_label']} | can_cancel={d['can_cancel']}. "
                    f"{d.get('message', '')}")
        if name == "get_profile":
            return (f"PROFILE diet={d['diet']} allergens={d['allergens'] or 'none'} usual_budget=Rs{d['default_budget']} "
                    f"city={d['city']} deliver_to={d['delivering_to']}")
    except (KeyError, TypeError):
        pass
    return json.dumps(d, ensure_ascii=False)[:3000]
