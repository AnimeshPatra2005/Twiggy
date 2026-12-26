"""The LLM behind Genie: any OpenAI-compatible chat API with tool calling, Groq or Gemini (D18, D30, D38).

Streams text deltas to a callback, collects tool calls, reports token usage, retries on rate limits (free tier)
and falls back along a chain (D47): the primary provider's model, its smaller model, then the other provider's
models (Groq first because it is fastest, then Gemini). A model that is out of its daily quota, or asks for a long
wait, is skipped for its cooldown instead of making the user wait.
"""

from __future__ import annotations

import asyncio
import logging
import json
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Protocol

from ..config import settings

log = logging.getLogger("twiggy.llm")


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # raw JSON string as produced by the model
    extra: dict | None = None  # provider data to send back unchanged (Gemini's thought_signature)

    def args(self) -> dict:
        try:
            out = json.loads(self.arguments or "{}")
            return out if isinstance(out, dict) else {}
        except json.JSONDecodeError:
            return {}


@dataclass
class LLMResult:
    content: str
    tool_calls: list[ToolCall]
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    rate_limit_wait_ms: int = 0  # time spent waiting out free-tier 429s before this answer
    raw_usage: dict = field(default_factory=dict)


OnText = Callable[[str], Awaitable[None]]


class LLMClient(Protocol):
    async def complete(self, messages: list[dict], tools: list[dict], on_text: OnText | None = None) -> LLMResult: ...


class LLMUnavailable(Exception):
    pass


# Defaults per provider. Prices are estimates at paid rates, for eval cost reporting only (D22): verify them on
# console.groq.com/pricing and ai.google.dev/pricing. The free tiers themselves cost nothing.
PROVIDERS: dict[str, dict] = {
    "groq": {"key": "groq_api_key", "env": "GROQ_API_KEY", "base_url": "groq_base_url",
             "model": "openai/gpt-oss-120b", "fallback": "openai/gpt-oss-20b", "price_in": 0.15, "price_out": 0.60},
    "gemini": {"key": "gemini_api_key", "env": "GEMINI_API_KEY", "base_url": "gemini_base_url",
               "model": "gemini-3.5-flash-lite", "fallback": "gemini-3.5-flash", "price_in": 0.30, "price_out": 2.50},
}


def provider_config(name: str | None = None) -> dict:
    name = (name or settings.llm_provider or "groq").lower()
    if name not in PROVIDERS:
        raise LLMUnavailable(f"Unknown LLM_PROVIDER {name!r}; use one of {sorted(PROVIDERS)}")
    return {"name": name, **PROVIDERS[name]}


# Gemini rejects tool calls in the history that carry no thought signature (tested: HTTP 400), which is what a
# conversation started on Groq has. Google's documented marker for history from another model skips that check.
GEMINI_SKIP_SIGNATURE = {"google": {"thought_signature": "skip_thought_signature_validator"}}
LONG_WAIT_S = 10.0  # a rate-limit wait longer than this moves on to the next model in the chain (if there is one)
_cooldown: dict[tuple[str, str], float] = {}  # (provider, model) -> time.monotonic() when it may be tried again


def _for_provider(messages: list[dict], provider: str) -> list[dict]:
    """Adapt the history to the provider: Gemini needs a signature on every earlier tool call; others get none."""
    out = []
    for m in messages:
        if m.get("role") == "assistant" and m.get("tool_calls"):
            calls = []
            for c in m["tool_calls"]:
                c = dict(c)
                if provider == "gemini":
                    c.setdefault("extra_content", GEMINI_SKIP_SIGNATURE)
                else:
                    c.pop("extra_content", None)
                calls.append(c)
            m = dict(m, tool_calls=calls)
        out.append(m)
    return out


def _is_daily_limit(e: Exception, wait: float | None) -> bool:
    msg = str(e).lower().replace(" ", "")
    return (wait or 0) > 60 or any(k in msg for k in ("perday", "(rpd)", "requestsperday", "tokensperday"))


def cost_usd(prompt_tokens: int, completion_tokens: int) -> float:
    """Estimated cost at paid prices (D22). The free tier itself costs nothing."""
    p = provider_config()
    pin = settings.llm_price_input_per_m or p["price_in"]
    pout = settings.llm_price_output_per_m or p["price_out"]
    return (prompt_tokens * pin + completion_tokens * pout) / 1e6


class OpenAICompatLLM:
    def __init__(self, model: str | None = None, fallback: str | None = None, provider: str | None = None,
                 chain: bool | None = None, chain_models: dict[str, tuple[str, str]] | None = None):
        """model/fallback: the primary provider's two models. chain: also fall back to the other providers (default
        LLM_CHAIN, on). chain_models: models to use per other provider (default: that provider's own defaults)."""
        p = provider_config(provider)
        key = getattr(settings, p["key"])
        from openai import AsyncOpenAI

        self.provider = p["name"]
        self.model = model or settings.llm_model or p["model"]
        fb = fallback if fallback is not None else (settings.llm_fallback_model or p["fallback"])
        self.fallback = "" if fb == "none" else fb
        self.dropped: set[str] = set()  # optional request parameters the provider turned out not to accept
        self.steps: list[tuple[str, str]] = []
        self._others: dict[str, object] = {}
        self.client = None
        if key:
            self.client = AsyncOpenAI(api_key=key, base_url=getattr(settings, p["base_url"]), max_retries=0, timeout=90)
            self.steps += [(self.provider, m) for m in dict.fromkeys([self.model, self.fallback]) if m]
        if settings.llm_chain if chain is None else chain:
            for name, other in PROVIDERS.items():
                okey = getattr(settings, other["key"])
                if name == self.provider or not okey:
                    continue
                self._others[name] = AsyncOpenAI(api_key=okey, base_url=getattr(settings, other["base_url"]),
                                                 max_retries=0, timeout=90)
                pair = (chain_models or {}).get(name) or (other["model"], other["fallback"])
                self.steps += [(name, m) for m in dict.fromkeys(pair) if m]
        if not self.steps:
            raise LLMUnavailable(f"{p['env']} is not set (LLM_PROVIDER={p['name']}) and no other provider has a key")

    def _client(self, provider: str):
        return self.client if provider == self.provider else self._others[provider]

    async def complete(self, messages, tools, on_text=None) -> LLMResult:
        now = time.monotonic()
        ready = [s for s in self.steps if _cooldown.get(s, 0) <= now]
        # Everything cooling down: still try, soonest-free first (a per-minute limit may have passed already).
        order = ready or sorted(self.steps, key=lambda s: _cooldown.get(s, 0))
        last_err: Exception | None = None
        waited = 0.0
        for i, (provider, model) in enumerate(order):
            has_next = i + 1 < len(order)
            msgs = _for_provider(messages, provider)
            for attempt in range(3):
                try:
                    res = await self._stream_once(model, msgs, tools, on_text, provider)
                    res.rate_limit_wait_ms = int(waited * 1000)
                    return res
                except Exception as e:  # noqa: BLE001 - classify below
                    last_err = e
                    status = getattr(e, "status_code", None)
                    if status == 429:  # rate limited on the free tier
                        wait = _retry_after(e)
                        if _is_daily_limit(e, wait) or (has_next and (wait or 0) > LONG_WAIT_S):
                            # Out for the day, or a long wait: don't make the user wait, use the next model.
                            _cooldown[(provider, model)] = time.monotonic() + (wait or 3600)
                            log.warning("%s %s rate-limited (wait %s s): moving to the next model", provider, model, wait)
                            break
                        wait = min(wait or (2 ** attempt) * 2, 20)
                        log.warning("%s rate limit on %s: waiting %.1fs", provider, model, wait)
                        waited += wait
                        await asyncio.sleep(wait)
                        continue
                    if status in (500, 502, 503, 504) or e.__class__.__name__ in ("APIConnectionError",
                                                                                   "APITimeoutError"):
                        await asyncio.sleep(1 + attempt)
                        continue
                    msg = str(e).lower()
                    dropped = [p for p in ("stream_options", "reasoning_effort") if p in msg and p not in self.dropped]
                    if status == 400 and dropped:
                        # The provider rejected an optional parameter: stop sending it and retry.
                        self.dropped.update(dropped)
                        continue
                    if status == 400 and "tool" in msg and attempt == 0:
                        # Malformed tool call from the model ("tool_use_failed"): one plain retry usually works.
                        continue
                    break  # other errors: try the next model
        raise LLMUnavailable(f"LLM failed: {last_err}")

    async def _stream_once(self, model, messages, tools, on_text, provider: str | None = None) -> LLMResult:
        provider = provider or self.provider
        t0 = time.perf_counter()
        extra: dict = {}
        if (model.startswith("openai/gpt-oss") or provider == "gemini") and "reasoning_effort" not in self.dropped:
            extra["reasoning_effort"] = "low"  # tool routing needs little thinking; keeps latency and tokens down
        kwargs: dict = {}
        if "stream_options" not in self.dropped:
            kwargs["stream_options"] = {"include_usage": True}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        stream = await self._client(provider).chat.completions.create(
            model=model, messages=messages, temperature=0.2, stream=True, extra_body=extra or None, **kwargs,
        )
        content: list[str] = []
        calls: dict[int, dict] = {}
        usage: dict = {}
        async for chunk in stream:
            u = getattr(chunk, "usage", None) or getattr(getattr(chunk, "x_groq", None), "usage", None)
            if u is None and isinstance(getattr(chunk, "model_extra", None), dict):
                u = (chunk.model_extra.get("x_groq") or {}).get("usage")
            if u:
                usage = u if isinstance(u, dict) else u.model_dump()
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            if delta.content:
                content.append(delta.content)
                if on_text:
                    await on_text(delta.content)
            for tc in delta.tool_calls or []:
                slot = calls.setdefault(tc.index or 0, {"id": "", "name": "", "arguments": "", "extra": None})
                ec = (getattr(tc, "model_extra", None) or {}).get("extra_content")
                if ec:
                    slot["extra"] = ec
                if tc.id:
                    slot["id"] = tc.id
                if tc.function and tc.function.name:
                    slot["name"] += tc.function.name
                if tc.function and tc.function.arguments:
                    slot["arguments"] += tc.function.arguments
        tool_calls = [ToolCall(id=c["id"] or f"call_{i}", name=c["name"], arguments=c["arguments"], extra=c["extra"])
                      for i, c in sorted(calls.items()) if c["name"]]
        return LLMResult(
            content="".join(content), tool_calls=tool_calls, model=model,
            prompt_tokens=int(usage.get("prompt_tokens") or 0), completion_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=int((time.perf_counter() - t0) * 1000), raw_usage=usage,
        )


def _retry_after(e: Exception) -> float | None:
    try:
        v = e.response.headers.get("retry-after")  # type: ignore[attr-defined]
        return float(v) if v else None
    except Exception:  # noqa: BLE001
        return None


GroqLLM = OpenAICompatLLM  # backwards-compatible name
