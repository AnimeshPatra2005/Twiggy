import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, rupees, type Cart, type Order, type Profile } from "../api";
import CartPanel from "../components/CartPanel";
import Chat, { type ChatHandle } from "../components/Chat";
import GroupPanel from "../components/GroupPanel";
import OrderTracker from "../components/OrderTracker";
import Suggestions from "../components/Suggestions";

export default function Home({ profile, onLogout }: { profile: Profile; onLogout: () => void }) {
  const [cart, setCart] = useState<Cart | null>(null);
  const [order, setOrder] = useState<Order | null>(null);
  const chat = useRef<ChatHandle>(null);

  const refreshCart = () => api<Cart>("/api/cart").then(setCart).catch(() => {});

  useEffect(() => {
    refreshCart();
    // Show the most recent order that is still on its way.
    api<{ orders: Order[] }>("/api/orders?limit=1")
      .then((r) => r.orders[0] && !["DELIVERED", "CANCELLED"].includes(r.orders[0].status) && setOrder(r.orders[0]))
      .catch(() => {});
  }, []);

  return (
    <div className="app">
      <header className="topbar">
        <Link to="/" className="brand brand-link"><span className="logo">T</span> Twiggy <span className="genie-badge">Genie</span></Link>
        <div className="profile-pill">
          <span>Delivering to {profile.address_label}, {profile.city}</span>
          <span className="sep">·</span>
          <span>{profile.diet}</span>
          {profile.allergens.length > 0 && <><span className="sep">·</span><span>no {profile.allergens.join(", ").replace(/_/g, " ")}</span></>}
          <span className="sep">·</span>
          <span>usual {rupees(profile.default_budget)}</span>
          <Link to="/profile" className="link">Edit</Link>
        </div>
        {profile.is_guest ? (
          <div className="row-gap">
            <span className="muted small">{profile.name}</span>
            <Link to="/login" className="link">Save account / Log in</Link>
            <button onClick={() => { if (confirm("Start over as a new guest? This guest's cart and orders stay behind.")) onLogout(); }}>Start over</button>
          </div>
        ) : (
          <div className="row-gap">
            <span className="muted small">{profile.name}</span>
            <button onClick={onLogout}>Log out</button>
          </div>
        )}
      </header>
      <main className="layout">
        <section className="main-col">
          <Chat
            ref={chat}
            userId={profile.user_id}
            onCart={setCart}
            onOrder={(o) => { setOrder(o); refreshCart(); }}
            onTurnDone={refreshCart}
          />
        </section>
        <aside className="side-col">
          <OrderTracker order={order} setOrder={setOrder} onStatus={(t) => chat.current?.pushStatus(t)} />
          <CartPanel cart={cart} setCart={setCart} onPreview={() => chat.current?.send("Please preview my cart so I can confirm it.")} />
          <Suggestions onPick={(t) => chat.current?.send(t)} />
          <GroupPanel onCheckedOut={(c) => { setCart(c); chat.current?.send("I've pulled in our group order. Please preview my cart."); }} />
        </aside>
      </main>
    </div>
  );
}
