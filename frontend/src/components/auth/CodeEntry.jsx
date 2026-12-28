import { useId, useState } from 'react';
import { Alert, Button, FormField, Icon, LiveStatus } from '../../ui';
import { authButton, cleanCode, linkButtonStyle } from './codeHelpers';

/* One real input, drawn as six cells: paste, autofill and the label work as on
 * any field. Nothing is sent by itself, since a wrong digit costs a guess. */
function CodeBoxes({ value, onChange, ...rest }) {
  const [picked, setPicked] = useState(false);
  const active = Math.min(value.length, 5);
  return (
    <div className={picked ? 'racco-code is-picked' : 'racco-code'}>
      {[0, 1, 2, 3, 4, 5].map((i) => (
        <span key={i} aria-hidden="true"
              className={`racco-code-cell${i === active ? ' is-active' : ''}${value[i] ? ' is-filled' : ''}`}>
          {value[i] || ''}
        </span>
      ))}
      <input {...rest} type="text" value={value} onChange={onChange}
             onSelect={(e) => {
               const el = e.target;
               const end = el.value.length;
               // The caret stays after the last digit, where the lit cell is.
               if (el.selectionStart === el.selectionEnd && el.selectionStart !== end) el.setSelectionRange(end, end);
               setPicked(el.selectionStart !== el.selectionEnd);
             }}
             onBlur={() => setPicked(false)} />
    </div>
  );
}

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
  const errorId = useId();
  const gmail = /@(gmail|googlemail)\.com$/i.test(email);
  return (
    <form onSubmit={onSubmit} className="racco-auth-stack"
          style={{ display: 'flex', flexDirection: 'column' }}>
      <LiveStatus text={note} />
      {error && (
        <div role="alert" aria-live="assertive" id={errorId}>
          <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert>
        </div>
      )}
      <div style={{ fontSize: 14, color: 'var(--text-strong)' }}>
        {lead || 'We emailed a 6-digit code to '}<strong style={{ overflowWrap: 'anywhere' }}>{email}</strong>.{' '}
        <button type="button" onClick={onChangeEmail} style={linkButtonStyle}>Change</button>
      </div>
      <FormField label="6-digit code">
        <CodeBoxes value={code} onChange={(e) => onCode(cleanCode(e.target.value))}
                   inputMode="numeric" pattern="[0-9]*" maxLength={12}
                   autoComplete="one-time-code" autoFocus required
                   aria-describedby={error ? errorId : undefined} />
      </FormField>
      <Button type="submit" variant="primary" size="lg" fullWidth
              style={authButton}
              disabled={busy || code.length !== 6}
              iconRight={busy ? null : <Icon name="arrow-right" size={18} />}>
        {busy ? busyLabel : submitLabel}
      </Button>
      {gmail && (
        <a className="racco-auth-gmail" href="https://mail.google.com/" target="_blank" rel="noopener noreferrer">
          <Icon name="external-link" size={16} /> Open Gmail
        </a>
      )}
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
