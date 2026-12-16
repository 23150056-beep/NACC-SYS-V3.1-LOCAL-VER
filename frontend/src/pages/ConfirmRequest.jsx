import { useEffect, useState } from 'react';
import { Alert, Button, FormField, Icon, Input } from '../ui';
import AuthLayout, { AuthLink } from '../components/AuthLayout';
import CodeEntry from '../components/auth/CodeEntry';
import { useCountdown } from '../components/auth/codeHelpers';
import { wakeServer } from '../api/client';
import { confirmOldRequest, resendOldRequestCode } from '../api/auth';
import { firstError } from '../utils/errors';

/* For somebody who asked for access with the old form, before sign-up moved to
 * Gmail. Their request is still waiting, and the ISA cannot approve it until
 * the address they typed is proved with the code mailed to it. The server
 * never says whether an address has applied, so a wrong address only shows up
 * as a code that never works. Remove this page when the old queue is empty.
 */
export default function ConfirmRequest() {
  const [step, setStep] = useState('email');   // 'email' | 'code' | 'done'
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [wait, startWait] = useCountdown();

  useEffect(() => { wakeServer(); }, []);

  const confirm = async (e) => {
    e.preventDefault();
    if (busy || code.length !== 6) return;
    setError('');
    setBusy(true);
    try {
      await confirmOldRequest(email.trim(), code);
      setStep('done');
    } catch (err) {
      setError(firstError(err.response?.data, 'That code is not right, or it has expired.'));
    } finally {
      setBusy(false);
    }
  };

  // The server answers 202 with one sentence whatever the address, so it is
  // shown as it comes and the button waits out the minute either way.
  const resend = async () => {
    if (resending || wait > 0) return;
    setError('');
    setResending(true);
    try {
      const data = await resendOldRequestCode(email.trim());
      setNote(data?.detail || 'If that address has a request waiting to be confirmed, a code has been sent to it.');
    } catch (err) {
      setNote(firstError(err.response?.data, 'Could not ask for a new code. Please try again in a minute.'));
    } finally {
      setResending(false);
      startWait();
    }
  };

  const subheading = {
    email: 'Already asked for access? Enter the address you used.',
    code: 'Enter the code we sent to that address.',
    done: 'The administrator can now review your request.',
  }[step];

  return (
    <AuthLayout
      title="Confirm your email" heading={step === 'done' ? 'Email confirmed' : 'Confirm your email'}
      subheading={subheading}
      footer={<>New here? <AuthLink to="/signup">Sign up with Gmail</AuthLink> · <AuthLink to="/login">Sign in</AuthLink></>}
    >
      <div className="racco-auth-stack"
           style={{ marginTop: 'clamp(12px, 2vh, 22px)', display: 'flex', flexDirection: 'column' }}>
        {step === 'email' && (
          <form onSubmit={(e) => { e.preventDefault(); if (email.trim()) { setError(''); setStep('code'); } }}
                className="racco-auth-stack" style={{ display: 'flex', flexDirection: 'column' }}>
            <FormField label="Email you applied with">
              <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)}
                     autoComplete="email" leading={<Icon name="mail" size={16} />} required />
            </FormField>
            <Button type="submit" variant="primary" size="lg" fullWidth
                    style={{ height: 'clamp(42px, 5.8vh, 50px)' }} disabled={!email.trim()}>
              Continue
            </Button>
          </form>
        )}

        {step === 'code' && (
          <CodeEntry
            email={email.trim()} code={code} onCode={setCode} onSubmit={confirm}
            busy={busy} error={error} wait={wait} resending={resending} note={note}
            onResend={resend}
            onChangeEmail={() => { setStep('email'); setCode(''); setError(''); setNote(''); }}
            submitLabel="Confirm" busyLabel="Confirming…"
          />
        )}

        {step === 'done' && (
          <div role="status">
            <Alert tone="success" icon={<Icon name="check" size={18} />}>
              Your email is confirmed. Your request is waiting for an administrator.
            </Alert>
          </div>
        )}
      </div>
    </AuthLayout>
  );
}
