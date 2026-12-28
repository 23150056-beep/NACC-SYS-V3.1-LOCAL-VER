import { useEffect, useState } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { OPENED_FROM_EMAIL, useAuth } from '../context/AuthContext';
import { Button, Icon } from '../ui';
import PasswordChangeGate from './PasswordChangeGate';
import '../pages/login/login.css';

/* What shows while the app asks the server who is signed in.

   It was a bare "Loading…" in the corner, and on the hosted demo that can
   last a minute: Render's free plan puts the API to sleep after ~15 minutes
   idle, and waking it re-runs the start-up steps before it answers. A
   minute of "Loading…" reads as broken (owner, 30 Sep 2026). So after a
   few seconds it says what is happening and that nothing is lost, and after
   a long while it offers a way to try again. A quick answer never sees any
   of it. */
function WaitingForServer() {
  const [secs, setSecs] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setSecs((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, []);
  if (secs < 3) {
    return (
      <div className="racco-sky-wash racco-auth-wash">
        <main className="racco-auth-wait-stage"><div className="racco-auth-card racco-auth-wait is-brief">Loading…</div></main>
      </div>
    );
  }
  const stuck = secs >= 75;
  return (
    <div className="racco-sky-wash racco-auth-wash">
      <main className="racco-auth-wait-stage">
        <div role="status" aria-live="polite" className="racco-auth-card racco-auth-wait">
          <span style={{ display: 'inline-flex', color: stuck ? 'var(--amber-600)' : 'var(--blue-600)', animation: stuck ? 'none' : 'racco-spin 1.1s linear infinite' }}>
            <Icon name={stuck ? 'wifi-off' : 'loader-2'} size={28} />
          </span>
          <h1 style={{ margin: 0, fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 17, color: 'var(--text-strong)' }}>
            {stuck ? 'Still waiting for the server' : 'Connecting to the server…'}
          </h1>
          <p style={{ margin: 0, fontSize: 13.5, lineHeight: 1.55, color: 'var(--text-body)' }}>
            {stuck
              ? 'It is taking longer than usual. Check your connection, then try again. You are still signed in.'
              : 'The server sleeps when nobody has used it for a while, and takes up to a minute to wake up. You are still signed in; this page carries on by itself.'}
          </p>
          <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>{secs} seconds</span>
          {stuck && (
            <Button variant="primary" onClick={() => window.location.reload()} iconLeft={<Icon name="rotate-ccw" size={16} />}>
              Try again
            </Button>
          )}
        </div>
      </main>
    </div>
  );
}

// `guest` is what a signed-out visitor sees instead of the sign-in page. Not
// after signing out here, and not in a tab an email's button opened: both ask
// to sign in. Every route keeps this element in the same place, or React would
// rebuild the shell, and with it the assistant's conversation, between pages.
export default function ProtectedRoute({ children, roles, guest = null }) {
  const { user, loading } = useAuth();
  const location = useLocation();
  const [hadUser, setHadUser] = useState(!!user);
  if (user && !hadUser) setHadUser(true);
  if (loading) return <WaitingForServer />;
  // Say where they were going, so signing in takes them there (Login.jsx). A
  // link from an email can open a tab with no session: when no other tab of
  // this browser is signed in as the person it was sent to, nothing is borrowed.
  if (!user) {
    const fromEmail = OPENED_FROM_EMAIL && location.key === 'default';
    return (!hadUser && !fromEmail && guest)
      || <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }
  // Covers the page-refresh case: /auth/me/ still reports an outstanding
  // admin-issued temporary password, so every route renders the change gate
  // instead of its normal content until it's cleared.
  if (user.must_change_password) {
    return (
      <PasswordChangeGate
        subtitle="Your password was reset by an administrator. Set a new one to continue."
      />
    );
  }
  if (roles && !roles.includes(user.role_name)) return <Navigate to="/" replace />;
  return children;
}
