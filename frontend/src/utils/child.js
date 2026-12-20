/* The four things every screen that shows a child needs, in one place.
 *
 * `caseRef` had three identical copies (Children, Report, ChildProgressReport)
 * and `ageFrom`/`ageGroup` one each; the redesign puts an avatar and a case
 * reference on almost every row of every screen, which would have made it
 * five or six copies.
 */

/** `C-0104` — the case reference people read out on the phone. */
export function caseRef(id) {
  return `C-${String(id).padStart(4, '0')}`;
}

/* A birth date as local [year, month, day], or null.
 *
 * `new Date('1996-10-10')` is UTC midnight, which is 8 AM on the 10th in
 * Manila, so anything measured from that instant runs eight hours behind the
 * calendar. A bare date is split into its parts and read as a LOCAL date;
 * anything else (a Date, a full timestamp) is read as the instant it is and
 * then taken as the local day it falls on. A date that does not exist
 * ("2020-02-31") is null rather than the next month's 2nd.
 */
function birthParts(birth) {
  const bare = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(birth).trim());
  if (bare) {
    const [y, m, d] = [Number(bare[1]), Number(bare[2]), Number(bare[3])];
    const local = new Date(y, m - 1, d);
    // Years 0-99 are read as 1900-1999 by the Date constructor; setFullYear
    // is exact. Either way the round trip must give the same parts back.
    local.setFullYear(y);
    return local.getFullYear() === y && local.getMonth() === m - 1 && local.getDate() === d
      ? [y, m, d] : null;
  }
  const at = new Date(birth);
  return Number.isNaN(at.getTime()) ? null : [at.getFullYear(), at.getMonth() + 1, at.getDate()];
}

/* Whole years old today, as the calendar counts them: the birthday has to have
 * come round this year before the year is added. Elapsed milliseconds over
 * 365.25 days is close but not the calendar, and said 29 on the morning
 * someone turned 30.
 *
 * Someone born on 29 February reaches the birthday on 1 March in a year with
 * no 29 February, the same as the server (clinical/reports.py age_on).
 */
export function ageFrom(birth) {
  if (!birth) return null;
  const parts = birthParts(birth);
  if (!parts) return null;
  const [y, m, d] = parts;
  const now = new Date();
  const month = now.getMonth() + 1;
  const reached = month > m || (month === m && now.getDate() >= d);
  return Math.max(0, now.getFullYear() - y - (reached ? 0 : 1));
}

// Adviser-optimized age groups: Child 1-12, Teen 13-17.
export function ageGroup(age) {
  if (age == null) return null;
  if (age <= 12) return 'Child';
  if (age <= 17) return 'Teen';
  return 'Adult';
}

/* Two letters for an avatar: first name, then SURNAME.
 *
 * Not "the first two words". Filipino and Spanish surnames here routinely
 * carry a particle — Delos Reyes, De la Cruz, San Juan — and taking the last
 * word alone turns "Angel Delos Reyes" into AR while taking the first two
 * turns it into AD. The surname starts at the particle, so it is DR either
 * way, which is what the person themselves would write.
 */
const PARTICLE = /^(delos|dela|della|del|de|los|las|van|von|san|santa|santo|st)$/i;

export function initialsOf(name = '') {
  const parts = String(name).split(/\s+/).filter(Boolean);
  if (!parts.length) return '';
  if (parts.length === 1) return parts[0][0].toUpperCase();
  let surname = parts.length - 1;
  while (surname > 1 && PARTICLE.test(parts[surname - 1])) surname -= 1;
  return (parts[0][0] + parts[surname][0]).toUpperCase();
}

/* What an appointment is FOR, in the words the office uses.
 *
 * Mirrors Appointment.purpose on the server. It lives beside the other
 * per-child vocabulary because four screens and the left rail all label the
 * same three values, and they were copied into three of them.
 */
export const PURPOSE_LABEL = {
  pre_assessment: 'Pre-Assessment',
  session: 'Session',
  follow_up: 'Follow-up',
};

/* The session lengths a booking offers - the Calendar's booking drawer and the
 * dialog after a psychologist accepts a case. */
export const DURATIONS = [
  { v: 30, label: '30 min' }, { v: 45, label: '45 min' }, { v: 60, label: '1 hour' },
  { v: 90, label: '1 hr 30' }, { v: 120, label: '2 hours' },
];

/* How a schedule names a child (owner's decision, 24 Sep 2026).
 *
 * The server leaves `child_name` out for a social worker unless the child is
 * in their own records (backend scheduling/visibility.py), and sends the case
 * reference and the social worker whose record it is instead. This turns
 * either shape into the words on a chip: the name when there is one,
 * otherwise "C-0042 · Ref. E. Pascua". The reference is what keeps one
 * worker's many children from reading as a row of identical chips.
 */
export function shortName(full = '') {
  const parts = String(full).trim().split(/\s+/).filter(Boolean);
  if (parts.length < 2) return parts[0] || '';
  const first = parts[0];
  let i = parts.length - 1;
  while (i > 1 && PARTICLE.test(parts[i - 1])) i -= 1;
  return `${first[0]}. ${parts.slice(i).join(' ')}`;
}

export function scheduleName(a) {
  if (a.child_name) return a.child_name;
  const ref = a.case_ref || (a.child ? caseRef(a.child) : 'A child');
  // referred_by_name is the social worker whose record the child is
  // (scheduling/visibility.py); none yet means only the ISA holds it.
  return a.referred_by_name ? `${ref} · Ref. ${shortName(a.referred_by_name)}` : `${ref} · no social worker yet`;
}

/* The reasons a case was closed for. Older closures hold only the single
 * reason_category, so it stands in where the list is empty. */
export function termReasons(t) {
  if (!t) return [];
  if (Array.isArray(t.reasons) && t.reasons.length) return t.reasons;
  return t.reason_category ? [t.reason_category] : [];
}
