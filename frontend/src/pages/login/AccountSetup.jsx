import { useState } from 'react';
import { Alert, Button, FormField, Icon, Input, ROLE_META } from '../../ui';
import StepIndicator from '../../components/auth/StepIndicator';
import { finishSetup } from '../../api/auth';
import { firstError } from '../../utils/errors';
import { useConfirm } from '../../context/ConfirmContext';

/* The one-time step for a new account, between the code and the app.
 *
 * Reached only with the ticket the server gave after a correct code; the
 * ticket is held here in memory and goes nowhere else. Roles are plain words
 * on purpose: "Social Worker" and "Psychologist", not the console's "SW
 * (Staff)". The server takes the stored names, "Staff" and "Psychologist".
 */
const CHOICES = [
  { role: 'Staff', title: 'Social Worker', blurb: 'Child and guardian records, referrals and booking sessions.' },
  { role: 'Psychologist', title: 'Psychologist', blurb: 'Assessments, case notes and reports for the children assigned to you.' },
];

const today = () => new Date().toISOString().slice(0, 10);

export default function AccountSetup({ ticket, email, onDone, onExpired }) {
  const confirm = useConfirm();
  const [role, setRole] = useState(null);
  const [form, setForm] = useState({
    first_name: '', middle_name: '', last_name: '', phone: '',
    license_number: '', license_valid_until: '',
  });
  const [errors, setErrors] = useState({});
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => {
    setForm((f) => ({ ...f, [k]: e.target.value }));
    setErrors((x) => ({ ...x, [k]: undefined }));
  };
  const isPsy = role === 'Psychologist';

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setError('');
    const local = {};
    if (!role) { setError('Choose whether you are a Social Worker or a Psychologist.'); return; }
    if (!form.first_name.trim()) local.first_name = 'Enter your first name.';
    if (!form.last_name.trim()) local.last_name = 'Enter your last name.';
    if (isPsy && !form.license_number.trim()) local.license_number = 'Enter your PRC licence number.';
    if (isPsy && !form.license_valid_until) local.license_valid_until = 'Enter the date it is valid until.';
    else if (form.license_valid_until && form.license_valid_until < today()) {
      local.license_valid_until = 'That date has already passed.';
    }
    if (Object.keys(local).length) { setErrors(local); return; }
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
      });
      onDone(data);
    } catch (err) {
      const body = err.response?.data;
      // Field messages go beside their fields; anything else reads at the top.
      if (body && typeof body === 'object' && !body.detail) {
        const fields = {};
        for (const k of Object.keys(form)) {
          const v = body[k];
          if (v) fields[k] = Array.isArray(v) ? String(v[0]) : String(v);
        }
        setErrors(fields);
        if (Object.keys(fields).length) { setBusy(false); return; }
      }
      const message = firstError(body, 'Your account could not be set up. Try again.');
      if (/expired/i.test(message)) { onExpired(message); return; }
      setError(message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} noValidate className="racco-auth-stack"
          style={{ display: 'flex', flexDirection: 'column' }}>
      <StepIndicator steps={['Email', 'Code', 'Set up']} current={3} />
      {error && (
        <div role="alert" aria-live="assertive">
          <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert>
        </div>
      )}

      <fieldset style={{ border: 'none', padding: 0, margin: 0, minWidth: 0 }}>
        <legend style={{ fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 'var(--text-sm)',
                         color: 'var(--text-strong)', padding: 0, marginBottom: 8 }}>
          What do you do at RACCO I?
        </legend>
        <div className="racco-auth-duo" style={{ gap: 8 }}>
          {CHOICES.map((c) => {
            const meta = ROLE_META[c.role];
            const on = role === c.role;
            return (
              <button key={c.role} type="button" aria-pressed={on}
                      onClick={() => { setRole(c.role); setError(''); }}
                      style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 6,
                               padding: '12px', textAlign: 'left', cursor: 'pointer', minWidth: 0,
                               background: on ? meta.soft : 'var(--surface)',
                               border: `1px solid ${on ? meta.color : 'var(--border)'}`,
                               boxShadow: on ? `inset 0 0 0 1px ${meta.color}` : 'none',
                               borderRadius: 'var(--radius-md)', transition: 'var(--transition-base)' }}>
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8,
                               fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 14.5,
                               color: 'var(--text-strong)' }}>
                  <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                                 width: 28, height: 28, borderRadius: 'var(--radius-sm)',
                                 background: meta.soft, color: meta.color }}>
                    <Icon name={meta.icon} size={15} />
                  </span>
                  {c.title}
                </span>
                <span style={{ fontSize: 12, lineHeight: 1.45, color: 'var(--text-muted)' }}>{c.blurb}</span>
              </button>
            );
          })}
        </div>
      </fieldset>

      <div className="racco-auth-duo" style={{ gap: 12 }}>
        <FormField label="First name" required error={errors.first_name} style={{ minWidth: 0 }}>
          <Input value={form.first_name} onChange={set('first_name')} autoComplete="given-name" />
        </FormField>
        <FormField label="Last name" required error={errors.last_name} style={{ minWidth: 0 }}>
          <Input value={form.last_name} onChange={set('last_name')} autoComplete="family-name" />
        </FormField>
      </div>
      <FormField label="Middle name" error={errors.middle_name} hint="Optional.">
        <Input value={form.middle_name} onChange={set('middle_name')} autoComplete="additional-name" />
      </FormField>
      <FormField label="Mobile number" error={errors.phone}
                 hint="Optional. You can verify it later on My Profile.">
        <Input type="tel" value={form.phone} onChange={set('phone')} placeholder="09171234567"
               autoComplete="tel" leading={<Icon name="phone" size={16} />} />
      </FormField>
      <div className="racco-auth-duo" style={{ gap: 12 }}>
        <FormField label="PRC licence number" required={isPsy} error={errors.license_number}
                   hint={isPsy ? undefined : 'Optional.'} style={{ minWidth: 0 }}>
          <Input value={form.license_number} onChange={set('license_number')} />
        </FormField>
        <FormField label="Valid until" required={isPsy} error={errors.license_valid_until}
                   hint={isPsy ? undefined : 'Optional.'} style={{ minWidth: 0 }}>
          <Input type="date" value={form.license_valid_until} onChange={set('license_valid_until')}
                 min={today()} />
        </FormField>
      </div>
      {isPsy && (
        <Alert tone="info" icon={<Icon name="shield-check" size={18} />}>
          You can sign in and work straight away. Social workers can send you cases
          once the ISA has checked your licence.
        </Alert>
      )}

      <Button type="submit" variant="primary" size="lg" fullWidth
              style={{ height: 'clamp(42px, 5.8vh, 50px)' }}
              disabled={busy} iconRight={busy ? null : <Icon name="arrow-right" size={18} />}>
        {busy ? 'Finishing…' : 'Finish'}
      </Button>
      <div style={{ fontSize: 12, color: 'var(--text-muted)', textAlign: 'center' }}>
        Signed in as {email}
      </div>
    </form>
  );
}
