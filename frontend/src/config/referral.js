/* The case referral, typed. The stored role values are the server's
 * (clinical/models.py CaseReferral.REFERRER_ROLE_CHOICES); the labels are what
 * a person reads. A referral is a file, or the typed details of who referred
 * the child, or both: name and role are required once any detail is typed. */
export const REFERRER_ROLES = [
  { v: 'SW', label: 'SW (Social Worker)' },
  { v: 'Psychologist', label: 'Psychologist' },
  { v: 'SWO', label: 'SWO (Social Welfare Officer)' },
  { v: 'Guardian', label: 'Guardian' },
];

export const referrerRoleLabel = (v) => REFERRER_ROLES.find((r) => r.v === v)?.label || v || '';

/* The form keeps the four answers flat, so a draft and the snapshot see them. */
export const TYPED_KEYS = { name: 'refer_name', role: 'refer_role', on: 'refer_on', office: 'refer_office' };

export const typedFromForm = (f) => ({
  name: f.refer_name || '', role: f.refer_role || '', on: f.refer_on || '', office: f.refer_office || '',
});

export const typedAny = (v) => !!(String(v.name || '').trim() || v.role || v.on || String(v.office || '').trim());

/* The server's checks (CaseReferralSerializer), made as the answers change.
 * Keyed name / role / on, with the server's own sentences. */
/* Same sentence as backend/accounts/names.py UNREADABLE. */
export const UNREADABLE_TEXT = 'A character in this name could not be read. Type the name again, '
  + 'with its accented letters (Ñ, é) as you would write them.';
const BROKEN = '\ufffd';

export function typedProblems(v, { todayIso, birthDate } = {}) {
  const out = {};
  if (!typedAny(v)) return out;
  if (!String(v.name || '').trim()) out.name = 'Type the full name of who referred the child.';
  if (!out.name && String(v.name || '').includes(BROKEN)) out.name = UNREADABLE_TEXT;
  if (String(v.office || '').includes(BROKEN)) out.office = UNREADABLE_TEXT;
  if (!v.role) out.role = 'Choose the role of who referred the child.';
  if (v.on && /^\d{4}-\d{2}-\d{2}$/.test(v.on)) {
    if (todayIso && v.on > todayIso) out.on = 'The date of the referral cannot be in the future.';
    else if (birthDate && v.on < birthDate) out.on = 'The date of the referral cannot be before the child was born.';
  }
  return out;
}

/* One line for a typed referral: "Maria Santos · SW (Social Worker) · MSWDO Agoo". */
export const referrerLine = (row) => [row.referrer_name,
  row.referrer_role_label || referrerRoleLabel(row.referrer_role), row.referrer_office].filter(Boolean).join(' · ');
