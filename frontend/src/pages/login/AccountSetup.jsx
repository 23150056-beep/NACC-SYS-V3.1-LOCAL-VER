import { useRef, useState } from 'react';
import { Alert, Button, FormField, Icon, Input, ROLE_META } from '../../ui';
import StepIndicator from '../../components/auth/StepIndicator';
import { finishSetup } from '../../api/auth';
import { firstError } from '../../utils/errors';
import { useConfirm } from '../../context/ConfirmContext';
import { CLAIMABLE_AT_SIGNUP } from '../../config/roles';
import { authButton } from '../../components/auth/codeHelpers';
import PasswordFields, { passwordLooksValid } from '../../components/auth/PasswordFields';
import './login.css';

/* The one-time step for a new account, between the code and the app.
 *
 * Reached only with the ticket the server gave after a correct code; the
 * ticket is held here in memory and goes nowhere else. Roles are plain words
 * on purpose: "Social Worker" and "Psychologist", not the console's "SW
 * (Staff)". The server takes the stored names, "Staff" and "Psychologist".
 */
const ALL_CHOICES = [
  { role: 'Staff', title: 'Social Worker', blurb: 'Child and guardian records, referrals and booking sessions.' },
  { role: 'Psychologist', title: 'Psychologist', blurb: 'Assessments, case notes and reports for the children assigned to you.' },
];
// Only what anybody may claim: the Administrator and the RACC Officer are
// given by the ISA, never chosen here.
const CHOICES = ALL_CHOICES.filter((c) => CLAIMABLE_AT_SIGNUP.includes(c.role));

export default function AccountSetup({ ticket, email, onDone, onExpired }) {
  const confirm = useConfirm();
  const [role, setRole] = useState(null);
  const [form, setForm] = useState({
    first_name: '', middle_name: '', last_name: '', phone: '',
  });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [wantsPw, setWantsPw] = useState(false);
  const [pw, setPw] = useState({ password: '', confirm: '' });
  const [pwErrors, setPwErrors] = useState({});
  const set = (k) => (e) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    setErrors((x) => ({ ...x, [k]: undefined }));
  };
  // The form is taller than most windows, so the answer to a press of Finish
  // can be off screen.
  const formRef = useRef(null);
  const showProblem = () => requestAnimationFrame(() => formRef.current
    ?.querySelector('[role="alert"], [aria-invalid="true"]')?.scrollIntoView({ block: 'center' }));
  const bad = (k) => (errors[k] ? { invalid: true, 'aria-invalid': 'true' } : {});
  const isPsy = role === 'Psychologist';

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setError('');
    const local = {};
    if (!role) { setError('Choose whether you are a Social Worker or a Psychologist.'); showProblem(); return; }
    if (!form.first_name.trim()) local.first_name = 'Enter your first name.';
    if (!form.last_name.trim()) local.last_name = 'Enter your last name.';
    if (Object.keys(local).length) { setErrors(local); showProblem(); return; }
    if (wantsPw && !passwordLooksValid(pw.password, pw.confirm)) {
      setPwErrors({ password: 'Make a password that meets every rule below, or untick the box.' });
      showProblem();
      return;
    }
    setPwErrors({});
    const ok = await confirm({
      title: 'Finish setting up?',
      description: `Your account will be set up as ${role === 'Staff' ? 'a Social Worker' : 'a Psychologist'}. You cannot change this yourself afterwards; ask the ISA if it is wrong.`,
      confirmLabel: 'Yes, finish',
    });
    if (!ok) return;
    setBusy(true);
    try {
      const data = await finishSetup({
        setup_ticket: ticket, role, ...Object.fromEntries(
          Object.entries(form).map(([k, v]) => [k, typeof v === 'string' ? v.trim() : v])),
        ...(wantsPw ? { password: pw.password, password_confirm: pw.confirm } : {}),
      });
      onDone(data);
    } catch (err) {
      const body = err.response?.data;
      // Field messages go beside their fields; anything else reads at the top.
      if (body && typeof body === 'object' && !body.detail) {
        const one = (v) => (Array.isArray(v) ? String(v[0]) : v ? String(v) : undefined);
        const pwFields = { password: one(body.password), confirm: one(body.password_confirm) };
        if (pwFields.password || pwFields.confirm) { setPwErrors(pwFields); showProblem(); return; }
        const fields = {};
        for (const k of Object.keys(form)) {
          const v = body[k];
          if (v) fields[k] = Array.isArray(v) ? String(v[0]) : String(v);
        }
        setErrors(fields);
        if (Object.keys(fields).length) { showProblem(); return; }
      }
      const message = firstError(body, 'Your account could not be set up. Try again.');
      if (/expired/i.test(message)) { onExpired(message); return; }
      setError(message);
      showProblem();
    } finally {
      setBusy(false);
    }
  };

  return (
    <form ref={formRef} onSubmit={submit} noValidate className="racco-auth-stack"
          style={{ display: 'flex', flexDirection: 'column' }}>
      <StepIndicator steps={['Email', 'Code', 'Set up']} current={3} />
      {error && (
        <div role="alert" aria-live="assertive">
          <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert>
        </div>
      )}

      <h2 className="racco-auth-group">Your role</h2>
      <fieldset className="racco-roles">
        <legend>What do you do at RACCO I?</legend>
        {CHOICES.map((c) => {
          const meta = ROLE_META[c.role];
          const on = role === c.role;
          return (
            <button key={c.role} type="button" aria-pressed={on} className="racco-btn racco-role"
                    onClick={() => { setRole(c.role); setError(''); }}
                    style={{ '--role': meta.color, '--role-soft': meta.soft }}>
              <span className="racco-role-icon"><Icon name={meta.icon} size={20} /></span>
              <span className="racco-role-text">
                <span className="racco-role-title">{c.title}</span>
                <span className="racco-role-blurb">{c.blurb}</span>
              </span>
              <span className="racco-role-tick" aria-hidden="true">{on && <Icon name="check" size={15} />}</span>
            </button>
          );
        })}
      </fieldset>

      <h2 className="racco-auth-group">Your name</h2>
      <div className="racco-auth-duo" style={{ gap: 12 }}>
        <FormField label="First name" required error={errors.first_name} style={{ minWidth: 0 }}>
          <Input value={form.first_name} onChange={set('first_name')} {...bad('first_name')} autoComplete="given-name" />
        </FormField>
        <FormField label="Last name" required error={errors.last_name} style={{ minWidth: 0 }}>
          <Input value={form.last_name} onChange={set('last_name')} {...bad('last_name')} autoComplete="family-name" />
        </FormField>
      </div>
      <FormField label="Middle name" error={errors.middle_name} hint="Optional.">
        <Input value={form.middle_name} onChange={set('middle_name')} {...bad('middle_name')} autoComplete="additional-name" />
      </FormField>
      <h2 className="racco-auth-group">Optional</h2>
      <FormField label="Mobile number" error={errors.phone}
                 hint="Optional. You can verify it later on My Profile.">
        <Input type="tel" value={form.phone} onChange={set('phone')} {...bad('phone')} placeholder="09171234567"
               autoComplete="tel" leading={<Icon name="phone" size={16} />} />
      </FormField>
      <div className="racco-signin-optional">
        <label className="racco-signin-check">
          <input type="checkbox" checked={wantsPw}
                 onChange={(e) => { setWantsPw(e.target.checked); setPwErrors({}); }}
                 />
          <span>Also make a password? (optional)
            <small>With a password you can sign in without waiting for a code. You can also do this later on My Profile.</small>
          </span>
        </label>
        {wantsPw && (
          <div style={{ marginTop: 10 }}>
            <PasswordFields password={pw.password} confirm={pw.confirm} disabled={busy}
                            onPassword={(v) => { setPw((x) => ({ ...x, password: v })); setPwErrors({}); }}
                            onConfirm={(v) => { setPw((x) => ({ ...x, confirm: v })); setPwErrors({}); }}
                            errors={pwErrors} />
          </div>
        )}
      </div>
      {isPsy && (
        <Alert tone="info" icon={<Icon name="shield-check" size={18} />}>
          You can sign in and work straight away. Social workers can send you cases
          once the ISA has verified your account.
        </Alert>
      )}

      <Button type="submit" variant="primary" size="lg" fullWidth
              style={authButton}
              disabled={busy} iconRight={busy ? null : <Icon name="arrow-right" size={18} />}>
        {busy ? 'Finishing…' : 'Finish'}
      </Button>
      <div style={{ fontSize: 12, color: 'var(--text-muted)', textAlign: 'center' }}>
        Signed in as {email}
      </div>
    </form>
  );
}
