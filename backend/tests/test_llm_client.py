"""GroqLLM stream parsing without a network: a fake OpenAI-compatible client feeds chunks."""

import asyncio
from types import SimpleNamespace as NS

import pytest

from app.agent import llm as llm_mod
from app.config import settings


def chunk(content=None, tool=None, usage=None):
    tcs = None
    if tool:
        idx, tid, name, args = tool
        tcs = [NS(index=idx, id=tid, function=NS(name=name, arguments=args))]
    choices = [] if usage else [NS(delta=NS(content=content, tool_calls=tcs))]
    return NS(choices=choices, usage=usage, x_groq=None, model_extra={})


class FakeCompletions:
    def __init__(self, fail_first_with=None):
        self.calls = []
        self.fail_first_with = fail_first_with

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail_first_with and len(self.calls) == 1:
            err = Exception(self.fail_first_with)
            err.status_code = 400
            raise err

        async def gen():
            yield chunk(content="Looking ")
            yield chunk(content="now.")
            yield chunk(tool=(0, "call_a", "search_restaurants", '{"query": '))
            yield chunk(tool=(0, None, None, '"dosa"}'))
            yield chunk(tool=(1, "call_b", "view_cart", "{}"))
            yield chunk(usage={"prompt_tokens": 120, "completion_tokens": 30})

        return gen()


@pytest.fixture()
def groq(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    g = llm_mod.GroqLLM(model="openai/gpt-oss-120b", fallback="")
    return g


def test_stream_assembles_text_tool_calls_and_usage(groq):
    fake = FakeCompletions()
    groq.client = NS(chat=NS(completions=fake))
    seen = []

    async def on_text(d):
        seen.append(d)

    res = asyncio.run(groq.complete([{"role": "user", "content": "hi"}], [{"type": "function"}], on_text))
    assert "".join(seen) == "Looking now." == res.content
    assert [(c.id, c.name, c.args()) for c in res.tool_calls] == [
        ("call_a", "search_restaurants", {"query": "dosa"}), ("call_b", "view_cart", {})]
    assert res.prompt_tokens == 120 and res.completion_tokens == 30
    assert fake.calls[0]["extra_body"] == {"reasoning_effort": "low"}
    assert fake.calls[0]["stream_options"] == {"include_usage": True}


def test_unsupported_param_is_dropped_and_retried(groq):
    fake = FakeCompletions(fail_first_with="Error 400: property 'stream_options' is unsupported")
    groq.client = NS(chat=NS(completions=fake))
    res = asyncio.run(groq.complete([{"role": "user", "content": "hi"}], [], None))
    assert res.content == "Looking now."
    assert "stream_options" in fake.calls[0] and "stream_options" not in fake.calls[1]
    assert "tools" not in fake.calls[1]  # no tools -> no tools/tool_choice sent


def test_cost_estimate():
    assert llm_mod.cost_usd(1_000_000, 0) == llm_mod.PROVIDERS[settings.llm_provider]["price_in"]


def test_gemini_thought_signature_is_kept(monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    g = llm_mod.OpenAICompatLLM(provider="gemini")
    sig = {"google": {"thought_signature": "abc"}}

    class C:
        calls = []

        async def create(self, **kw):
            C.calls.append(kw)

            async def gen():
                tc = NS(index=0, id="c1", function=NS(name="view_cart", arguments="{}"), model_extra={"extra_content": sig})
                yield NS(choices=[NS(delta=NS(content=None, tool_calls=[tc]))], usage=None, x_groq=None, model_extra={})
            return gen()

    g.client = NS(chat=NS(completions=C()))
    res = asyncio.run(g.complete([{"role": "user", "content": "hi"}], [{"type": "function"}]))
    assert res.tool_calls[0].extra == sig
    assert C.calls[0]["extra_body"] == {"reasoning_effort": "low"}
    assert g.model == "gemini-3.5-flash-lite"


# ------------------------------------------------------------------ D47: Groq first, Gemini as the fallback

class RateLimited(Exception):
    def __init__(self, msg, retry_after=None):
        super().__init__(msg)
        self.status_code = 429
        self.response = NS(headers={"retry-after": str(retry_after)} if retry_after else {})


class Scripted:
    """A fake provider: raises the given errors first, then answers 'ok'. Records what it was sent."""

    def __init__(self, errors=()):
        self.errors, self.calls = list(errors), []

    async def create(self, **kw):
        self.calls.append(kw)
        if self.errors:
            raise self.errors.pop(0)

        async def gen():
            yield chunk(content="ok")
        return gen()


@pytest.fixture()
def chain(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    llm_mod._cooldown.clear()
    g = llm_mod.OpenAICompatLLM(provider="groq")
    yield g
    llm_mod._cooldown.clear()


HISTORY = [{"role": "user", "content": "cart?"},
           {"role": "assistant", "content": None,
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "view_cart", "arguments": "{}"}}]},
           {"role": "tool", "tool_call_id": "c1", "content": "CART empty"}]


def test_chain_order_is_groq_then_gemini(chain):
    assert chain.steps == [("groq", "openai/gpt-oss-120b"), ("groq", "openai/gpt-oss-20b"),
                           ("gemini", "gemini-3.5-flash-lite"), ("gemini", "gemini-3.5-flash")]


def test_daily_limit_falls_back_to_gemini_with_signed_history(chain):
    daily = "Rate limit reached for model on tokens per day (TPD): Limit 100, Used 100. Please try again in 7m"
    groq, gem = Scripted([RateLimited(daily), RateLimited(daily)]), Scripted()
    chain.client, chain._others["gemini"] = NS(chat=NS(completions=groq)), NS(chat=NS(completions=gem))
    res = asyncio.run(chain.complete(HISTORY, [{"type": "function"}]))
    assert res.content == "ok" and res.model == "gemini-3.5-flash-lite" and res.rate_limit_wait_ms == 0
    assert [c["model"] for c in groq.calls] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]  # no waiting, no retries
    sent = gem.calls[0]["messages"][1]["tool_calls"][0]
    assert sent["extra_content"] == llm_mod.GEMINI_SKIP_SIGNATURE  # Gemini rejects unsigned history (tested live)
    assert "extra_content" not in HISTORY[1]["tool_calls"][0]  # the stored conversation is not changed

    # Next message: the exhausted Groq models are skipped straight away.
    res = asyncio.run(chain.complete(HISTORY, []))
    assert res.model == "gemini-3.5-flash-lite" and len(groq.calls) == 2


def test_long_wait_moves_on_short_wait_retries(chain, monkeypatch):
    slept = []

    async def fake_sleep(s):
        slept.append(s)
    monkeypatch.setattr(llm_mod.asyncio, "sleep", fake_sleep)
    groq = Scripted([RateLimited("slow down", retry_after=2), RateLimited("slow down", retry_after=45)])
    chain.client = NS(chat=NS(completions=groq))
    res = asyncio.run(chain.complete([{"role": "user", "content": "hi"}], []))
    # 2 s: waited and retried the same model; 45 s: moved to the 20b model instead of making the user wait.
    assert slept == [2.0] and res.model == "openai/gpt-oss-20b"


def test_no_chain_without_the_other_key(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert [p for p, _ in llm_mod.OpenAICompatLLM(provider="groq").steps] == ["groq", "groq"]
