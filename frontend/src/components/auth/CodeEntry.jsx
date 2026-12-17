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
        We emailed a 6-digit code to <strong style={{ overflowWrap: 'anywhere' }}>{email}</strong>.{' '}
        <button type="button" onClick={onChangeEmail} style={linkButtonStyle}>Change</button>
      </div>
      <FormField label="6-digit code" hint="It expires in 10 minutes.">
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
      <Button type="button" variant="secondary" size="md" fullWidth
              aria-disabled={locked}
              onClick={() => { if (!locked) onResend(); }}
              style={locked ? { opacity: 0.6, cursor: 'not-allowed' } : undefined}>
        {resending ? 'Sending…' : wait > 0 ? `Send a new code (${wait} s)` : 'Send a new code'}
      </Button>
      <details style={{ fontSize: 13.5, color: 'var(--text-muted)' }}>
        <summary style={{ cursor: 'pointer', fontWeight: 700, color: 'var(--blue-600)' }}>Didn&rsquo;t get it?</summary>
        <ul style={{ margin: '8px 0 0', paddingLeft: 20, display: 'flex', flexDirection: 'column', gap: 4 }}>
          <li>Check Spam and Promotions.</li>
          <li>Check the address above is right, and use Change if it is not.</li>
          <li>Wait a minute, then press the resend button.</li>
          <li>If it still does not come, ask the ISA to add you.</li>
        </ul>
      </details>
    </form>
  );
}
