// Public page friends open from the shared link: no login needed, just a name (and their own diet/allergies).
import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { api, rupees, type Profile } from "../api";

interface MenuDish { id: string; name: string; price: number; veg_type: string; jain_friendly: boolean; spice_level: number; allergens: string[] }
interface Group {
  code: string; status: string; restaurant_name: string; cuisine: string; total: number; members: string[];
  items: { item_id: string; name: string; quantity: number; line_total: number; added_by: string }[];
  menu: MenuDish[];
}
const ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"];
const fits = (d: MenuDish, diet: string, allergens: string[]) =>
  !d.allergens.some((a) => allergens.includes(a)) &&
  (diet === "nonveg" || (diet === "eggetarian" && d.veg_type !== "nonveg") || (diet === "veg" && d.veg_type === "veg") ||
    (diet === "jain" && d.jain_friendly));

export default function GroupPage({ profile }: { profile: Profile | null }) {
  const { code = "" } = useParams();
  const [g, setG] = useState<Group | null>(null);
  const [error, setError] = useState("");
  const [name, setName] = useState(() => localStorage.getItem("twiggy_guest_name") || profile?.name || "");
  const [diet, setDiet] = useState(profile?.diet || "nonveg");
  const [allergens, setAllergens] = useState<string[]>(profile?.allergens || []);

  const load = () => api<Group>(`/api/groups/${code}`).then(setG).catch((e) => setError(e.message));
  useEffect(() => {
    load();
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [code]);

  const menu = useMemo(() => (g?.menu || []).filter((d) => fits(d, diet, allergens)), [g, diet, allergens]);

  const add = async (dishId: string) => {
    setError("");
    if (!name.trim()) return setError("Enter your name first so everyone knows who added what.");
    localStorage.setItem("twiggy_guest_name", name.trim());
    try {
      setG({ ...(await api<Group>(`/api/groups/${code}/items`, { method: "POST", json: { name, dish_id: dishId, diet, allergens } })), menu: g!.menu });
    } catch (e: any) {
      setError(e.message);
    }
  };

  const remove = async (itemId: string) => {
    try {
      await api(`/api/groups/${code}/items/${itemId}?name=${encodeURIComponent(name)}`, { method: "DELETE" });
      load();
    } catch (e: any) {
      setError(e.message);
    }
  };

  if (!g) return <div className="center">{error || "Loading group order…"}</div>;
  const open = g.status === "OPEN";

  return (
    <div className="group-page">
      <header className="topbar">
        <div className="brand"><span className="logo">T</span> Twiggy <span className="genie-badge">Group order</span></div>
      </header>
      <div className="group-grid">
        <section className="card">
          <h2>{g.restaurant_name}</h2>
          <p className="muted">{g.cuisine} · {open ? "Add what you'd like. The organiser places the order." : "This group order is closed."}</p>
          {open && (
            <div className="stack">
              <div className="row2">
                <label>Your name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Ravi" /></label>
                <label>
                  Your diet
                  <select value={diet} onChange={(e) => setDiet(e.target.value)}>
                    <option value="nonveg">Non-veg</option><option value="eggetarian">Eggetarian</option>
                    <option value="veg">Vegetarian</option><option value="jain">Jain</option>
                  </select>
                </label>
              </div>
              <div className="chips">
                {ALLERGENS.map((a) => (
                  <button key={a} type="button" className={`chip ${allergens.includes(a) ? "on" : ""}`}
                    onClick={() => setAllergens((xs) => (xs.includes(a) ? xs.filter((x) => x !== a) : [...xs, a]))}>
                    no {a.replace("_", " ")}
                  </button>
                ))}
              </div>
            </div>
          )}
          {error && <div className="error">{error}</div>}
          <ul className="menu">
            {menu.map((d) => (
              <li key={d.id}>
                <span className={`dot ${d.veg_type}`} />
                <span className="grow">{d.name}<small className="muted block">Spice {d.spice_level}/5{d.allergens.length ? ` · ${d.allergens.join(", ")}` : ""}</small></span>
                <span className="price">{rupees(d.price)}</span>
                {open && <button onClick={() => add(d.id)}>Add</button>}
              </li>
            ))}
          </ul>
          <p className="muted small">Showing only dishes that fit your diet and allergies ({menu.length} of {g.menu.length}).</p>
        </section>
        <aside className="card panel band-group">
          <div className="panel-title">Shared cart</div>
          {g.items.length === 0 ? <p className="muted small">Nothing yet.</p> : (
            <ul className="cart-lines">
              {g.items.map((i) => (
                <li key={i.item_id}>
                  <span className="grow">{i.quantity} × {i.name}<small className="muted block">{i.added_by}</small></span>
                  <span className="price">{rupees(i.line_total)}</span>
                  {open && i.added_by === name.trim() && <button className="small-btn" onClick={() => remove(i.item_id)}>Remove</button>}
                </li>
              ))}
            </ul>
          )}
          <div className="cart-total"><span>Total</span><b>{rupees(g.total)}</b></div>
          <div className="small muted">{g.members.join(", ")}</div>
        </aside>
      </div>
    </div>
  );
}
