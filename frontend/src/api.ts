// Small client for the Twiggy backend: auth token storage, JSON calls, and the Genie SSE stream.

export const API_URL = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") || "http://127.0.0.1:8000"; // IPv4, where uvicorn listens by default

const TOKEN_KEY = "twiggy_token";
export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

export class ApiError extends Error {
  status: number;
  code?: string;
  constructor(status: number, message: string, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

function errorMessage(body: any, fallback: string): { message: string; code?: string } {
  const d = body?.detail ?? body;
  if (typeof d === "string") return { message: d };
  if (d?.message) return { message: d.message, code: d.error };
  if (Array.isArray(d)) return { message: d.map((e: any) => e.msg).join("; ") };
  return { message: fallback };
}

export async function api<T = any>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers as Record<string, string>) };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let body = opts.body;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }
  const res = await fetch(`${API_URL}${path}`, { ...opts, headers, body });
  if (!res.ok) {
    let parsed: any = null;
    try {
      parsed = await res.json();
    } catch {
      /* not JSON */
    }
    const { message, code } = errorMessage(parsed, res.statusText);
    if (res.status === 401 && path !== "/api/auth/login") setToken(null);
    throw new ApiError(res.status, message, code);
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : (res as any)) as T;
}

// ---------------------------------------------------------------- types (mirror backend/app/schemas.py)

export interface Profile {
  user_id: string; name: string; email: string; diet: string; allergens: string[]; default_budget: number;
  city: string; delivering_to: string; address_label: string; onboarded: boolean; high_value_threshold: number;
  is_guest: boolean; // D43: started without email; can save the account later
}
export interface CartLine {
  dish_id: string; name: string; unit_price: number; quantity: number; line_total: number; spice_level: number;
  veg_type: string; allergens: string[]; added_by: string;
}
export interface Cart {
  restaurant_id: string | null; restaurant_name: string | null; items: CartLine[]; item_count: number; total: number;
  delivering_to: string; eta_label: string | null; profile_budget: number; over_profile_budget: boolean;
  high_value: boolean; note: string;
}
export interface Order {
  order_id: string; status: string; restaurant_name: string; items: CartLine[]; total: number; delivering_to: string;
  placed_at: string; eta_label: string; estimated_delivery_at: string; status_history: { status: string; at: string }[];
  can_cancel: boolean;
}
export interface Preview {
  confirmation_id: string; restaurant_name: string; items: CartLine[]; total: number; delivering_to: string;
  eta_label: string; warnings: string[]; high_value: boolean; expires_in_minutes: number;
}

// ---------------------------------------------------------------- Genie chat stream

export type ChatEvent =
  | { type: "conversation"; id: string }
  | { type: "text"; delta: string }
  | { type: "tool_call"; id: string; name: string; args: Record<string, unknown> }
  | { type: "tool_result"; id: string; name: string; ok: boolean; summary: string; data: any }
  | { type: "done"; stats: any; pending_confirmation: boolean }
  | { type: "error"; message: string };

export async function streamChat(
  message: string,
  conversationId: string | null,
  onEvent: (e: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(`${API_URL}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${getToken()}` },
    body: JSON.stringify({ message, conversation_id: conversationId }),
    signal,
  });
  if (!res.ok || !res.body) {
    let msg = res.statusText;
    try {
      msg = errorMessage(await res.json(), msg).message;
    } catch {
      /* ignore */
    }
    onEvent({ type: "error", message: msg });
    return;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      for (const line of chunk.split("\n")) {
        if (line.startsWith("data: ")) {
          try {
            onEvent(JSON.parse(line.slice(6)));
          } catch {
            /* ignore partial */
          }
        }
      }
    }
  }
}

/** G3: live order status via Server-Sent Events. EventSource can't send headers, so the token goes in the URL. */
export function watchOrder(orderId: string, onStatus: (o: Order) => void): () => void {
  const es = new EventSource(`${API_URL}/api/orders/${orderId}/stream?token=${encodeURIComponent(getToken() || "")}`);
  es.addEventListener("status", (e) => {
    const o: Order = JSON.parse((e as MessageEvent).data);
    onStatus(o);
    if (o.status === "DELIVERED" || o.status === "CANCELLED") es.close(); // don't auto-reconnect when finished
  });
  es.addEventListener("error", () => {
    /* the browser retries automatically; the stream ends itself on DELIVERED/CANCELLED */
  });
  return () => es.close();
}

export const rupees = (n: number) => `₹${n.toLocaleString("en-IN")}`;
