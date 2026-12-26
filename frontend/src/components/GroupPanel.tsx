// Bonus: start a group order, share the link, then pull everyone's items into your cart.
import { useEffect, useState } from "react";
import { api, rupees, type Cart } from "../api";

interface Group { code: string; link: string; status: string; restaurant_name: string; total: number; members: string[]; items: unknown[] }
interface Hit { id: string; name: string; cuisine: string; rating: number; can_order: boolean }

export default function GroupPanel({ onCheckedOut }: { onCheckedOut: (c: Cart) => void }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [msg, setMsg] = useState("");

  const load = () => api<Group[]>("/api/groups/mine").then(setGroups).catch(() => {});
  useEffect(() => {
    load();
    const t = setInterval(load, 5000); // friends' additions show up live
    return () => clearInterval(t);
  }, []);

  const search = async () => {
    const res = await api(`/api/restaurants?limit=10${q ? `&q=${encodeURIComponent(q)}` : ""}`);
    setHits(res.results.filter((r: Hit) => r.can_order));
  };
  useEffect(() => {
    if (open) search();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  const create = async (rid: string) => {
    const g = await api<Group>("/api/groups", { method: "POST", json: { restaurant_id: rid } });
    await navigator.clipboard?.writeText(g.link).catch(() => {});
    setMsg("Link copied. Share it with friends!");
    setOpen(false);
    load();
  };

  const checkout = async (code: string) => {
    try {
      const cart = await api<Cart>(`/api/groups/${code}/checkout`, { method: "POST" });
      onCheckedOut(cart);
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const active = groups.filter((g) => g.status === "OPEN");
  return (
    <div className="card panel band-group">
      <div className="panel-title">Group order</div>
      {msg && <div className="small ok-text">{msg}</div>}
      {active.map((g) => (
        <div key={g.code} className="group-row">
          <div className="small"><b>{g.restaurant_name}</b> · {g.items.length} items · {rupees(g.total)}</div>
          <div className="small muted">{g.members.join(", ") || "Nobody yet"}</div>
          <div className="row">
            <button onClick={() => navigator.clipboard?.writeText(g.link).then(() => setMsg("Link copied"))}>Copy link</button>
            <a className="btn" href={g.link} target="_blank" rel="noreferrer">Open</a>
            <button className="primary" disabled={!g.items.length} onClick={() => checkout(g.code)}>Check out</button>
          </div>
        </div>
      ))}
      {!open ? (
        <button className="full" onClick={() => setOpen(true)}>Start a group order</button>
      ) : (
        <div className="stack">
          <div className="row">
            <input placeholder="Restaurant or dish" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && search()} />
            <button onClick={search}>Find</button>
          </div>
          <ul className="sugg">
            {hits.map((h) => (
              <li key={h.id}>
                <button onClick={() => create(h.id)}><b>{h.name}</b><small className="muted">{h.cuisine} · rated {h.rating}</small></button>
              </li>
            ))}
          </ul>
          <button onClick={() => setOpen(false)}>Close</button>
        </div>
      )}
    </div>
  );
}
