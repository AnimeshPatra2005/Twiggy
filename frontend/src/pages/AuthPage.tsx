import { useState } from "react";
import { Link } from "react-router-dom";
import { api, type Profile } from "../api";

type TokenRes = { token: string; user: Profile };

/** Optional (D43). Everyone starts as a guest; here a guest can save the account with an email and password
 *  (keeping profile, cart and orders), or log in to an account saved earlier. */
export default function AuthPage({ profile, onAuthed }: { profile: Profile; onAuthed: (res: TokenRes) => void }) {
  const canSave = profile.is_guest;
  const [mode, setMode] = useState<"save" | "login">(canSave ? "save" : "login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const res =
        mode === "save"
          ? await api<TokenRes>("/api/auth/claim", { method: "POST", json: { email, password, name } })
          : await api<TokenRes>("/api/auth/login", { method: "POST", json: { email, password } });
      onAuthed(res);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="auth-wrap">
      <div className="card auth-card">
        <div className="brand big">
          <span className="logo">T</span> Twiggy <span className="genie-badge">Genie</span>
        </div>
        <p className="muted">
          {canSave
            ? `You're using Twiggy as ${profile.name}. No account is needed. Save one only if you want to come back to it from another browser.`
            : "Log in to an account you saved earlier."}
        </p>
        {canSave && (
          <div className="tabs">
            <button className={mode === "save" ? "active" : ""} onClick={() => setMode("save")} type="button">Save my account</button>
            <button className={mode === "login" ? "active" : ""} onClick={() => setMode("login")} type="button">Log in</button>
          </div>
        )}
        <form onSubmit={submit} className="stack">
          {mode === "save" && (
            <label>Name (optional)<input value={name} onChange={(e) => setName(e.target.value)} placeholder="Asha" /></label>
          )}
          <label>Email<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <label>
            Password
            <input type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          {mode === "login" && canSave && (
            <p className="muted small">Logging in switches to that account; this guest's cart stays with the guest.</p>
          )}
          {error && <div className="error">{error}</div>}
          <button className="primary" disabled={busy}>
            {busy ? "…" : mode === "save" ? "Save account (keeps your cart and orders)" : "Log in"}
          </button>
        </form>
        <Link to={profile.onboarded ? "/" : "/profile"} className="link">Continue {canSave ? "as guest" : ""}</Link>
      </div>
    </div>
  );
}
