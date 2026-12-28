import { SOCIAL_WORK } from './roles';

/* Each deterministic care-gap rule, in the words the person acting on it would
 * use, plus where that action happens. The rules themselves live in
 * backend/clinical/care_gaps.py — this only names them.
 *
 * The table is shared by the Dashboard's care-gap card and the assistant
 * panel's list_care_gaps answer, so the two cannot send the same gap to
 * different places. `to` is a path, a function of the child id, or null for
 * the child's own page. */
export const GAP_META = {
  // A psychologist's, and the ISA's (and the two booking rules, which a social
  // worker has too).
  consent_missing: { chip: 'No consent', action: 'Attach', to: '/pre-assessment', tone: 'danger' },
  pre_assessment_overdue: { chip: 'Stalled', action: 'Start', to: '/pre-assessment', tone: 'warning' },
  report_missing: { chip: 'Report due', action: 'Upload', to: '/reports', tone: 'warning' },
  follow_up_overdue: { chip: 'Overdue', action: 'Book', to: (id) => `/schedule?book=1&child=${id}`, tone: 'danger' },
  no_upcoming_appointment: { chip: 'Unbooked', action: 'Book', to: (id) => `/schedule?book=1&child=${id}`, tone: 'info' },
  self_report_concern: { chip: 'Unread words', action: 'Read', to: null, tone: 'danger' },
  // A psychologist's and a social worker's: sessions past their end that nobody marked.
  session_unmarked: { chip: 'Session not marked', action: 'Mark', to: '/schedule?panel=mark', tone: 'warning' },
  // A social worker's: the last two sessions were both no-shows.
  repeated_no_show: { chip: 'Missed two sessions in a row', action: 'Open', to: null, tone: 'danger' },
  // A social worker's (backend/clinical/care_gaps.py compute_staff_alerts)
  no_case_referral: { chip: 'No referral', action: 'Upload', to: (id) => `/reports?upload=1&child=${id}`, tone: 'danger' },
  no_psychologist: { chip: 'Unassigned', action: 'Assign', to: (id) => `/children?edit=${id}`, tone: 'warning' },
  no_signed_consent: { chip: 'No consent', action: 'Open', to: null, tone: 'warning' },
  survey_unanswered: { chip: 'Survey waiting', action: 'Resend', to: (id) => `/report/child/${id}?tab=voice`, tone: 'info' },
};

// Gaps whose action is a Psychologist-only screen (/pre-assessment). Every
// other role reads the same gap but cannot work in that screen, so for them the
// action is the child's own page, where the consent and the pre-assessment
// can be seen.
const PSYCHOLOGIST_ONLY = new Set(['consent_missing', 'pre_assessment_overdue']);

/* `role` is the viewer's role_name. */
export function gapMeta(type, severity, role) {
  const meta = GAP_META[type] || { chip: 'Follow up', action: 'Open', to: null, tone: severity };
  // Held or missed is recorded by the session's psychologist (or the ISA).
  if (type === 'session_unmarked' && SOCIAL_WORK.includes(role)) {
    return { ...meta, action: 'Open calendar', to: '/schedule' };
  }
  if (role !== 'Psychologist' && PSYCHOLOGIST_ONLY.has(type)) {
    return { ...meta, action: 'Open', to: null };
  }
  // ?upload=1&child= opens the REFERRAL upload for anyone but a psychologist,
  // so only a psychologist is sent there with the child.
  if (role === 'Psychologist' && type === 'report_missing') {
    return { ...meta, to: (id) => `/reports?upload=1&child=${id}` };
  }
  return meta;
}

// The panel's buttons have room to say what opens. The Dashboard's chips keep
// the short words.
const BUTTON = {
  no_case_referral: 'Upload referral',
  report_missing: 'Upload report',
  self_report_concern: 'Open record',
  no_signed_consent: 'Open record',
};
export function gapButton(meta, type, role) {
  // Held or missed is the psychologist's to record; the rest open the Calendar.
  if (type === 'session_unmarked' && SOCIAL_WORK.includes(role)) return 'Open the Calendar';
  if (meta.action === 'Open') return 'Open record';
  return BUTTON[type] || meta.action;
}

/* Where a gap's action goes: its own screen, else the child's page. */
export function gapTarget(g, role) {
  const { to } = gapMeta(g.type, g.severity, role);
  const path = typeof to === 'function' ? to(g.child_id) : to;
  return path || `/report/child/${g.child_id}`;
}
