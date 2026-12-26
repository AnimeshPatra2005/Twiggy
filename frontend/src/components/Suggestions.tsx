// Bonus: time-of-day + weather suggestions, already filtered for the user's diet and allergies.
import { useEffect, useState } from "react";
import { api, rupees } from "../api";

interface Sugg {
  reason: string;
  weather: { temperature_c: number; raining: boolean } | null;
  suggestions: { restaurant_name: string; dish_name: string; price: number; eta_label: string | null }[];
}

export default function Suggestions({ onPick }: { onPick: (text: string) => void }) {
  const [s, setS] = useState<Sugg | null>(null);
  useEffect(() => {
    api<Sugg>("/api/suggestions").then(setS).catch(() => {});
  }, []);
  if (!s || s.suggestions.length === 0) return null;
  return (
    <div className="card panel band-sugg">
      <div className="panel-title">
        Suggested for now {s.weather && <span className="panel-sub">{Math.round(s.weather.temperature_c)}°C{s.weather.raining ? ", raining" : ""}</span>}
      </div>
      <div className="small muted">{s.reason}</div>
      <ul className="sugg">
        {s.suggestions.slice(0, 4).map((x) => (
          <li key={x.restaurant_name + x.dish_name}>
            <button onClick={() => onPick(`Order ${x.dish_name} from ${x.restaurant_name}`)}>
              <b>{x.dish_name}</b>
              <small className="muted">{x.restaurant_name} · {rupees(x.price)}{x.eta_label ? ` · ${x.eta_label}` : ""}</small>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
