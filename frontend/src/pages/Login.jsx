import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { wakeServer } from '../api/client';
import { requestSignInCode, verifySignInCode, savePassword } from '../api/auth';
import { firstError } from '../utils/errors';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { Button, FormField, Input, PasswordInput, Alert, Icon } from '../ui';
import AuthLayout from '../components/AuthLayout';
import PasswordChangeGate from '../components/PasswordChangeGate';
import CodeEntry from '../components/auth/CodeEntry';
import { useCountdown } from '../components/auth/codeHelpers';
import PasswordFields, { passwordLooksValid } from '../components/auth/PasswordFields';
import AccountSetup from './login/AccountSetup';
import './login/login.css';

// What the sign-in says when it takes a while. On the hosted demo the server
// sleeps when nobody has used it for a while and waking it takes up to a
// minute, so a button that says "Logging in…" for twenty seconds reads as
// broken. It takes the place of the footer links, which are no use mid
// sign-in, and is cut to their size: two centred lines of the same type. The
// card is centred, so anything that changes its height moves the fields, and
// the button slid out from under the pointer of someone waiting on it - which
// is also why it is not a boxed notice under the button, nor a reserved box
// that would make every sign-in's card taller for a note most never see.
//
// SlowSignIn is mounted only while a sign-in is in progress: its clock starts
// with the attempt and it is gone the moment the request settles, so a quick
// answer never sees it. The region it speaks through is mounted before any of
// that, so the sentence is announced when it appears. The seconds stay out of
// what a screen reader is told - a count every second is noise.
const SLOW_SIGN_IN_AFTER = 3;

function SlowSignIn() {
  const [secs, setSecs] = useState(0);
  useEffect(() => {
    const started = Date.now();
    const t = setInterval(() => setSecs(Math.floor((Date.now() - started) / 1000)), 500);
    return () => clearInterval(t);
  }, []);
  if (secs < SLOW_SIGN_IN_AFTER) return null;
  return (
    <>
      <div>
        <span style={{ display: 'inline-flex', width: 14, height: 14, marginRight: 6,
                       verticalAlign: 'middle', color: 'var(--blue-600)',
                       animation: 'racco-spin 1.1s linear infinite' }}>
          <Icon name="loader-2" size={14} />
        </span>
        Waking the server (up to a minute)
      </div>
      <div>
        Keep this page open<span aria-hidden="true"> · {secs} s</span>
      </div>
    </>
  );
}

// Where a successful sign-in goes. ProtectedRoute sends a signed-out visitor
// here with the address they asked for (`state.from`). A button in an email
// opens a tab with no session; it borrows one from a signed-in tab of this
// browser when there is one (AuthContext), and when there is not - or the one
// open is somebody else's - the tab lands here, and without this every such
// sign-in would end on the Dashboard. This page never borrows: it is where a
// person signs in as themselves, so the form is always reachable. Only a path
// inside this app is followed: a single leading "/", nothing a browser could
// read as another site ("//host", and "/\host", which it treats the same way)
// and never the sign-in page itself, which would sign them in and leave them
// looking at the form.
function returnPath(from) {
  if (typeof from !== 'string' || !from.startsWith('/')) return '/';
  if (from.startsWith('//') || from.startsWith('/\\') || from.startsWith('/login')) return '/';
  return from;
}

// Which way this browser last signed in. Only the word is kept, never the
// address: the card then opens on the method the person actually uses.
const METHOD_KEY = 'nacc-signin-method';
const rememberedMethod = () => {
  try { return localStorage.getItem(METHOD_KEY) === 'password' ? 'password' : null; } catch { return null; }
};
const rememberMethod = (which) => {
  try { localStorage.setItem(METHOD_KEY, which); } catch { /* storage may be blocked */ }
};

const NO_MATCH = "That email and password don't match. Never made a password? Use Email me a code instead.";

export default function Login() {
  const { user, login, signInWithTokens } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const after = returnPath(useLocation().state?.from);
  // "Go to sign in" after sign-up carries the address, so it is not retyped.
  const [searchParams] = useSearchParams();
  const [email, setEmail] = useState(searchParams.get('email') || '');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [capsLock, setCapsLock] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [resending, setResending] = useState(false);
  const [note, setNote] = useState('');
  const [wait, startWait] = useCountdown();
  // Held in memory only, between a correct code and the set-up form.
  const [ticket, setTicket] = useState(null);
  // "Forgot password?" is the same code request, remembered: after the code
  // the person is asked for a new password instead of going straight in.
  const [reset, setReset] = useState(false);
  const [resetTicket, setResetTicket] = useState(null);
  const [newPw, setNewPw] = useState({ password: '', confirm: '' });
  const [newPwErrors, setNewPwErrors] = useState({});
  // 'email'  - the one card: email, password, or "email me a code"
  // 'code'   - type the code
  // 'setup'  - a new account picks its role and adds its details
  // 'newpw'  - signed in after a forgotten password; make a new one (or skip)
  // 'forced' - the just-logged-in account has a temporary password to replace
  const [view, setView] = useState('email');
  // null: the person has not chosen yet, so the card shows only the email and
  // the two ways on. 'password': the password field is open under it.
  const [method, setMethod] = useState(rememberedMethod);
  const emailRef = useRef(null);
  const passwordRef = useRef(null);
  // Set by a click on "Use password" (or a remembered choice with the address
  // already filled in), so focus moves only then and never steals the email
  // field's autofocus on a plain load.
  const focusPassword = useRef(method === 'password' && !!searchParams.get('email'));
  const failureToasts = useRef([]);
  const clearFailures = () => {
    failureToasts.current.forEach((id) => toast.dismiss(id));
    failureToasts.current = [];
  };
  const failed = (message) => { failureToasts.current.push(toast.error(message)); };

  useEffect(() => { wakeServer(); }, []);

  // The field is revealed by CSS, so it only becomes focusable after this
  // render; wait a frame for the region to open.
  useEffect(() => {
    if (method !== 'password' || !focusPassword.current) return undefined;
    focusPassword.current = false;
    const id = requestAnimationFrame(() => passwordRef.current?.querySelector('input')?.focus());
    return () => cancelAnimationFrame(id);
  }, [method, view]);

  const choosePassword = () => {
    focusPassword.current = true;
    setMethod('password');
  };

  useEffect(() => {
    if ((view === 'forced' || view === 'newpw') && !user) setView('email');
  }, [view, user]);

  const welcome = (u, firstTime = false) => {
    clearFailures();
    toast.success(`${firstTime ? 'Welcome' : 'Welcome back'}, ${u?.first_name || u?.fullname || 'there'}`);
    navigate(after);
  };

  // An error from this card is kept until the next outcome replaces it, never
  // cleared at the click: the card would shrink under the pointer.
  const needEmail = () => {
    const message = 'Type your Gmail address above first.';
    setError(message);
    emailRef.current?.querySelector('input')?.focus();
  };

  const sendCode = async (isResend = false, asReset = reset) => {
    if (busy || resending) return;
    if (!email.trim()) { needEmail(); return; }
    clearFailures();
    if (isResend) setResending(true); else setBusy(true);
    try {
      const data = await requestSignInCode(email.trim());
      setError('');
      setReset(asReset);
      setNote(data?.detail || 'If this address can use NACC SYS, a code is on its way. Check your inbox (and Spam).');
      setCode('');
      startWait();
      setView('code');
    } catch (err) {
      const message = firstError(err.response?.data, 'The code could not be sent. Try again.');
      setError(message);
      failed(message);
    } finally {
      setBusy(false);
      setResending(false);
    }
  };

  const submitCode = async (e) => {
    e.preventDefault();
    if (busy || code.length !== 6) return;
    clearFailures();
    setBusy(true);
    try {
      const data = await verifySignInCode(email.trim(), code);
      if (data?.state === 'setup_required') {
        setTicket(data.setup_ticket);
        setError('');
        setView('setup');
        return;
      }
      const u = signInWithTokens(data);
      rememberMethod('code');
      setError('');
      if (reset && data.password_ticket) {
        setResetTicket(data.password_ticket);
        setNewPw({ password: '', confirm: '' });
        setNewPwErrors({});
        setView('newpw');
        return;
      }
      welcome(u);
    } catch (err) {
      const message = err.response?.status === 429
        ? (err.response.data?.detail || 'Too many failed attempts. Try again later.')
        : firstError(err.response?.data, 'That code did not work. Ask for a new one.');
      setError(message);
      failed(message);
    } finally {
      setBusy(false);
    }
  };

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    // Enter in the email field, before a method is chosen, asks for a code.
    if (method === null) { sendCode(false, false); return; }
    if (!email.trim() || !password) {
      setError(!email.trim() ? 'Type your Gmail address above first.' : 'Type your password, or use Email me a code instead.');
      return;
    }
    clearFailures();
    setBusy(true);
    try {
      const u = await login(email.trim(), password);
      rememberMethod('password');
      setError('');
      if (u?.must_change_password) {
        setView('forced');
        return;
      }
      welcome(u);
    } catch (err) {
      const data = err.response?.data;
      if (err.response?.status === 429) {
        const message = data?.detail || 'Too many failed login attempts. Try again later.';
        setError(message);
        failed(message);
      } else if (err.response?.status === 401 && ['unknown_role', 'no_role'].includes(data?.code) && data?.detail) {
        // Raised only AFTER the password was accepted, so it tells nothing to
        // someone who does not know the password.
        setError(data.detail);
        failed(data.detail);
      } else {
        setError(NO_MATCH);
      }
    } finally {
      setBusy(false);
    }
  };

  const saveNewPassword = async (e) => {
    e.preventDefault();
    if (busy || !passwordLooksValid(newPw.password, newPw.confirm)) return;
    setBusy(true);
    setNewPwErrors({});
    try {
      const data = await savePassword({
        new_password: newPw.password, confirm: newPw.confirm, ticket: resetTicket,
      });
      const u = signInWithTokens(data);
      setResetTicket(null);
      toast.success('Your new password is saved.');
      welcome(u);
    } catch (err) {
      const body = err.response?.data || {};
      const first = (v) => (Array.isArray(v) ? String(v[0]) : v ? String(v) : undefined);
      const fields = { password: first(body.new_password), confirm: first(body.confirm) };
      if (!fields.password && !fields.confirm) {
        fields.password = first(body.detail) || first(body.ticket) || 'The password could not be saved. Try again, or skip for now.';
      }
      setNewPwErrors(fields);
    } finally {
      setBusy(false);
    }
  };

  if (view === 'forced') {
    return (
      <PasswordChangeGate
        prefillCurrent={password}
        title="Set a new password"
        subtitle="This account has a temporary password issued by an administrator. Choose a new password to continue."
        onDone={() => { clearFailures(); toast.success('Password updated. Welcome!'); navigate(after); }}
        // The change ends the session, so the way on is the sign-in form.
        onSignedOut={() => { setPassword(''); setError(''); setView('email'); }}
      />
    );
  }

  const heading = {
    email: 'Sign in to NACC SYS',
    code: 'Enter your code',
    setup: 'Set up your account',
    newpw: 'Make a new password',
  }[view];

  const subheading = {
    email: '',
    code: '',
    setup: 'Choose your role and add your details. You only do this once.',
    newpw: 'You are signed in. A password lets you sign in without waiting for a code.',
  }[view] || '';

  const footer = view === 'email'
    ? (
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)' }}>
        {/* Two lines tall at every width: the slow-sign-in note lies over it,
            so the card does not grow under the pointer at 3 s. */}
        <div style={{ gridArea: '1 / 1', visibility: busy ? 'hidden' : 'visible', minHeight: 'calc(2 * 1.5em)' }}>
          {method === null
            ? <>New here? Choose <strong>Email me a code</strong> to set up your account.</>
            : <>New here? Use <strong>Email me a code instead</strong> to set up your account.</>}
        </div>
        <div role="status" aria-live="polite" style={{ gridArea: '1 / 1', alignSelf: 'start' }}>
          {busy && <SlowSignIn />}
        </div>
      </div>
    )
    : view === 'newpw' || view === 'code'
      ? null
      : (
        <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}>
          <button type="button" className="racco-signin-link"
                  onClick={() => { setTicket(null); setReset(false); setCode(''); setError(''); setView('email'); }}>
            ← Back to sign in
          </button>
        </div>
      );

  const errorBox = error && (
    <div role="alert" aria-live="assertive" id="racco-signin-error">
      <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert>
    </div>
  );

  return (
    <AuthLayout title={heading} heading={heading} subheading={subheading} footer={footer}>
      {view === 'email' && (
        <div className="racco-signin-stack" style={{ marginTop: 'clamp(12px, 2vh, 22px)' }}>
          <form onSubmit={submit} className="racco-signin-form" noValidate>
            <div ref={emailRef}>
              <FormField label="Email">
                <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                       placeholder="name@gmail.com" leading={<Icon name="mail" size={16} />}
                       autoComplete="username" autoFocus
                       aria-describedby={error ? 'racco-signin-error' : undefined} />
              </FormField>
            </div>
            {/* The password stays mounted while it is closed so a password
                manager can still fill it; `inert` keeps it out of the tab
                order and away from screen readers until it is opened. */}
            <div className="racco-signin-reveal" data-open={method === 'password' ? 'true' : 'false'}
                 inert={method === 'password' ? undefined : ''}
                 aria-hidden={method === 'password' ? undefined : true}>
              <div className="racco-signin-reveal-inner">
                {/* Caps Lock is the commonest cause of a password that "stopped
                    working". The handlers sit on this wrapper: Input spreads its
                    extra props after its own onBlur, so passing one in would
                    replace the one that clears the focus ring. */}
                <div ref={passwordRef}
                     onKeyUp={(e) => setCapsLock(e.getModifierState?.('CapsLock') || false)}
                     onBlur={() => setCapsLock(false)}>
                  <FormField label="Password">
                    <PasswordInput value={password}
                                   onChange={(e) => {
                                     setPassword(e.target.value);
                                     // A filled field means a password manager chose for them.
                                     if (e.target.value && method === null) setMethod('password');
                                   }}
                                   placeholder="••••••••" autoComplete="current-password"
                                   aria-describedby={error ? 'racco-signin-error' : undefined} />
                  </FormField>
                  {capsLock && (
                    <div role="status" style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 8, fontSize: 12.5, fontWeight: 600, color: 'var(--warning-700)' }}>
                      <Icon name="arrow-big-up" size={15} /> Caps Lock is on.
                    </div>
                  )}
                </div>
                <div className="racco-signin-row">
                  <button type="button" className="racco-signin-link" aria-disabled={busy || undefined}
                          onClick={() => sendCode(false, true)}>Forgot password?</button>
                </div>
              </div>
            </div>
            {method === null ? (
              <div className="racco-signin-choices">
                <Button type="submit" variant="primary" size="lg" fullWidth
                        style={{ height: 'clamp(44px, 5.8vh, 50px)', minHeight: 44 }}
                        disabled={busy} iconLeft={<Icon name="mail" size={18} />}>
                  Email me a code
                </Button>
                <Button type="button" variant="secondary" size="lg" fullWidth disabled={busy}
                        style={{ height: 'clamp(44px, 5.8vh, 50px)', minHeight: 44 }}
                        iconLeft={<Icon name="lock" size={18} />}
                        onClick={choosePassword}>
                  Use password
                </Button>
              </div>
            ) : (
              <Button type="submit" variant="primary" size="lg" fullWidth
                      style={{ height: 'clamp(44px, 5.8vh, 50px)' }}
                      disabled={busy} iconRight={busy ? null : <Icon name="arrow-right" size={18} />}>
                {busy ? 'Signing in…' : 'Sign in'}
              </Button>
            )}
          </form>
          {errorBox}
          {method === 'password' && (
            <>
              <div className="racco-signin-divider" aria-hidden="true">or</div>
              <Button type="button" variant="secondary" size="lg" fullWidth disabled={busy}
                      style={{ minHeight: 44 }}
                      iconLeft={<Icon name="mail" size={18} />}
                      onClick={() => sendCode(false, false)}>
                Email me a code instead
              </Button>
            </>
          )}
        </div>
      )}

      {view === 'code' && (
        <div className="racco-signin-stack" style={{ marginTop: 'clamp(12px, 2vh, 22px)' }}>
          <CodeEntry
            email={email.trim()} code={code} onCode={setCode} onSubmit={submitCode}
            busy={busy} error={error} wait={wait} resending={resending} note={note}
            onResend={() => sendCode(true)}
            onChangeEmail={() => { setCode(''); setError(''); setNote(''); setReset(false); setView('email'); }}
            submitLabel="Continue" busyLabel="Checking…"
          />
          {busy && <div role="status" aria-live="polite" style={{ fontSize: 13, color: 'var(--text-muted)' }}><SlowSignIn /></div>}
        </div>
      )}

      {view === 'setup' && (
        <div className="racco-signin-stack" style={{ marginTop: 'clamp(12px, 2vh, 22px)' }}>
          <AccountSetup
            ticket={ticket} email={email.trim()}
            onDone={(data) => { setTicket(null); welcome(signInWithTokens(data), true); }}
            onExpired={(message) => { setTicket(null); setError(message); setView('email'); }}
          />
        </div>
      )}

      {view === 'newpw' && (
        <form onSubmit={saveNewPassword} className="racco-signin-form" noValidate
              style={{ marginTop: 'clamp(12px, 2vh, 22px)' }}>
          <PasswordFields password={newPw.password} confirm={newPw.confirm} autoFocus
                          onPassword={(v) => { setNewPw((x) => ({ ...x, password: v })); setNewPwErrors({}); }}
                          onConfirm={(v) => { setNewPw((x) => ({ ...x, confirm: v })); setNewPwErrors({}); }}
                          errors={newPwErrors} disabled={busy} />
          <Button type="submit" variant="primary" size="lg" fullWidth
                  style={{ height: 'clamp(44px, 5.8vh, 50px)' }}
                  disabled={busy || !passwordLooksValid(newPw.password, newPw.confirm)}>
            {busy ? 'Saving…' : 'Save password'}
          </Button>
          <Button type="button" variant="secondary" size="lg" fullWidth disabled={busy}
                  style={{ minHeight: 44 }}
                  onClick={() => { setResetTicket(null); welcome(user); }}>
            Skip for now
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
