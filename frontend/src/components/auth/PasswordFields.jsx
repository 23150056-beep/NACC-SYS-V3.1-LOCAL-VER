import { useId } from 'react';
import { FormField, Icon, PasswordInput } from '../../ui';
import '../../pages/login/login.css';

/* Password + confirm with a live checklist, shared by set-up, "Make a new
 * password" after a forgotten one, and My Profile.
 *
 * The three rules shown are the ones the browser can know (length, not only
 * digits, the two match). The server also refuses a password that is too
 * common or too like the person's name; its sentence comes back through
 * `errors` and is shown under the field it belongs to.
 */
export const MIN_PASSWORD = 8;

export function passwordRules(password, confirm) {
  return [
    { key: 'len', text: `At least ${MIN_PASSWORD} characters`, ok: password.length >= MIN_PASSWORD },
    { key: 'digits', text: 'Not only numbers', ok: password.length > 0 && !/^\d+$/.test(password) },
    { key: 'match', text: 'The two boxes match', ok: password.length > 0 && password === confirm },
  ];
}

export const passwordLooksValid = (password, confirm) =>
  passwordRules(password, confirm).every((r) => r.ok);

export default function PasswordFields({
  password, confirm, onPassword, onConfirm, errors = {}, autoFocus = false,
  label = 'New password', disabled = false,
}) {
  const base = useId();
  const listId = `${base}-rules`;
  const rules = passwordRules(password, confirm);
  const passwordErr = errors.password || null;
  const confirmErr = errors.confirm || null;
  const pwDesc = [passwordErr && `${base}-e1`, listId].filter(Boolean).join(' ');
  const cfDesc = [confirmErr && `${base}-e2`, listId].filter(Boolean).join(' ');
  return (
    <div className="racco-pw-fields">
      <FormField label={label}>
        <PasswordInput value={password} onChange={(e) => onPassword(e.target.value)}
                       autoComplete="new-password" autoFocus={autoFocus} disabled={disabled}
                       invalid={!!passwordErr} aria-describedby={pwDesc}
                       aria-invalid={passwordErr ? 'true' : undefined} />
      </FormField>
      {passwordErr && <div id={`${base}-e1`} role="alert" className="racco-pw-error">{passwordErr}</div>}
      <FormField label="Type it again">
        <PasswordInput value={confirm} onChange={(e) => onConfirm(e.target.value)}
                       autoComplete="new-password" disabled={disabled}
                       invalid={!!confirmErr} aria-describedby={cfDesc}
                       aria-invalid={confirmErr ? 'true' : undefined} />
      </FormField>
      {confirmErr && <div id={`${base}-e2`} role="alert" className="racco-pw-error">{confirmErr}</div>}
      <ul id={listId} className="racco-pw-rules" aria-label="Password rules">
        {rules.map((r) => (
          <li key={r.key} className={r.ok ? 'is-ok' : ''}>
            <Icon name={r.ok ? 'check' : 'circle'} size={14} />
            <span>{r.text}<span className="racco-sr-only">{r.ok ? ' - done' : ' - not yet'}</span></span>
          </li>
        ))}
      </ul>
    </div>
  );
}
