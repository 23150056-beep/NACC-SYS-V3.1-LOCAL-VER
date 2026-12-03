import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { Button, Input, PasswordInput, FormField, Alert, Icon, ROLE_META, roleLabel } from '../ui';
import AuthLayout, { AuthLink } from '../components/AuthLayout';
import GoogleSignInButton from '../components/GoogleSignInButton';
import { useAuth } from '../context/AuthContext';
import { useConfirm } from '../context/ConfirmContext';
import { CLAIMABLE_AT_SIGNUP } from '../config/roles';
import api, { wakeServer } from '../api/client';

/* Requesting access, which is not the same as getting it.
 *
 * Whatever is submitted here becomes a PENDING account with no role and no
 * access — a request in a queue that an administrator approves. That is the
 * same thing the Google button has always done on a first sign-in, and this
 * page is the route for someone without a Google address.
 *
 * The page says so plainly rather than implying an account appears. Someone
 * who expects to be let straight in and is not will assume it failed, try
 * again, and end up with a second request in the queue.
 */

// What a person may say they are is CLAIMABLE_AT_SIGNUP. Administrator is
// absent on purpose: that account is the agency's recovery path and is created
// only by another administrator, so a public queue for it is not a queue but a
// target. The server refuses it too — the list is the explanation, not the
// enforcement.

// How long "Send a new code" stays disabled. The server allows one a minute
// (accounts/email_verification.py RESEND_SECONDS), and the sign-up's own mail
// counts as the first, so asking sooner would only be told it had been sent.
const RESEND_WAIT_SECONDS = 60;

// Mirrors Django's default validators so the form can say what is wrong
// before a round trip. The server remains the authority; this only spares
// someone a rejected submission.
function passwordProblems(pw) {
  const out = [];
  if (pw.length < 8) out.push('at least 8 characters');
  if (/^\d+$/.test(pw)) out.push('not only numbers');
  return out;
}

function strengthOf(pw) {
  if (!pw) return null;
  let score = 0;
  if (pw.length >= 8) score += 1;
  if (pw.length >= 12) score += 1;
  if (/[a-z]/.test(pw) && /[A-Z]/.test(pw)) score += 1;
  if (/\d/.test(pw)) score += 1;
  if (/[^A-Za-z0-9]/.test(pw)) score += 1;
  if (score <= 2) return { label: 'Weak', tone: 'var(--red-600)', pct: 33 };
  if (score === 3) return { label: 'Fair', tone: 'var(--amber-500)', pct: 66 };
  return { label: 'Strong', tone: 'var(--success-600)', pct: 100 };
}

export default function Signup() {
  const navigate = useNavigate();
  const confirm = useConfirm();
  const { loginWithGoogle } = useAuth();
  const [searchParams] = useSearchParams();
  const [form, setForm] = useState({
    first_name: '', last_name: '', email: '', password: '',
  });
  // Kept out of `form` and asked ABOVE both routes, because both carry it —
  // the Google button sends it too. An earlier arrangement had this as a
  // select inside the form, below the Google button, defaulting to Staff:
  // every psychologist who clicked Google first was silently filed as
  // claiming to be Staff.
  const [role, setRole] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [fieldErrors, setFieldErrors] = useState({});
  // Where the person is, as ONE value, so the screens cannot be combined into
  // one that makes no sense:
  //   form    - the request form (the Google button is here too)
  //   code    - a typed request was sent; its address is waiting to be confirmed
  //   recover - asking for the confirm step by address (/login links here with
  //             ?confirm=1, and "Not your address? Change it" lands here)
  //   waiting - the address is confirmed (or Google vouched for it) and the
  //             request waits for an administrator
  // The waiting panel is reachable only from a confirmed address or Google.
  const [step, setStep] = useState(searchParams.get('confirm') === '1' ? 'recover' : 'form');
  // Where "Back to request access" returns to from recover: the code step when
  // this tab has a request waiting for its code, else the form.
  const [recoverBack, setRecoverBack] = useState('form');
  // The address the code was mailed to, put back if they leave Change-it unused.
  const [codeEmail, setCodeEmail] = useState('');
  // The address has to be proved before an administrator can approve the
  // request — approval emails a temporary password, and an unverified address
  // is one that credential could be handed to by mistake. Until the code is
  // entered the request sits in the queue and cannot be approved, so this step
  // is not optional decoration.
  const [code, setCode] = useState('');
  const [codeError, setCodeError] = useState('');
  const [verifying, setVerifying] = useState(false);
  // Only the typed route mails a code (step 'code'). A Google request arrives
  // verified, so it goes straight to 'waiting': there is no code for it.
  const [resendNote, setResendNote] = useState('');
  const [resending, setResending] = useState(false);
  const [resendWait, setResendWait] = useState(0);
  // Wake the server while the form is being filled in; sending the request is
  // then not what wakes it.
  useEffect(() => { wakeServer(); }, []);

  // Counts the "Send a new code" lock down once a second. Above every early
  // return below, as a hook has to be.
  useEffect(() => {
    if (resendWait <= 0) return undefined;
    const t = setTimeout(() => setResendWait((n) => n - 1), 1000);
    return () => clearTimeout(t);
  }, [resendWait]);

  const set = (k) => (e) => {
    const value = k === 'password' ? e.target.value.replace(/\s/g, '') : e.target.value;
    setForm((f) => ({ ...f, [k]: value }));
    setFieldErrors((fe) => ({ ...fe, [k]: undefined }));
  };

  const problems = passwordProblems(form.password);
  const strength = strengthOf(form.password);
  const complete = form.first_name.trim() && form.last_name.trim()
    && form.email.trim() && form.password && problems.length === 0;

  const submit = async (e) => {
    e.preventDefault();
    if (!complete || busy) return;
    if (!(await confirm({
      description: 'This sends your request to an administrator, who decides whether to open an account and what it can reach.',
      confirmLabel: 'Yes, send the request',
      details: [['Name', `${form.first_name} ${form.last_name}`.trim()], ['Email', form.email.trim()],
        ['Role asked for', role ? roleLabel(role) : 'Not stated']],
    }))) return;
    setBusy(true);
    setError('');
    setFieldErrors({});
    try {
      // requested_role is optional server-side. An unanswered question is
      // sent as blank and recorded as "none stated" rather than guessed at.
      await api.post('/auth/signup/', { ...form, requested_role: role || '' });
      setResendWait(RESEND_WAIT_SECONDS);
      setStep('code');
    } catch (err) {
      const data = err.response?.data;
      if (data && typeof data === 'object' && !data.detail) {
        // Field errors from the serializer, shown against their own inputs.
        const mapped = {};
        Object.entries(data).forEach(([k, v]) => {
          mapped[k] = Array.isArray(v) ? v.join(' ') : String(v);
        });
        setFieldErrors(mapped);
        if (!Object.keys(mapped).length) setError('Please check the form and try again.');
      } else {
        setError(data?.detail || 'Could not send your request. Please try again.');
      }
    } finally {
      setBusy(false);
    }
  };

  const submitGoogle = async (credential) => {
    setError('');
    setBusy(true);
    try {
      await loginWithGoogle(credential, role);
      // An existing, approved account: Google is a sign-in as much as a
      // sign-up, and someone who lands here by mistake should just go in.
      navigate('/');
    } catch (err) {
      // 403 + pending_approval is the success case for this page — Google
      // verified them and the request is now in the queue, stated role or not.
      if (err.response?.status === 403
          && err.response?.data?.state === 'pending_approval') {
        setStep('waiting');
        return;
      }
      setError(err.response?.data?.detail
        || 'Google sign-up failed. Please try again or use the form below.');
    } finally {
      setBusy(false);
    }
  };

  const verify = async (e) => {
    e.preventDefault();
    setCodeError('');
    setVerifying(true);
    try {
      await api.post('/auth/signup/verify-email/', { email: form.email, code });
      // Somebody who came back through "Confirm your email" never saw the
      // sent-and-waiting screen, which is where a confirmed address belongs.
      setStep('waiting');
    } catch (err) {
      setCodeError(err.response?.data?.detail
        || 'That code is not right, or it has expired.');
    } finally {
      setVerifying(false);
    }
  };

  // Asks for another code. The server answers 202 with one sentence whatever
  // the address and whatever it did - it will not say whether this address has
  // applied - so that sentence is shown as it comes, and the button waits out
  // the minute either way.
  const resend = async () => {
    if (resending || resendWait > 0) return;
    setCodeError('');
    setResendNote('');
    setResending(true);
    try {
      const { data } = await api.post('/auth/signup/verify-email/resend/', { email: form.email });
      setResendNote(data?.detail || 'If that address has a request waiting to be confirmed, a code has been sent to it.');
    } catch (err) {
      setResendNote(err.response?.data?.detail || 'Could not ask for a new code. Please try again in a minute.');
    } finally {
      setResending(false);
      setResendWait(RESEND_WAIT_SECONDS);
    }
  };

  // Already applied, and asking for the confirm step by address. The server
  // never says whether an address has applied, so this only moves on; a wrong
  // address shows up as codes that never work.
  if (step === 'recover') {
    return (
      <AuthLayout
        title="Confirm your email"
        heading="Confirm your email"
        subheading="Already asked for access? Enter the address you used."
        footer={<button type="button" onClick={() => { setCodeError(''); if (recoverBack === 'code' && codeEmail) setForm((f) => ({ ...f, email: codeEmail })); setStep(recoverBack); }}
                        style={{ background: 'none', border: 'none', padding: 0, cursor: 'pointer',
                                 fontFamily: 'var(--font-sans)', fontSize: 13, fontWeight: 700,
                                 color: 'var(--blue-600)' }}>
          &larr; Back to request access
        </button>}
      >
        <form onSubmit={(e) => { e.preventDefault(); if (form.email.trim()) { setCodeError(''); setResendNote(''); setResendWait(0); setStep('code'); } }}
              className="racco-auth-stack"
              style={{ marginTop: 'clamp(12px, 2vh, 22px)', display: 'flex', flexDirection: 'column', gap: 14 }}>
          <FormField label="Email you applied with">
            <Input type="email" value={form.email} onChange={set('email')}
                   placeholder="you@racco1.gov.ph" autoComplete="email"
                   leading={<Icon name="mail" size={16} />} required />
          </FormField>
          <Button type="submit" variant="primary" fullWidth disabled={!form.email.trim()}>
            Continue
          </Button>
        </form>
      </AuthLayout>
    );
  }

  if (step === 'code') {
    return (
      <AuthLayout
        title="Confirm your email"
        heading="Confirm your email"
        subheading={`We sent a six-digit code to ${form.email}.`}
        footer={<AuthLink to="/login">Back to sign in</AuthLink>}
      >
        <form onSubmit={verify} className="racco-auth-stack"
              style={{ marginTop: 'clamp(12px, 2vh, 22px)', display: 'flex', flexDirection: 'column', gap: 14 }}>
          {codeError && (
            <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{codeError}</Alert>
          )}
          <p style={{ margin: 0, fontSize: 13.5, lineHeight: 1.6, color: 'var(--text-body)' }}>
            Your request is in the queue, but an administrator cannot approve it
            until the address is confirmed &mdash; approval sends a temporary
            password to it.
          </p>
          <FormField label="Six-digit code" required>
            <Input
              value={code} onChange={(e) => setCode(e.target.value)}
              inputMode="numeric" autoComplete="one-time-code" maxLength={6}
              placeholder="000000"
            />
          </FormField>
          <Button type="submit" variant="primary" fullWidth disabled={verifying || code.length < 6}>
            {verifying ? 'Checking…' : 'Confirm my email'}
          </Button>
          <Button type="button" variant="secondary" fullWidth
                  disabled={resending || resendWait > 0} onClick={resend}>
            {resending ? 'Sending…'
              : resendWait > 0 ? `Send a new code (${resendWait}s)` : 'Send a new code'}
          </Button>
          {resendNote && (
            <div role="status" aria-live="polite">
              <Alert tone="info" icon={<Icon name="mail" size={18} />}>{resendNote}</Alert>
            </div>
          )}
          <button type="button"
                  onClick={() => { setRecoverBack('code'); setCodeEmail(form.email); setStep('recover'); setCode(''); setCodeError(''); setResendNote(''); setResendWait(0); }}
                  style={{ background: 'none', border: 'none', padding: 0, cursor: 'pointer',
                           fontFamily: 'var(--font-sans)', fontSize: 13, fontWeight: 700,
                           color: 'var(--blue-600)', alignSelf: 'center' }}>
            Not your address? Change it
          </button>
        </form>
      </AuthLayout>
    );
  }

  if (step === 'waiting') {
    return (
      <AuthLayout
        title="Request sent"
        heading="Request sent"
        subheading="An administrator has to approve your access before you can sign in."
        footer={<AuthLink to="/login">Back to sign in</AuthLink>}
      >
        <div className="racco-auth-stack"
             style={{ marginTop: 'clamp(12px, 2vh, 22px)', display: 'flex', flexDirection: 'column' }}>
          {/* The same waiting panel the Google path shows on the sign-in page.
              Two doors, one outcome — it should look like one outcome. */}
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center',
                        textAlign: 'center', gap: 12, padding: 'clamp(16px, 3vh, 26px) 20px',
                        background: 'var(--blue-50)', border: '1px solid var(--blue-100)',
                        borderRadius: 'var(--radius-lg)' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                           width: 'clamp(42px, 5.6vh, 52px)', height: 'clamp(42px, 5.6vh, 52px)', flex: 'none', borderRadius: '50%',
                           background: 'var(--surface)', color: 'var(--blue-600)' }}>
              <Icon name="hourglass" size={24} />
            </span>
            <div style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 17, color: 'var(--text-strong)' }}>
              Waiting for approval
            </div>
            <p style={{ margin: 0, fontSize: 13.5, lineHeight: 1.6, color: 'var(--text-body)', maxWidth: 320 }}>
              Your request has been sent to the RACCO I administrator. Once they
              approve it and set your role, sign in and you will go straight in.
            </p>
          </div>
          {/* Said plainly, because the natural next move for someone who is
              not let in is to fill the form again and put a second request in
              the same queue. */}
          <div style={{ fontSize: 13, lineHeight: 1.65, color: 'var(--text-muted)', textAlign: 'center' }}>
            Nothing else is needed from you now. If it is urgent, contact your
            administrator directly — they can approve the request or create the
            account for you.
          </div>
        </div>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Request access"
      heading="Request access"
      subheading="An administrator approves every new account before first use."
      footer={<>Already have an account? <AuthLink to="/login">Sign in</AuthLink></>}
    >
      <div className="racco-auth-stack"
           style={{ marginTop: 'clamp(12px, 2vh, 22px)', display: 'flex', flexDirection: 'column' }}>
        {error && (
          <div role="alert" aria-live="assertive">
            <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert>
          </div>
        )}

        {/* Asked first because it governs both routes below. Optional: the
            server records "none stated" happily, and an administrator picks
            the real role either way. Same two cards as the Google role prompt
            on the sign-in page, so the question looks like the same question. */}
        <fieldset style={{ border: 'none', padding: 0, margin: 0, minWidth: 0 }}>
          <legend style={{ fontFamily: 'var(--font-sans)', fontWeight: 700,
                           fontSize: 'var(--text-sm)', color: 'var(--text-strong)',
                           padding: 0, marginBottom: 8 }}>
            What do you do at RACCO I?{' '}
            <span style={{ fontWeight: 600, color: 'var(--text-faint)' }}>(optional)</span>
          </legend>
          <div className="racco-auth-duo" style={{ gap: 8 }}>
            {CLAIMABLE_AT_SIGNUP.map((name) => {
              const meta = ROLE_META[name];
              const on = role === name;
              return (
                <button
                  key={name}
                  type="button"
                  className="racco-btn"
                  aria-pressed={on}
                  // Clicking the chosen one again clears it. The question is
                  // optional, and a set of buttons with no way back is not.
                  onClick={() => setRole(on ? null : name)}
                  style={{ display: 'flex', alignItems: 'center', gap: 9, padding: 'clamp(8px, 1.4vh, 11px) 12px',
                           textAlign: 'left', cursor: 'pointer', minWidth: 0,
                           background: on ? meta.soft : 'var(--surface)',
                           border: `1px solid ${on ? meta.color : 'var(--border)'}`,
                           boxShadow: on ? `inset 0 0 0 1px ${meta.color}` : 'none',
                           borderRadius: 'var(--radius-md)', transition: 'var(--transition-base)' }}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                                 width: 30, height: 30, flex: 'none', borderRadius: 'var(--radius-sm)',
                                 background: meta.soft, color: meta.color }}>
                    <Icon name={meta.icon} size={16} />
                  </span>
                  <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 14,
                                 color: 'var(--text-strong)', minWidth: 0 }}>
                    {roleLabel(name)}
                  </span>
                </button>
              );
            })}
          </div>
          <div style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)', marginTop: 6, lineHeight: 1.5 }}>
            {role
              ? ROLE_META[role].desc
              : 'A claim — an administrator decides your role.'}
          </div>
        </fieldset>

        {/* Google first, as on the sign-in page: for staff and psychologists
            it is the route most will take, and one button both registers and
            signs in. The divider underneath is the button's own, so the whole
            block — button and rule — disappears together on an agency with no
            Google client configured. */}
        <GoogleSignInButton onCredential={submitGoogle} disabled={busy}
                            dividerLabel="or request with an email" />

        <form onSubmit={submit} className="racco-auth-stack-sm"
              style={{ display: 'flex', flexDirection: 'column' }}>
          {/* No autoFocus. The browser scrolls a focused field into view on
              load, which on a short window scrolled the heading and the role
              question out of sight before anyone had read them — and the
              first thing on this page is the Google button anyway. */}
          <div className="racco-auth-duo" style={{ gap: 12 }}>
            <FormField label="First name" error={fieldErrors.first_name} style={{ minWidth: 0 }}>
              <Input value={form.first_name} onChange={set('first_name')}
                     placeholder="Maria" autoComplete="given-name" required />
            </FormField>
            <FormField label="Last name" error={fieldErrors.last_name} style={{ minWidth: 0 }}>
              <Input value={form.last_name} onChange={set('last_name')}
                     placeholder="Santos" autoComplete="family-name" required />
            </FormField>
          </div>

          <FormField label="Work email" error={fieldErrors.email}>
            <Input type="email" value={form.email} onChange={set('email')}
                   placeholder="you@racco1.gov.ph" autoComplete="email"
                   leading={<Icon name="mail" size={16} />} required />
          </FormField>

          <FormField label="Password" error={fieldErrors.password}>
            <PasswordInput
              value={form.password} onChange={set('password')}
              placeholder="••••••••"
              autoComplete="new-password"
              required
            />
          </FormField>

          {/* Says what is still missing rather than only that it is wrong. */}
          {form.password && (
            <div style={{ marginTop: -6 }}>
              <div style={{ height: 4, borderRadius: 3, background: 'var(--divider-row)', overflow: 'hidden' }}>
                <div style={{ height: '100%', width: `${strength?.pct || 0}%`,
                              background: strength?.tone, transition: 'width var(--dur-fast) var(--ease-out)' }} />
              </div>
              <div style={{ fontSize: 11.5, marginTop: 5, color: 'var(--text-muted)' }}>
                {problems.length
                  ? <>Needs {problems.join(' and ')}.</>
                  : <>Password strength: <strong style={{ color: strength?.tone }}>{strength?.label}</strong></>}
              </div>
            </div>
          )}

          <Button type="submit" variant="primary" size="lg" fullWidth
                  style={{ height: 'clamp(42px, 5.8vh, 50px)' }}
                  disabled={!complete || busy}
                  iconRight={busy ? null : <Icon name="arrow-right" size={18} />}>
            {busy ? 'Sending…' : 'Request access'}
          </Button>
        </form>

        {/* Hidden on a short window (index.css): it restates the subheading,
            so it is the first thing that can go. */}
        <div className="racco-auth-fineprint"
             style={{ fontSize: 12, lineHeight: 1.55, color: 'var(--text-faint)' }}>
          This system holds children&rsquo;s records. Requests are reviewed before
          any access is granted.
        </div>
        <button type="button" onClick={() => { setRecoverBack('form'); setStep('recover'); }}
                style={{ background: 'none', border: 'none', padding: 0, cursor: 'pointer',
                         fontFamily: 'var(--font-sans)', fontSize: 13, fontWeight: 700,
                         color: 'var(--blue-600)', alignSelf: 'center' }}>
          Already asked for access? Confirm your email
        </button>
      </div>
    </AuthLayout>
  );
}
