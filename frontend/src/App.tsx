import { useCallback, useEffect, useRef, useState } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { api, API_URL, getToken, setToken, type Profile } from "./api";
import DishBackdrop from "./components/DishBackdrop";
import AuthPage from "./pages/AuthPage";
import GroupPage from "./pages/GroupPage";
import Home from "./pages/Home";
import Landing from "./pages/Landing";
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

/** Pages drawn over the dish slideshow. The chat and group pages have their own solid background. */
const OVER_SLIDESHOW = ["/", "/profile", "/login"];

export default function App() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState("");
  const started = useRef(false);
  const navigate = useNavigate();
  const { pathname } = useLocation();

  const loadMe = useCallback(async () => {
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
    }
  }, []);

  // The landing page needs no account, so a guest is only created once the visitor goes further.
  useEffect(() => {
    if (pathname !== "/" && !started.current) {
      started.current = true;
      loadMe();
    }
  }, [pathname, loadMe]);

  const onAuthed = (res: TokenRes) => {
    setToken(res.token);
    setProfile(res.user);
    navigate(res.user.onboarded ? "/app" : "/profile");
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

  /** Renders a page once the profile is known; until then a status card over the slideshow. */
  const withProfile = (page: (p: Profile) => React.ReactElement) => {
    if (profile) return page(profile);
    return (
      <div className="glass-page">
        <div className="glass-card glass-status stack">
          {error ? (
            <>
              <div className="error">{error}</div>
              <p className="muted">Is the backend running on {API_URL}?</p>
              <button className="primary" onClick={loadMe}>Try again</button>
            </>
          ) : (
            <>
              <h2>Getting Twiggy ready</h2>
              <p className="muted">The first visit can take up to a minute while the server starts.</p>
            </>
          )}
        </div>
      </div>
    );
  };

  return (
    <Routes>
      <Route element={<DishBackdrop show={OVER_SLIDESHOW.includes(pathname) || !profile} />}>
        <Route path="/" element={<Landing />} />
        <Route
          path="/profile"
          element={withProfile((p) => (
            <ProfilePage profile={p} onSaved={(saved) => { setProfile(saved); navigate("/app"); }} />
          ))}
        />
        <Route path="/login" element={withProfile((p) => <AuthPage profile={p} onAuthed={onAuthed} />)} />
        <Route
          path="/app"
          element={withProfile((p) => (!p.onboarded ? <Navigate to="/profile" replace /> : <Home profile={p} onLogout={logout} />))}
        />
        <Route path="/group/:code" element={withProfile((p) => <GroupPage profile={p} />)} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
