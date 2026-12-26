import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { api, rupees, streamChat, type Cart, type ChatEvent, type Order, type Preview } from "../api";
import { browserListen, hasBrowserListen, Recorder, speak, stopSpeaking, transcribe } from "../voice";
import Markdown from "./Markdown";

type Item =
  | { kind: "user"; text: string }
  | { kind: "assistant"; text: string }
  | { kind: "tool"; id: string; name: string; args: Record<string, unknown>; ok?: boolean; summary?: string }
  | { kind: "preview"; data: Preview; live: boolean }
  | { kind: "placed"; data: Order }
  | { kind: "status"; text: string }
  | { kind: "error"; text: string };

export interface ChatHandle {
  send: (text: string) => void;
  pushStatus: (text: string) => void;
}

interface Props {
  userId: string;
  onCart: (c: Cart) => void;
  onOrder: (o: Order) => void;
  onTurnDone: () => void;
}

const TOOL_LABELS: Record<string, string> = {
  get_profile: "Read your profile", search_restaurants: "Searched restaurants", get_menu: "Opened a menu",
  add_to_cart: "Added to cart", update_cart_item: "Updated cart", clear_cart: "Cleared cart", view_cart: "Checked cart",
  preview_order: "Prepared preview", place_order: "Placed order", track_order: "Tracked order",
  cancel_order: "Cancelled order", order_history: "Looked at past orders", get_suggestions: "Got suggestions",
};

// What a failed tool call really means, so the trace never says "Placed order" when nothing was placed.
const FAIL_LABELS: Record<string, string> = {
  place_order: "Order not placed yet", add_to_cart: "Not added to cart", preview_order: "Couldn't prepare preview",
  cancel_order: "Couldn't cancel", update_cart_item: "Cart not updated",
};

const EXAMPLES = [
  "Order something spicy under ₹300 that arrives in 30 minutes",
  "Kuch teekha khilao, veg, 250 ke andar",
  "What's good right now?",
  "My usual, please",
];

function argText(args: Record<string, unknown>) {
  const s = Object.entries(args).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(", ");
  return s.length > 90 ? s.slice(0, 90) + "…" : s;
}

const Chat = forwardRef<ChatHandle, Props>(function Chat({ userId, onCart, onOrder, onTurnDone }, ref) {
  const convKey = `twiggy_conv_${userId}`;
  const [items, setItems] = useState<Item[]>([]);
  const [convId, setConvId] = useState<string | null>(() => localStorage.getItem(convKey));
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [voiceOut, setVoiceOut] = useState(false);
  const [recording, setRecording] = useState(false);
  const [lastStats, setLastStats] = useState<any>(null);
  const recorder = useRef<Recorder | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  // Restore the conversation after a reload.
  useEffect(() => {
    if (!convId) return;
    api(`/api/chat/${convId}`)
      .then((c) => setItems(c.messages.map((m: any): Item =>
        m.role === "tool" ? { kind: "tool", id: Math.random().toString(), name: m.name, args: m.args, ok: m.ok, summary: m.summary }
          : { kind: m.role === "user" ? "user" : "assistant", text: m.content })))
      .catch(() => { localStorage.removeItem(convKey); setConvId(null); });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Braces matter: newer Chrome returns a Promise from scrollIntoView, and an effect must not return one.
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [items]);

  const update = (fn: (xs: Item[]) => Item[]) => setItems((xs) => fn([...xs]));

  const send = async (text: string) => {
    const msg = text.trim();
    if (!msg || busy) return;
    stopSpeaking();
    setInput("");
    setBusy(true);
    // Any earlier preview card is no longer actionable once the user sends something.
    update((xs) => [...xs.map((x) => (x.kind === "preview" ? { ...x, live: false } : x)), { kind: "user", text: msg }]);
    let replyText = "";
    let lastKind: Item["kind"] | null = null;
    const handle = (e: ChatEvent) => {
      if (e.type === "conversation") {
        setConvId(e.id);
        localStorage.setItem(convKey, e.id);
      } else if (e.type === "text") {
        replyText += e.delta;
        const continuing = lastKind === "assistant";
        update((xs) => {
          const last = xs[xs.length - 1];
          // Replace (never mutate) the last bubble: React may run this updater twice in dev mode.
          if (continuing && last?.kind === "assistant") xs[xs.length - 1] = { ...last, text: last.text + e.delta };
          else xs.push({ kind: "assistant", text: e.delta });
          return xs;
        });
        lastKind = "assistant";
      } else if (e.type === "tool_call") {
        update((xs) => [...xs, { kind: "tool", id: e.id, name: e.name, args: e.args }]);
        lastKind = "tool";
      } else if (e.type === "tool_result") {
        update((xs) => xs.map((x) => (x.kind === "tool" && x.id === e.id ? { ...x, ok: e.ok, summary: e.summary } : x)));
        if (e.ok && e.data) {
          if (["add_to_cart", "update_cart_item", "clear_cart", "view_cart"].includes(e.name)) onCart(e.data);
          if (e.name === "preview_order") update((xs) => [...xs, { kind: "preview", data: e.data, live: true }]);
          if (e.name === "place_order" || e.name === "cancel_order") onOrder(e.data);
          if (e.name === "place_order") update((xs) => [...xs, { kind: "placed", data: e.data }]);
        }
        lastKind = "tool";
      } else if (e.type === "done") {
        setLastStats(e.stats);
        if (!e.pending_confirmation) update((xs) => xs.map((x) => (x.kind === "preview" ? { ...x, live: false } : x)));
      } else if (e.type === "error") {
        update((xs) => [...xs, { kind: "error", text: e.message }]);
      }
    };
    try {
      await streamChat(msg, convId, handle);
    } catch (err: any) {
      handle({ type: "error", message: err.message || "Network error" });
    } finally {
      setBusy(false);
      onTurnDone();
      if (voiceOut && replyText) speak(replyText);
    }
  };

  useImperativeHandle(ref, () => ({
    send,
    pushStatus: (text: string) => update((xs) => [...xs, { kind: "status", text }]),
  }));

  const newChat = () => {
    localStorage.removeItem(convKey);
    setConvId(null);
    setItems([]);
    setLastStats(null);
  };

  // Voice input: Gradium (via our backend) when configured, otherwise the browser's speech recognition.
  const [gradium, setGradium] = useState<boolean | null>(null);
  useEffect(() => {
    api("/api/voice/status").then((s) => setGradium(!!s.gradium)).catch(() => setGradium(false));
  }, []);

  const mic = async () => {
    const note = (text: string) => update((xs) => [...xs, { kind: "error", text }]);
    if (!gradium) {
      if (!hasBrowserListen()) return note("Voice input needs the Gradium key on the server, or Chrome/Edge speech recognition.");
      if (recording) return;
      setRecording(true);
      try {
        const text = await browserListen();
        if (text) send(text);
      } catch {
        note("Didn't catch that. Try again?");
      } finally {
        setRecording(false);
      }
      return;
    }
    if (recording) {
      setRecording(false);
      const blob = await recorder.current!.stop();
      setInput("…transcribing");
      try {
        const text = await transcribe(blob);
        setInput("");
        if (text) send(text);
        else note("Didn't catch that. Try again?");
      } catch {
        setInput("");
        note("Voice service had a problem; please type or try again.");
      }
      return;
    }
    try {
      recorder.current = new Recorder();
      await recorder.current.start();
      setRecording(true);
    } catch {
      note("Microphone permission is needed for voice ordering.");
    }
  };

  return (
    <div className="chat">
      <div className="chat-head">
        <div><b>Genie</b> <span className="muted">· your ordering assistant</span></div>
        <div className="row">
          <button className={`toggle ${voiceOut ? "on" : ""}`} title="Read replies aloud" onClick={() => { setVoiceOut((v) => !v); stopSpeaking(); }}>
            Read aloud: {voiceOut ? "On" : "Off"}
          </button>
          <button onClick={newChat} title="Start a new conversation">New chat</button>
        </div>
      </div>
      <div className="messages">
        {items.length === 0 && (
          <div className="empty">
            <h3>What are you hungry for?</h3>
            <p className="muted">Say it the way you'd tell a friend. Genie knows your diet, allergies, budget and address.</p>
            <div className="chips">
              {EXAMPLES.map((ex) => <button key={ex} className="chip" onClick={() => send(ex)}>{ex}</button>)}
            </div>
          </div>
        )}
        {items.map((it, i) => {
          if (it.kind === "user") return <div key={i} className="bubble user">{it.text}</div>;
          if (it.kind === "assistant") return <div key={i} className="bubble bot"><Markdown text={it.text} /></div>;
          if (it.kind === "status") return <div key={i} className="status-line">{it.text}</div>;
          if (it.kind === "error") return <div key={i} className="error">{it.text}</div>;
          if (it.kind === "tool")
            return (
              <details key={i} className={`tool ${it.ok === undefined ? "running" : it.ok ? "ok" : "fail"}`}>
                <summary>
                  <span className="tool-dot" />
                  {it.ok === false ? FAIL_LABELS[it.name] || `${TOOL_LABELS[it.name] || it.name} (failed)` : TOOL_LABELS[it.name] || it.name}
                  <code>{it.name}({argText(it.args)})</code>
                </summary>
                {it.summary && <pre>{it.summary}</pre>}
              </details>
            );
          if (it.kind === "placed") {
            const o = it.data;
            return (
              <div key={i} className="placed-card">
                <div className="card-band ok">Order placed · {o.restaurant_name}</div>
                <div>{o.items.map((l) => `${l.quantity} × ${l.name}`).join(", ")} · <b>{rupees(o.total)}</b></div>
                <div className="preview-meta"><span>Deliver to</span><b>{o.delivering_to}</b><span>Arriving in</span><b>{o.eta_label}</b></div>
                <div className="muted small">Order {o.order_id} · live tracking is in the panel on the right.</div>
              </div>
            );
          }
          const p = it.data;
          return (
            <div key={i} className={`preview ${it.live ? "" : "stale"}`}>
              <div className="card-band">Order preview · {p.restaurant_name}</div>
              <ul>
                {p.items.map((l) => <li key={l.dish_id + l.added_by}>{l.quantity} × {l.name}{l.added_by ? ` (${l.added_by})` : ""}<span>{rupees(l.line_total)}</span></li>)}
              </ul>
              <div className="preview-total">Total <b>{rupees(p.total)}</b></div>
              <div className="preview-meta"><span>Deliver to</span><b>{p.delivering_to}</b><span>Arrives in</span><b>{p.eta_label}</b></div>
              {p.warnings.map((w) => <div key={w} className="warn-box">{w}</div>)}
              {it.live && (
                <div className="row-end">
                  <button onClick={() => inputRef.current?.focus()}>Change something</button>
                  {/* The card appears mid-turn; a click while Genie is still replying would be dropped, so wait. */}
                  <button className="primary" disabled={busy} title={busy ? "Genie is still writing…" : ""}
                          onClick={() => send("yes")}>{busy ? "Genie is still writing…" : "Yes, place it"}</button>
                </div>
              )}
            </div>
          );
        })}
        {busy && <div className="typing"><span /><span /><span /></div>}
        <div ref={bottom} />
      </div>
      {lastStats && (
        <div className="stats muted">
          {lastStats.tool_calls} tool calls · {(lastStats.latency_ms / 1000).toFixed(1)}s · {lastStats.prompt_tokens + lastStats.completion_tokens} tokens
        </div>
      )}
      <form className="composer" onSubmit={(e) => { e.preventDefault(); send(input); }}>
        <button type="button" className={`icon mic ${recording ? "rec" : ""}`} onClick={mic} title="Speak your order">
          {recording ? "Stop" : "Speak"}
        </button>
        <textarea
          ref={inputRef}
          rows={1}
          value={input}
          placeholder={recording ? "Listening… press Stop when done" : "e.g. paneer biryani for two, under ₹600"}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }}
        />
        <button className="primary" disabled={busy || !input.trim()}>Send</button>
      </form>
    </div>
  );
});

export default Chat;
