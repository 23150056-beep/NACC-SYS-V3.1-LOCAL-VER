import { useEffect, useState } from 'react';
import { Alert, Button, FormField, Icon, Input } from '../ui';
import AuthLayout, { AuthLink } from '../components/AuthLayout';
import CodeEntry from '../components/auth/CodeEntry';
import StepIndicator from '../components/auth/StepIndicator';
import { GMAIL_PROBLEM, looksLikeGmail, useCountdown } from '../components/auth/codeHelpers';
import { wakeServer } from '../api/client';
import { confirmSignup, startSignup } from '../api/auth';
import { firstError } from '../utils/errors';

/* Signing up needs a Gmail address and nothing else.
 *
 * A six-digit code is mailed to it; typing the code creates the account. No
 * password, no name, no role - those come on the first sign-in (Login's set-up
 * step), so there is nothing here to claim a role with. The server answers
 * "a code is on its way" for any Gmail address, taken or not, so this page can
 * never be used to find out who has an account.
 */
export default function Signup() {
  // 'email' | 'code' | 'done'
  const [step, setStep] = useState('email');
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [wait, startWait] = useCountdown();

  useEffect(() => { wakeServer(); }, []);

  const send = async (isResend = false) => {
    setError('');
    if (!looksLikeGmail(email)) { setError(GMAIL_PROBLEM); return; }
    if (isResend) setResending(true); else setBusy(true);
    try {
      const data = await startSignup(email.trim());
      setNote(data?.detail || 'A code is on its way. Check your inbox (and Spam).');
      setCode('');
      startWait();
      setStep('code');
    } catch (err) {
      setError(firstError(err.response?.data, 'The code could not be sent. Try again.'));
    } finally {
      setBusy(false);
      setResending(false);
    }
  };

  const confirm = async (e) => {
    e.preventDefault();
    if (busy || code.length !== 6) return;
    setError('');
    setBusy(true);
    try {
      await confirmSignup(email.trim(), code);
      setStep('done');
    } catch (err) {
      setError(firstError(err.response?.data, 'That code did not work. Ask for a new one.'));
    } finally {
      setBusy(false);
    }
  };

  const current = step === 'email' ? 1 : step === 'code' ? 2 : 3;
  const heading = step === 'done' ? 'Account created' : 'Sign up with Gmail';
  const subheading = {
    email: 'Enter your Gmail address. We will email you a code to confirm it.',
    code: 'Enter the code we sent to your Gmail.',
    done: 'Sign in to finish setting up.',
  }[step];

  return (
    <AuthLayout
      title="Sign up" heading={heading} subheading={subheading}
      footer={<>Already have an account? <AuthLink to="/login">Sign in</AuthLink></>}
    >
      <div className="racco-auth-stack"
           style={{ marginTop: 'clamp(12px, 2vh, 22px)', display: 'flex', flexDirection: 'column' }}>
        <StepIndicator steps={['Email', 'Code', 'Done']} current={current} />

        {step === 'email' && (
          <form onSubmit={(e) => { e.preventDefault(); if (!busy) send(false); }}
                className="racco-auth-stack" style={{ display: 'flex', flexDirection: 'column' }}>
            {error && (
              <div role="alert" aria-live="assertive">
                <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert>
              </div>
            )}
            <FormField label="Gmail address" hint="Must be a real Gmail address you can open: the code goes there.">
              <Input type="email" value={email} onChange={(e) => { setEmail(e.target.value); setError(''); }}
                     placeholder="name@gmail.com" autoComplete="email"
                     leading={<Icon name="mail" size={16} />} required />
            </FormField>
            <Button type="submit" variant="primary" size="lg" fullWidth
                    style={{ height: 'clamp(42px, 5.8vh, 50px)' }}
                    disabled={busy || !email.trim()}
                    iconRight={busy ? null : <Icon name="arrow-right" size={18} />}>
              {busy ? 'Sending…' : 'Send code'}
            </Button>
          </form>
        )}

        {step === 'code' && (
          <CodeEntry
            email={email.trim()} code={code} onCode={setCode} onSubmit={confirm}
            busy={busy} error={error} wait={wait} resending={resending} note={note}
            onResend={() => send(true)}
            onChangeEmail={() => { setStep('email'); setCode(''); setError(''); setNote(''); }}
            submitLabel="Confirm" busyLabel="Confirming…"
          />
        )}

        {step === 'done' && (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', textAlign: 'center',
                        gap: 12, padding: 'clamp(16px, 3vh, 26px) 20px', background: 'var(--blue-50)',
                        border: '1px solid var(--blue-100)', borderRadius: 'var(--radius-lg)' }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                           width: 'clamp(42px, 5.6vh, 52px)', height: 'clamp(42px, 5.6vh, 52px)',
                           borderRadius: '50%', background: 'var(--surface)', color: 'var(--success-600)' }}>
              <Icon name="check" size={24} />
            </span>
            <div role="status" style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 17, color: 'var(--text-strong)' }}>
              Account created
            </div>
            <p style={{ margin: 0, fontSize: 13.5, lineHeight: 1.6, color: 'var(--text-body)', maxWidth: 320 }}>
              Sign in to finish setting up: you will choose your role and add your details.
            </p>
            <AuthLink to={`/login?email=${encodeURIComponent(email.trim())}`}>Go to sign in</AuthLink>
          </div>
        )}
      </div>
    </AuthLayout>
  );
}
