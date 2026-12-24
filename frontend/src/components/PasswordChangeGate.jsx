import { useId, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { useConfirm } from '../context/ConfirmContext';
import { requestPasswordCode, savePassword } from '../api/auth';
import { firstError } from '../utils/errors';
import { Alert, Button, FormField, Icon, Input, PasswordInput } from '../ui';
import AuthLayout from './AuthLayout';
import PasswordFields, { passwordLooksValid } from './auth/PasswordFields';
import { cleanCode, useCountdown } from './auth/codeHelpers';
import '../pages/login/login.css';

const first = (v) => (Array.isArray(v) ? String(v[0]) : v ? String(v) : undefined);

/* "Set a new password", for an account holding a temporary one. Used right
 * after sign-in (Login.jsx) and as a route gate after a page refresh
 * (ProtectedRoute.jsx). The server enforces the rule itself
 * (accounts/authentication.py); this is the way out of it.
 *
 * Proof, in the order available: the temporary password just typed, a ticket
 * from a code sign-in, or a code mailed on request - so nobody is stuck asking
 * for a password they do not have. A save answers a fresh session, so the
 * person stays signed in. `onSignedOut` is for the Login page, which holds this
 * in its own view state.
 */
export default function PasswordChangeGate({
  prefillCurrent = '', ticket = null, title = 'Set a new password', subtitle, onDone, onSignedOut,
}) {
  const { signInWithTokens, logout } = useAuth();
  const toast = useToast();
  const ask = useConfirm();
  const [proof, setProof] = useState(ticket ? 'ticket' : 'current');
  const [current, setCurrent] = useState(prefillCurrent);
  // Already typed at sign-in: not asked again unless the server refuses it.
  const [showCurrent, setShowCurrent] = useState(!prefillCurrent);
  const [code, setCode] = useState('');
  const [codeSent, setCodeSent] = useState(false);
  const [pw, setPw] = useState({ password: '', confirm: '' });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [wait, startWait] = useCountdown();
  const errorId = useId();

  const sendCode = async () => {
    setBusy(true); setError('');
    try {
      await requestPasswordCode();
      setCodeSent(true);
      startWait();
    } catch (err) {
      setError(firstError(err.response?.data, 'The code could not be sent. Try again.'));
    } finally { setBusy(false); }
  };

  const switchToCode = () => {
    setProof('code'); setErrors({}); setError('');
    if (!codeSent) sendCode();
  };

  const proofReady = proof === 'ticket' || (proof === 'code' ? code.length === 6 : current.length > 0);
  const ready = proofReady && passwordLooksValid(pw.password, pw.confirm);

  const submit = async (e) => {
    e.preventDefault();
    if (busy || !ready) return;
    if (!(await ask({
      description: 'This sets your new password. Other tabs and devices are signed out.',
      confirmLabel: 'Yes, set it',
    }))) return;
    setBusy(true); setError(''); setErrors({});
    try {
      const data = await savePassword({
        new_password: pw.password,
        confirm: pw.confirm,
        ...(proof === 'ticket' ? { ticket } : proof === 'code' ? { code } : { current_password: current }),
      });
      toast.success('Password updated.');
      signInWithTokens(data);
      if (onDone) onDone();
    } catch (err) {
      const body = err.response?.data || {};
      const fields = {
        password: first(body.new_password), confirm: first(body.confirm),
        current: first(body.current_password), code: first(body.code),
      };
      if (body.ticket) {
        // Expired: the mailed code is the way on.
        setProof('code');
        setError(first(body.ticket));
      } else if (Object.values(fields).some(Boolean)) {
        if (fields.current) setShowCurrent(true);
        setErrors(fields);
      } else {
        setError(firstError(body, 'Could not update the password. Please try again.'));
      }
    } finally { setBusy(false); }
  };

  return (
    <AuthLayout title={title} heading={title}
                subheading={subtitle || 'Your account has a temporary password. Choose a new one to continue.'}>
      <form onSubmit={submit} className="racco-signin-form" noValidate
            style={{ marginTop: 'clamp(12px, 2vh, 22px)' }}>
        {error && (
          <div role="alert"><Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert></div>
        )}
        {proof === 'current' && showCurrent && (
          <div className="racco-pw-fields">
            <FormField label="Temporary password">
              <PasswordInput value={current} autoComplete="current-password" autoFocus={!prefillCurrent}
                             onChange={(e) => { setCurrent(e.target.value); setErrors({}); }}
                             invalid={!!errors.current} aria-invalid={errors.current ? 'true' : undefined}
                             aria-describedby={errors.current ? `${errorId}-current` : undefined} />
            </FormField>
            {errors.current && <div id={`${errorId}-current`} role="alert" className="racco-pw-error">{errors.current}</div>}
          </div>
        )}
        {proof === 'current' && (
          <div className="racco-signin-row" style={{ justifyContent: 'flex-start' }}>
            <button type="button" className="racco-signin-link" disabled={busy} onClick={switchToCode}>
              I don&rsquo;t have the temporary password - email me a code
            </button>
          </div>
        )}
        {proof === 'code' && codeSent && (
          <div className="racco-pw-fields">
            <FormField label="6-digit code" hint="Check your inbox (and Spam). It expires in 10 minutes.">
              <Input value={code} onChange={(e) => { setCode(cleanCode(e.target.value)); setErrors({}); }}
                     inputMode="numeric" pattern="[0-9]*" maxLength={7} autoComplete="one-time-code"
                     autoFocus placeholder="123456" leading={<Icon name="key-round" size={16} />}
                     invalid={!!errors.code} aria-invalid={errors.code ? 'true' : undefined}
                     aria-describedby={errors.code ? `${errorId}-code` : undefined} />
            </FormField>
            {errors.code && <div id={`${errorId}-code`} role="alert" className="racco-pw-error">{errors.code}</div>}
          </div>
        )}
        {proof === 'code' && (
          <div className="racco-signin-method-actions">
            <Button type="button" variant="secondary" size="md" onClick={sendCode} disabled={busy || wait > 0}>
              {wait > 0 ? `Send a new code in ${wait} s` : codeSent ? 'Send a new code' : 'Send code'}
            </Button>
            {!ticket && (
              <button type="button" className="racco-signin-link" disabled={busy}
                      onClick={() => { setProof('current'); setShowCurrent(true); setErrors({}); setError(''); }}>
                Use the temporary password
              </button>
            )}
          </div>
        )}
        <PasswordFields password={pw.password} confirm={pw.confirm} disabled={busy}
                        autoFocus={proof === 'ticket' || !!prefillCurrent}
                        onPassword={(v) => { setPw((x) => ({ ...x, password: v })); setErrors({}); }}
                        onConfirm={(v) => { setPw((x) => ({ ...x, confirm: v })); setErrors({}); }}
                        errors={errors} />
        <Button type="submit" variant="primary" size="lg" fullWidth disabled={busy || !ready}
                iconRight={busy ? null : <Icon name="check" size={18} />}>
          {busy ? 'Saving…' : 'Set new password'}
        </Button>
        <Button type="button" variant="ghost" size="md" fullWidth disabled={busy}
                onClick={() => { logout(); if (onSignedOut) onSignedOut(); }}>
          Sign out
        </Button>
      </form>
    </AuthLayout>
  );
}
