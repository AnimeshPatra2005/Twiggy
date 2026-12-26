import { useCallback, useEffect, useState } from "react";
import { Navigate, Route, Routes, useNavigate } from "react-router-dom";
import { api, getToken, setToken, type Profile } from "./api";
import AuthPage from "./pages/AuthPage";
import GroupPage from "./pages/GroupPage";
import Home from "./pages/Home";
import ProfilePage from "./pages/ProfilePage";

type TokenRes = { token: string; user: Profile };

/** D43: no login wall. A first visit (incognito too) gets a guest account automatically and goes straight to the
 *  profile form. Logging in to, or saving, a real account is optional, from /login. */
let guestStart: Promise<Profile> | null = null; // one guest per page load, even if React runs effects twice

function startGuest(): Promise<Profile> {
  guestStart ??= api<TokenRes>("/api/auth/guest", { method: "POST" })
    .then((res) => {
      setToken(res.token);
      return res.user;
    })
    .finally(() => setTimeout(() => (guestStart = null), 0));
  return guestStart;
}

export default function App() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const navigate = useNavigate();

  const loadMe = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      if (getToken()) {
        try {
          setProfile(await api<Profile>("/api/me"));
          return;
        } catch {
          setToken(null); // expired or unknown token: fall through to a fresh guest
        }
      }
      setProfile(await startGuest());
    } catch (e: any) {
      setError(e?.message || "Can't reach the Twiggy backend.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadMe();
  }, [loadMe]);

  const onAuthed = (res: TokenRes) => {
    setToken(res.token);
    setProfile(res.user);
    navigate(res.user.onboarded ? "/" : "/profile");
  };

  /** Logging out ends this session; the next visit starts as a new guest. */
  const logout = async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      /* token may already be invalid */
    }
    setToken(null);
    setProfile(null);
    await loadMe();
    navigate("/profile");
  };

  if (loading) return <div className="center muted">Loading…</div>;
  if (error || !profile)
    return (
      <div className="center stack">
        <div className="error">{error || "Something went wrong."}</div>
        <p className="muted">Is the backend running on {import.meta.env.VITE_API_URL || "http://127.0.0.1:8000"}?</p>
        <button className="primary" onClick={loadMe}>Try again</button>
      </div>
    );

  return (
    <Routes>
      <Route path="/group/:code" element={<GroupPage profile={profile} />} />
      <Route path="/login" element={<AuthPage profile={profile} onAuthed={onAuthed} />} />
      <Route
        path="/profile"
        element={<ProfilePage profile={profile} onSaved={(p) => { setProfile(p); navigate("/"); }} />}
      />
      <Route
        path="/"
        element={!profile.onboarded ? <Navigate to="/profile" /> : <Home profile={profile} onLogout={logout} />}
      />
      <Route path="*" element={<Navigate to="/" />} />
    </Routes>
  );
}
