// Live cart panel: updated from Genie's tool results as they stream in, and editable by hand.
import { api, rupees, type Cart } from "../api";

const VEG_DOT: Record<string, string> = { veg: "veg", egg: "egg", nonveg: "nonveg" };

export default function CartPanel({ cart, setCart, onPreview }: { cart: Cart | null; setCart: (c: Cart) => void; onPreview: () => void }) {
  const setQty = async (dishId: string, q: number) => {
    try {
      setCart(await api<Cart>(`/api/cart/items/${dishId}`, { method: "PATCH", json: { quantity: q } }));
    } catch {
      /* ignore */
    }
  };

  return (
    <div className="card panel band-cart">
      <div className="panel-title">Cart</div>
      {!cart || cart.items.length === 0 ? (
        <p className="muted small">Empty. Tell Genie what you'd like.</p>
      ) : (
        <>
          <div className="small muted">{cart.restaurant_name}</div>
          <ul className="cart-lines">
            {cart.items.map((l) => (
              <li key={l.dish_id + l.added_by}>
                <span className={`dot ${VEG_DOT[l.veg_type]}`} title={l.veg_type} />
                <span className="grow">
                  {l.name}
                  {l.added_by && <small className="muted"> · {l.added_by}</small>}
                  <small className="muted block">Spice {l.spice_level}/5{l.allergens.length ? ` · ${l.allergens.join(", ")}` : ""}</small>
                </span>
                <span className="qty">
                  <button onClick={() => setQty(l.dish_id, l.quantity - 1)}>−</button>
                  {l.quantity}
                  <button onClick={() => setQty(l.dish_id, l.quantity + 1)}>+</button>
                </span>
                <span className="price">{rupees(l.line_total)}</span>
              </li>
            ))}
          </ul>
          <div className="cart-total">
            <span>Total</span><b>{rupees(cart.total)}</b>
          </div>
          <div className="small muted">Arrives in {cart.eta_label} · To {cart.delivering_to}</div>
          {cart.over_profile_budget && <div className="warn small">Above your usual budget of {rupees(cart.profile_budget)}</div>}
          {cart.high_value && <div className="warn small">Above ₹2,000: Genie will confirm twice</div>}
          <button className="primary full" onClick={onPreview}>Review &amp; order with Genie</button>
        </>
      )}
    </div>
  );
}
