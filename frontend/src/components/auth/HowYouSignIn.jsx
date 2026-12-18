import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, Card, FormField, Icon, Input, Modal, PasswordInput, Skeleton } from '../../ui';
import { useAuth } from '../../context/AuthContext';
import { useConfirm, useNotice } from '../../context/ConfirmContext';
import {
  getPasswordStatus, requestPasswordCode, savePassword, removePassword,
} from '../../api/auth';
import { firstError } from '../../utils/errors';
import PasswordFields, { passwordLooksValid } from './PasswordFields';
import { cleanCode, useCountdown, RESEND_WAIT_SECONDS } from './codeHelpers';
import '../../pages/login/login.css';

/* "How you sign in" on My Profile, for every role.
 *
 * Reads GET /auth/me/password/. Every write answers a fresh session for this
 * tab (the hash change ends the old one), which is stored the way a sign-in
 * is, so the person stays signed in. Each write asks first and ends with an
 * end dialog, then the card is read again.
 */
const first = (v) => (Array.isArray(v) ? String(v[0]) : v ? String(v) : undefined);

function PasswordModal({ kind, onClose, onDone }) {
  const { signInWithTokens } = useAuth();
  const confirm = useConfirm();
  const notice = useNotice();
  const needsCode = kind === 'make';
  const [codeSent, setCodeSent] = useState(false);
  const [code, setCode] = useState('');
  const [current, setCurrent] = useState('');
  const [pw, setPw] = useState({ password: '', confirm: '' });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const [wait, startWait] = useCountdown();

  const sendCode = async () => {
    setBusy(true); setError('');
    try {
      await requestPasswordCode();
      setCodeSent(true);
      startWait(RESEND_WAIT_SECONDS);
    } catch (err) {
      setError(firstError(err.response?.data, 'The code could not be sent. Try again.'));
    } finally { setBusy(false); }
  };

  const titles = { make: 'Make a password', change: 'Change your password', remove: 'Remove your password' };

  const ready = kind === 'remove'
    ? current.length > 0
    : passwordLooksValid(pw.password, pw.confirm) && (needsCode ? code.length === 6 : current.length > 0);

  const submit = async (e) => {
    e.preventDefault();
    if (busy || !ready) return;
    const ok = await confirm({
      title: `${titles[kind]}?`,
      description: kind === 'remove'
        ? 'You will sign in with an emailed code only. You can make a password again later. Other tabs and devices will be signed out.'
        : kind === 'make' ? 'You will be able to sign in with this password as well as an emailed code. Other tabs and devices will be signed out.'
          : 'Your new password replaces the old one. Other tabs and devices signed in with the old one will be signed out.',
      confirmLabel: 'Yes, continue',
    });
    if (!ok) return;
    setBusy(true); setError(''); setErrors({});
    try {
      const data = kind === 'remove'
        ? await removePassword(current)
        : await savePassword({
          new_password: pw.password, confirm: pw.confirm,
          ...(needsCode ? { code } : { current_password: current }),
        });
      signInWithTokens(data);
      onDone();
      await notice({
        title: kind === 'remove' ? 'Password removed' : kind === 'make' ? 'Password made' : 'Password changed',
        description: kind === 'remove'
          ? 'You now sign in with an emailed code. We emailed you to say so.'
          : 'You can now sign in with your password, or with an emailed code. We emailed you to say so.',
      });
    } catch (err) {
      const body = err.response?.data || {};
      const f = {
        password: first(body.new_password), confirm: first(body.confirm),
        current: first(body.current_password), code: first(body.code) || first(body.ticket),
      };
      if (Object.values(f).some(Boolean)) setErrors(f);
      else setError(firstError(body, 'That could not be saved. Try again.'));
    } finally { setBusy(false); }
  };

  return (
    <Modal open onClose={busy ? undefined : onClose} title={titles[kind]} icon={<Icon name="lock" size={18} />}
           tone={kind === 'remove' ? 'danger' : 'brand'} dismissible={!busy}>
      <form onSubmit={submit} className="racco-signin-modal" noValidate>
        {error && (
          <div role="alert"><Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert></div>
        )}
        {needsCode && !codeSent && (
          <>
            <p className="racco-signin-helper" style={{ textAlign: 'left' }}>
              To make sure it is you, we email a 6-digit code to your own address first.
            </p>
            <Button type="button" variant="primary" size="lg" fullWidth onClick={sendCode} disabled={busy}
                    iconLeft={<Icon name="mail" size={18} />}>
              {busy ? 'Sending…' : 'Send code'}
            </Button>
          </>
        )}
        {needsCode && codeSent && (
          <FormField label="6-digit code" hint="Check your inbox (and Spam). It expires in 10 minutes."
                     error={errors.code}>
            <Input value={code} onChange={(e) => { setCode(cleanCode(e.target.value)); setErrors({}); }}
                   inputMode="numeric" pattern="[0-9]*" maxLength={7} autoComplete="one-time-code"
                   autoFocus placeholder="123456" leading={<Icon name="key-round" size={16} />} />
          </FormField>
        )}
        {needsCode && codeSent && (
          <div>
            <Button type="button" variant="ghost" size="sm" onClick={sendCode} disabled={busy || wait > 0}>
              {wait > 0 ? `Send a new code in ${wait} s` : 'Send a new code'}
            </Button>
          </div>
        )}
        {!needsCode && (
          <FormField label="Your current password" error={errors.current}>
            <PasswordInput value={current} onChange={(e) => { setCurrent(e.target.value); setErrors({}); }}
                           autoComplete="current-password" autoFocus />
          </FormField>
        )}
        {kind !== 'remove' && (!needsCode || codeSent) && (
          <PasswordFields password={pw.password} confirm={pw.confirm} disabled={busy}
                          onPassword={(v) => { setPw((x) => ({ ...x, password: v })); setErrors({}); }}
                          onConfirm={(v) => { setPw((x) => ({ ...x, confirm: v })); setErrors({}); }}
                          errors={errors} />
        )}
        {(!needsCode || codeSent) && (
          <div className="racco-signin-method-actions" style={{ justifyContent: 'flex-end' }}>
            <Button type="button" variant="ghost" size="md" onClick={onClose} disabled={busy}>Cancel</Button>
            <Button type="submit" variant={kind === 'remove' ? 'danger' : 'primary'} size="md"
                    disabled={busy || !ready}>
              {busy ? 'Saving…' : kind === 'remove' ? 'Remove password' : 'Save password'}
            </Button>
          </div>
        )}
      </form>
    </Modal>
  );
}

export default function HowYouSignIn() {
  const { user } = useAuth();
  const isAdministrator = user?.role_name === 'Administrator';
  const [status, setStatus] = useState(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [modal, setModal] = useState(null);

  const load = useCallback(() => {
    setLoadFailed(false);
    getPasswordStatus().then(setStatus).catch(() => setLoadFailed(true));
  }, []);
  useEffect(() => { load(); }, [load]);

  return (
    <Card padding="20px" eyebrow="Account" title="How you sign in">
      {loadFailed ? (
        <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', marginTop: 8 }}>
          <span role="alert" style={{ fontSize: 13, color: 'var(--text-muted)' }}>
            Could not load how you sign in.
          </span>
          <Button type="button" variant="secondary" size="sm" onClick={load}
                  iconLeft={<Icon name="rotate-ccw" size={15} />}>Try again</Button>
        </div>
      ) : status === null ? (
        <div style={{ marginTop: 10 }}><Skeleton height={90} radius="var(--radius-md)" /></div>
      ) : (
        <div style={{ marginTop: 4 }}>
          <div className="racco-signin-method">
            <Icon name="mail" size={18} />
            <div className="racco-signin-method-text">
              <div className="racco-signin-method-title">Emailed code</div>
              <div className="racco-signin-method-note">
                {isAdministrator
                  ? 'Not used for this account. It signs in with its password.'
                  : 'Always on. We email a 6-digit code to your Gmail.'}
              </div>
            </div>
          </div>
          <div className="racco-signin-method">
            <Icon name="lock" size={18} />
            <div className="racco-signin-method-text">
              <div className="racco-signin-method-title">Password</div>
              <div className="racco-signin-method-note">
                {status.has_password
                  ? 'Made. You can sign in with it instead of a code.'
                  : 'Not made yet. Optional: it lets you sign in when you cannot get the code.'}
              </div>
            </div>
            <div className="racco-signin-method-actions">
              {status.has_password ? (
                <>
                  <Button type="button" variant="secondary" size="md" onClick={() => setModal('change')}>Change</Button>
                  {status.can_remove && (
                    <Button type="button" variant="secondary" size="md" onClick={() => setModal('remove')}>Remove</Button>
                  )}
                </>
              ) : (
                <Button type="button" variant="primary" size="md" onClick={() => setModal('make')}>Make a password</Button>
              )}
            </div>
          </div>
        </div>
      )}
      {modal && status && (
        <PasswordModal kind={modal} onClose={() => setModal(null)}
                       onDone={() => { setModal(null); load(); }} />
      )}
    </Card>
  );
}
