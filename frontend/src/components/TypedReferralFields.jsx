import { FormField, Input, Select } from '../ui';
import { REFERRER_ROLES } from '../config/referral';

/* The typed half of a case referral: who referred the child. One set of
 * boxes, shared by the record form (step 3) and the upload drawer, so the two
 * cannot ask different questions. Control ids are `<prefix>refer_name` and so
 * on, so "Show me" in the record form can put the cursor in one. */
export default function TypedReferralFields({ values, onChange, errors = {}, prefix = '', min, max, requiredNow = true }) {
  const id = (k) => `${prefix}refer_${k}`;
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 12 }}>
      <FormField label="Full name" htmlFor={id('name')} required={requiredNow} error={errors.name}
                 style={{ gridColumn: '1 / -1' }}>
        <Input value={values.name} maxLength={150} onChange={(e) => onChange('name', e.target.value)} />
      </FormField>
      <FormField label="Role" htmlFor={id('role')} required={requiredNow} error={errors.role}>
        <Select value={values.role} onChange={(e) => onChange('role', e.target.value)}>
          <option value="">— Select role —</option>
          {REFERRER_ROLES.map((r) => <option key={r.v} value={r.v}>{r.label}</option>)}
        </Select>
      </FormField>
      <FormField label="Date of referral (optional)" htmlFor={id('on')} error={errors.on}>
        <Input type="date" value={values.on} min={min || undefined} max={max || undefined}
               onChange={(e) => onChange('on', e.target.value)} />
      </FormField>
      <FormField label="Office or agency (optional)" htmlFor={id('office')} error={errors.office}
                 hint="For example MSWDO Agoo." style={{ gridColumn: '1 / -1' }}>
        <Input value={values.office} maxLength={150} onChange={(e) => onChange('office', e.target.value)} />
      </FormField>
    </div>
  );
}
