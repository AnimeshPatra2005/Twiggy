// The first-order form (D2): filled once, then Genie reads address, diet, allergens and budget from the profile.
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, type Profile } from "../api";

type Places = Record<string, { label: string }[]>;
const DIETS = [
  { v: "veg", l: "Vegetarian", d: "No egg, meat or fish" },
  { v: "eggetarian", l: "Eggetarian", d: "Veg + egg, no meat or fish" },
  { v: "jain", l: "Jain", d: "Only dishes marked Jain-friendly" },
  { v: "nonveg", l: "Non-veg", d: "Anything" },
];
const ALLERGENS = ["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"];

export default function ProfilePage({ profile, onSaved }: { profile: Profile; onSaved: (p: Profile) => void }) {
  const [places, setPlaces] = useState<Places>({});
  const [name, setName] = useState(profile.name);
  const [city, setCity] = useState(profile.city);
  const [label, setLabel] = useState(profile.address_label);
  const [line, setLine] = useState("");
  const [diet, setDiet] = useState(profile.diet);
  const [allergens, setAllergens] = useState<string[]>(profile.allergens);
  const [budget, setBudget] = useState(profile.default_budget);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  useEffect(() => {
    api<Places>("/api/meta/places").then(setPlaces).catch(() => {});
  }, []);

  const toggle = (a: string) => setAllergens((xs) => (xs.includes(a) ? xs.filter((x) => x !== a) : [...xs, a]));

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      const p = await api<Profile>("/api/me/profile", {
        method: "PUT",
        json: { name, city, address_label: label, address_line: line || undefined, diet, allergens, default_budget: budget },
      });
      onSaved(p);
    } catch (err: any) {
      setError(err.message);
    }
  };

  return (
    <div className="glass-page">
      <Link to="/" className="glass-mark">TWIGGY</Link>
      <form className="glass-card profile-card stack" onSubmit={save}>
        <h2>{profile.onboarded ? "Your profile" : "One quick form before your first order"}</h2>
        {profile.is_guest && !profile.onboarded && (
          <p className="muted small">
            You're <b>{profile.name}</b>, a guest. No email or password is needed.{" "}
            <Link to="/login" className="link">Log in to a saved account</Link>
          </p>
        )}
        <p className="muted">Genie uses this for every order, so it never has to ask again. Address and total are always shown before ordering.</p>
        <label>Name<input value={name} onChange={(e) => setName(e.target.value)} /></label>
        <div className="row2">
          <label>
            City
            <select value={city} onChange={(e) => { setCity(e.target.value); setLabel(places[e.target.value]?.[0]?.label || ""); }}>
              {Object.keys(places).map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
          <label>
            Area
            <select value={label} onChange={(e) => setLabel(e.target.value)}>
              {(places[city] || []).map((p) => <option key={p.label}>{p.label}</option>)}
            </select>
          </label>
        </div>
        <label>Flat / street (optional)<input value={line} onChange={(e) => setLine(e.target.value)} placeholder="12B, Lake View Apts" /></label>
        <fieldset>
          <legend>Diet</legend>
          <div className="diet-grid">
            {DIETS.map((d) => (
              <label key={d.v} className={`pill-option ${diet === d.v ? "on" : ""}`}>
                <input type="radio" name="diet" checked={diet === d.v} onChange={() => setDiet(d.v)} />
                <b>{d.l}</b><small>{d.d}</small>
              </label>
            ))}
          </div>
        </fieldset>
        <fieldset>
          <legend>Allergies (Genie will never add these)</legend>
          <div className="chips">
            {ALLERGENS.map((a) => (
              <button type="button" key={a} className={`chip ${allergens.includes(a) ? "on" : ""}`} onClick={() => toggle(a)}>
                {a.replace("_", " ")}
              </button>
            ))}
          </div>
        </fieldset>
        <label>
          Usual budget per order (₹) <small className="muted">a soft limit: Genie warns above it</small>
          <input type="number" min={50} max={100000} value={budget} onChange={(e) => setBudget(Number(e.target.value))} />
        </label>
        {error && <div className="error">{error}</div>}
        <div className="row-end">
          {profile.onboarded && <button type="button" onClick={() => navigate("/app")}>Cancel</button>}
          <button className="primary">Save</button>
        </div>
      </form>
    </div>
  );
}
