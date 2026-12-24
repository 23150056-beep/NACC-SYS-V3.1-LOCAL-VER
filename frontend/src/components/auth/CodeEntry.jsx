import { Alert, Button, FormField, Icon, Input, LiveStatus } from '../../ui';
import { cleanCode, linkButtonStyle } from './codeHelpers';

/* The "type the code we mailed you" box, shared by sign-up and sign-in.
 *
 * The resend button is aria-disabled, never disabled, while it counts down:
 * a disabled button drops out of the tab order and the keyboard focus falls
 * to the top of the page when it locks. The "code sent" note is spoken through a
 * live region that stays mounted, so it is read when its words change; it is
 * not drawn, since the line below already says where the code went.
 */
export default function CodeEntry({
  email, code, onCode, onSubmit, busy, error, wait, onResend, resending, note,
  onChangeEmail, submitLabel = 'Confirm', busyLabel = 'Checking…',
  lead = null, help = null,
}) {
  const locked = wait > 0 || resending;
  return (
    <form onSubmit={onSubmit} className="racco-auth-stack"
          style={{ display: 'flex', flexDirection: 'column' }}>
      <LiveStatus text={note} />
      {error && (
        <div role="alert" aria-live="assertive">
          <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert>
        </div>
      )}
      <div style={{ fontSize: 14, color: 'var(--text-strong)' }}>
        {lead || 'We emailed a 6-digit code to '}<strong style={{ overflowWrap: 'anywhere' }}>{email}</strong>.{' '}
        <button type="button" onClick={onChangeEmail} style={linkButtonStyle}>Change</button>
      </div>
      <FormField label="6-digit code">
        <Input value={code} onChange={(e) => onCode(cleanCode(e.target.value))}
               placeholder="123456" inputMode="numeric" pattern="[0-9]*" maxLength={7}
               autoComplete="one-time-code" autoFocus required
               leading={<Icon name="key-round" size={16} />} />
      </FormField>
      <Button type="submit" variant="primary" size="lg" fullWidth
              style={{ height: 'clamp(42px, 5.8vh, 50px)' }}
              disabled={busy || code.length !== 6}
              iconRight={busy ? null : <Icon name="arrow-right" size={18} />}>
        {busy ? busyLabel : submitLabel}
      </Button>
      <div style={{ fontSize: 13.5, color: 'var(--text-muted)', textAlign: 'center' }}>
        Didn&rsquo;t get it? Check Spam, or{' '}
        <button type="button" aria-disabled={locked}
                onClick={() => { if (!locked) onResend(); }}
                style={{ ...linkButtonStyle, fontSize: 13.5,
                         ...(locked ? { color: 'var(--text-muted)', cursor: 'not-allowed' } : {}) }}>
          {resending ? 'sending…' : wait > 0 ? `send a new code in ${wait} s` : 'send a new code'}
        </button>
      </div>
      {help && (
        <div style={{ fontSize: 13, lineHeight: 1.5, color: 'var(--text-muted)', textAlign: 'center' }}>{help}</div>
      )}
    </form>
  );
}
