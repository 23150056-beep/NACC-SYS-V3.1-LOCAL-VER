import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { wakeServer } from '../api/client';
import { requestSignInCode, verifySignInCode } from '../api/auth';
import { firstError } from '../utils/errors';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { Button, FormField, Input, PasswordInput, Alert, Icon } from '../ui';
import AuthLayout, { AuthLink } from '../components/AuthLayout';
import PasswordChangeGate from '../components/PasswordChangeGate';
import CodeEntry from '../components/auth/CodeEntry';
import StepIndicator from '../components/auth/StepIndicator';
import { linkButtonStyle, useCountdown } from '../components/auth/codeHelpers';
import AccountSetup from './login/AccountSetup';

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

export default function Login() {
  const { user, login, signInWithTokens } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  // One answer for the code, password and forced-password-change doors.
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
  // 'email'    - the default door: type an address, get a code
  // 'code'     - type the code
  // 'setup'    - a new account picks its role and adds its details
  // 'password' - the ISA's and older accounts' form
  // 'help'     - "resets are admin-issued" info panel
  // 'forced'   - the just-logged-in account has a temporary password to replace
  const [view, setView] = useState('email');
  // The error toasts this page raised for sign-in attempts. A new attempt or a
  // success clears them, so an old failure is never shown beside the outcome.
  const failureToasts = useRef([]);
  const clearFailures = () => {
    failureToasts.current.forEach((id) => toast.dismiss(id));
    failureToasts.current = [];
  };
  const failed = (message) => { failureToasts.current.push(toast.error(message)); };

  // Wake the server while the person types, so their sign-in finds it up.
  useEffect(() => { wakeServer(); }, []);

  // The temporary-password card is up because THIS tab signed in. If the
  // session is signed out from another tab meanwhile, user goes null and there
  // is nothing left to change the password of: back to the form.
  useEffect(() => {
    if (view === 'forced' && !user) setView('password');
  }, [view, user]);

  const welcome = (u, firstTime = false) => {
    clearFailures();
    toast.success(`${firstTime ? 'Welcome' : 'Welcome back'}, ${u?.first_name || u?.fullname || 'there'}`);
    navigate(after);
  };

  const sendCode = async (isResend = false) => {
    setError('');
    clearFailures();
    if (isResend) setResending(true); else setBusy(true);
    try {
      const data = await requestSignInCode(email.trim());
      // The answer is the same for every address, so it is shown as given.
      setNote(data?.detail || 'If that address has an account, a sign-in code is on its way to it.');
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

  const submitEmail = (e) => {
    e.preventDefault();
    if (!busy && email.trim()) sendCode(false);
  };

  const submitCode = async (e) => {
    e.preventDefault();
    if (busy || code.length !== 6) return;
    setError('');
    clearFailures();
    setBusy(true);
    try {
      const data = await verifySignInCode(email.trim(), code);
      if (data?.state === 'setup_required') {
        setTicket(data.setup_ticket);
        setView('setup');
        return;
      }
      welcome(signInWithTokens(data));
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
    setError('');
    clearFailures();
    setBusy(true);
    try {
      const u = await login(email, password);
      if (u?.must_change_password) {
        // Do not enter the app yet — the account was issued a temporary
        // password and must set its own before anything else works.
        setView('forced');
        return;
      }
      welcome(u);
    } catch (err) {
      if (err.response?.status === 429) {
        const message = err.response.data?.detail || 'Too many failed login attempts. Try again later.';
        setError(message);
        failed(message);
      } else if (err.response?.status === 401 && ['unknown_role', 'no_role'].includes(err.response.data?.code)
                 && err.response.data?.detail) {
        // Raised only AFTER the password was accepted (LoginSerializer.get_token),
        // so its sentence tells nothing to someone who does not know the password.
        setError(err.response.data.detail);
        failed(err.response.data.detail);
      } else {
        setError('Invalid username or password.');
        failed('Sign-in failed. Check your credentials.');
      }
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
        // The change ends the session, so the way on is the sign-in form -
        // not this card, which stayed up after the change went through. The
        // email stays filled in; the temporary password no longer works.
        onSignedOut={() => { setPassword(''); setError(''); setView('password'); }}
      />
    );
  }

  const heading = {
    email: 'Log in to your account',
    code: 'Enter your code',
    setup: 'Set up your account',
    password: 'Sign in with a password',
    help: 'Need a password reset?',
  }[view];

  const subheading = {
    email: 'We will email a 6-digit code to your Gmail.',
    code: 'Check your Gmail inbox (and Spam).',
    setup: 'Choose your role and add your details. You only do this once.',
    help: 'Password resets are handled by your administrator.',
  }[view] || '';

  // Where a slow sign-in speaks (SlowSignIn, above). The links stay in the
  // flow and give the box its height; the note lies over them in the same
  // grid cell, and the links are hidden rather than removed while signing in,
  // so nothing changes size at the click or at 3 s. The live region is pinned
  // to the top of the cell so that, empty, it never lies over the links.
  const footer = (view === 'email' || view === 'password')
    ? (
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)' }}>
        <div style={{ gridArea: '1 / 1', visibility: busy ? 'hidden' : 'visible' }}>
          No account yet? <AuthLink to="/signup">Sign up with Gmail</AuthLink>
        </div>
        <div role="status" aria-live="polite" style={{ gridArea: '1 / 1', alignSelf: 'start' }}>
          {busy && <SlowSignIn />}
        </div>
      </div>
    )
    : (
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 }}>
        {view === 'code' && (
          <div>
            No code? A new address has to sign up first.{' '}
            <AuthLink to="/signup">Sign up with Gmail</AuthLink>
          </div>
        )}
        <button type="button"
                onClick={() => { setTicket(null); setCode(''); setError(''); setView('email'); }}
                style={linkButtonStyle}>
          ← Back to sign in
        </button>
      </div>
    );

  const stack = { marginTop: 'clamp(12px, 2vh, 22px)', display: 'flex', flexDirection: 'column' };
  const errorBox = error && (
    <div role="alert" aria-live="assertive">
      <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert>
    </div>
  );

  return (
    <AuthLayout title={heading} heading={heading} subheading={subheading} footer={footer}>
      {view === 'email' && (
        <div className="racco-auth-stack" style={stack}>
          <StepIndicator steps={['Email', 'Code']} current={1} />
          {errorBox}
          <form onSubmit={submitEmail} className="racco-auth-stack"
                style={{ display: 'flex', flexDirection: 'column' }}>
            <FormField label="Gmail address">
              <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                     placeholder="name@gmail.com" leading={<Icon name="mail" size={16} />}
                     autoComplete="username" required />
            </FormField>
            <Button type="submit" variant="primary" size="lg" fullWidth
                    style={{ height: 'clamp(42px, 5.8vh, 50px)' }}
                    disabled={busy || !email.trim()}
                    iconRight={busy ? null : <Icon name="arrow-right" size={18} />}>
              {busy ? 'Sending code…' : 'Send code'}
            </Button>
          </form>
          <button type="button" onClick={() => { setError(''); setView('password'); }}
                  style={{ ...linkButtonStyle, alignSelf: 'center' }}>
            ISA or older account? Sign in with a password
          </button>
        </div>
      )}

      {view === 'code' && (
        <div className="racco-auth-stack" style={stack}>
          <StepIndicator steps={['Email', 'Code']} current={2} />
          <CodeEntry
            email={email.trim()} code={code} onCode={setCode} onSubmit={submitCode}
            busy={busy} error={error} wait={wait} resending={resending} note={note}
            onResend={() => sendCode(true)}
            onChangeEmail={() => { setCode(''); setError(''); setNote(''); setView('email'); }}
            submitLabel="Sign in" busyLabel="Checking…"
          />
          {busy && <div role="status" aria-live="polite" style={{ fontSize: 13, color: 'var(--text-muted)' }}><SlowSignIn /></div>}
        </div>
      )}

      {view === 'setup' && (
        <div className="racco-auth-stack" style={stack}>
          <AccountSetup
            ticket={ticket} email={email.trim()}
            onDone={(data) => { setTicket(null); welcome(signInWithTokens(data), true); }}
            onExpired={(message) => { setTicket(null); setError(message); setView('email'); }}
          />
        </div>
      )}

      {view === 'password' && (
        <div className="racco-auth-stack" style={stack}>
          {errorBox}
          <form onSubmit={submit} className="racco-auth-stack"
                style={{ display: 'flex', flexDirection: 'column' }}>
            <FormField label="Username">
              <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                     placeholder="you@racco1.gov.ph" leading={<Icon name="user" size={16} />}
                     autoComplete="username" required />
            </FormField>
            {/* Caps Lock is the commonest cause of a password that
                "stopped working", and a masked field hides the evidence.
                The handlers sit on this wrapper rather than on <Input>:
                Input spreads its extra props AFTER its own onBlur, so an
                onBlur passed in would replace the one that clears the focus
                ring and leave every field lit up. keyup and focusout both
                bubble, so the wrapper sees them either way. */}
            <div onKeyUp={(e) => setCapsLock(e.getModifierState?.('CapsLock') || false)}
                 onBlur={() => setCapsLock(false)}>
              <FormField label="Password">
                <PasswordInput
                  value={password}
                  onChange={(e) => setPassword(e.target.value.replace(/\s/g, ''))}
                  placeholder="••••••••"
                  autoComplete="current-password"
                  required
                />
              </FormField>
              {capsLock && (
                <div role="status" style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 8, fontSize: 12.5, fontWeight: 600, color: 'var(--warning-700)' }}>
                  <Icon name="arrow-big-up" size={15} /> Caps Lock is on.
                </div>
              )}
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: -6 }}>
              <button type="button" onClick={() => { setError(''); setView('help'); }}
                      style={{ ...linkButtonStyle, fontSize: 12.5 }}>Forgot password?</button>
            </div>
            <Button type="submit" variant="primary" size="lg" fullWidth
                    style={{ height: 'clamp(42px, 5.8vh, 50px)' }}
                    disabled={busy} iconRight={busy ? null : <Icon name="arrow-right" size={18} />}>
              {busy ? 'Logging in…' : 'Log In'}
            </Button>
          </form>
          <button type="button" onClick={() => { setError(''); setView('email'); }}
                  style={{ ...linkButtonStyle, alignSelf: 'center' }}>
            Use an emailed code instead
          </button>
        </div>
      )}

      {view === 'help' && (
        <div className="racco-auth-stack" style={stack}>
          <Alert tone="info" icon={<Icon name="info" size={18} />}>
            There is no self-service reset. Ask your administrator for a temporary
            password, log in with it, and you will be asked to set a new password
            of your own before continuing.
          </Alert>
          <Button type="button" variant="secondary" size="lg" fullWidth
                  style={{ height: 'clamp(42px, 5.8vh, 50px)' }}
                  onClick={() => setView('password')}>← Back to log in</Button>
        </div>
      )}
    </AuthLayout>
  );
}
