// G3: live order tracking. Status changes arrive over Server-Sent Events and are also pushed into the chat.
import { useEffect, useRef } from "react";
import { api, rupees, watchOrder, type Order } from "../api";

const STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const LABEL: Record<string, string> = {
  PLACED: "Placed", ACCEPTED: "Accepted", PREPARING: "Preparing", OUT_FOR_DELIVERY: "On the way", DELIVERED: "Delivered",
  CANCELLED: "Cancelled",
};
const CHAT_TEXT: Record<string, string> = {
  ACCEPTED: "The restaurant accepted your order.",
  PREPARING: "Your food is being prepared.",
  OUT_FOR_DELIVERY: "Your order is out for delivery.",
  DELIVERED: "Delivered. Enjoy your meal.",
  CANCELLED: "Order cancelled.",
};

export default function OrderTracker({ order, setOrder, onStatus }: {
  order: Order | null; setOrder: (o: Order) => void; onStatus: (text: string) => void;
}) {
  const lastStatus = useRef<string | null>(null);

  useEffect(() => {
    if (!order || order.status === "DELIVERED" || order.status === "CANCELLED") return;
    lastStatus.current = order.status;
    return watchOrder(order.order_id, (o) => {
      if (o.status !== lastStatus.current) {
        lastStatus.current = o.status;
        if (CHAT_TEXT[o.status]) onStatus(CHAT_TEXT[o.status]);
      }
      setOrder(o);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [order?.order_id]);

  if (!order) return null;
  const idx = STAGES.indexOf(order.status);

  const cancel = async () => {
    try {
      const o = await api<Order>(`/api/orders/${order.order_id}/cancel`, { method: "POST" });
      setOrder(o);
      onStatus(CHAT_TEXT.CANCELLED);
    } catch (e: any) {
      onStatus(`Couldn't cancel: ${e.message}`);
    }
  };

  return (
    <div className="card panel band-order">
      <div className="panel-title">Your order</div>
      <div className="small">{order.restaurant_name} · {rupees(order.total)}</div>
      <div className="small muted">Arrives in {order.eta_label} · To {order.delivering_to}</div>
      {order.status === "CANCELLED" ? (
        <div className="warn small">Cancelled</div>
      ) : (
        <ol className="stages">
          {STAGES.map((s, i) => (
            <li key={s} className={i < idx ? "done" : i === idx ? "now" : ""}>{LABEL[s]}</li>
          ))}
        </ol>
      )}
      {order.can_cancel && <button className="full" onClick={cancel}>Cancel order</button>}
    </div>
  );
}
