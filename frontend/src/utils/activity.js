/* How an audit event is described and where clicking it goes.
 *
 * These lived in Topbar.jsx and were imported back out of it by the Dashboard,
 * which made a header component look like a library. The header is now
 * AppHeader and the activity feed appears in three places — the notification
 * popover, the right rail, and My Profile — so the shared vocabulary lives
 * here instead of inside whichever screen happened to need it first.
 */

export const ACTION_META = {
  created: { icon: 'plus', color: 'var(--success-500)', bg: 'var(--success-50)' },
  updated: { icon: 'pencil', color: 'var(--blue-700)', bg: 'var(--blue-50)' },
  archived: { icon: 'archive', color: 'var(--red-700)', bg: 'var(--red-50)' },
  login: { icon: 'log-in', color: 'var(--text-body)', bg: 'var(--ink-50)' },
  // A psychologist asked to take a child, and the answer (backend
  // children/assignment.py).
  requested: { icon: 'user-plus', color: 'var(--amber-700)', bg: 'var(--amber-50)' },
  accepted: { icon: 'user-check', color: 'var(--success-700)', bg: 'var(--success-50)' },
  declined: { icon: 'user-x', color: 'var(--red-700)', bg: 'var(--red-50)' },
  withdrawn: { icon: 'undo-2', color: 'var(--text-body)', bg: 'var(--ink-50)' },
  // The case study (feature removed 17 Nov 2026; old lines remain as history): started now, and finalized or
  // reopened once those events exist (phase P2).
  finalized: { icon: 'file-check', color: 'var(--success-700)', bg: 'var(--success-50)' },
  reopened: { icon: 'undo-2', color: 'var(--amber-700)', bg: 'var(--amber-50)' },
  // A duplicate record removed by the ISA (backend children/duplicates.py).
  removed: { icon: 'trash-2', color: 'var(--red-700)', bg: 'var(--red-50)' },
  // A list of children saved to a file by the browser (backend children/views.py
  // `exported`): who took it out, which list and how many rows.
  exported: { icon: 'file-down', color: 'var(--amber-700)', bg: 'var(--amber-50)' },
  // Records moved from one social worker to another by the ISA (backend
  // children/transfer.py): who held them, who holds them now.
  transferred: { icon: 'arrow-right-left', color: 'var(--blue-700)', bg: 'var(--blue-50)' },
  // A session called off (backend scheduling/views.py `_set_status`).
  cancelled: { icon: 'x', color: 'var(--red-700)', bg: 'var(--red-50)' },
  // A session nobody marked, or a no-show (backend scheduling/unmarked.py):
  // the label is the whole sentence.
  flagged: { icon: 'alert-triangle', color: 'var(--amber-700)', bg: 'var(--amber-50)' },
};

// Worded so they read right to the psychologist asked, to the social worker
// answered and in the ISA's audit trail alike: the actor is shown beneath.
const ASSIGNMENT_TEXT = {
  requested: 'Asked to take',
  accepted: 'Accepted the case of',
  declined: 'Declined the case of',
  withdrawn: 'Withdrew the request for',
};

// A case study event names the child, never any of its text. Keyed off the
// stored action: the start is a 'created' event, and Final and Reopen are
// 'finalized' and 'reopened' ones. Anything else reads as an edit.
const CASE_STUDY_TEXT = {
  created: 'Started a case study for',
  finalized: 'Finalized the case study for',
  reopened: 'Reopened the case study for',
};

export function eventText(e) {
  if (e.action === 'login') return 'Signed in';
  // The record is gone, so the label is its case reference alone:
  // "C-0050 (duplicate of C-0049)".
  if (e.action === 'removed') {
    if (e.entity_type === 'User') return e.entity_label || 'Removed accounts';
    return `Removed duplicate record ${e.entity_label || ''}`.trim();
  }
  // The label is the whole sentence: "Exported the Records list (CSV, 40 rows)".
  if (e.action === 'exported') return e.entity_label || 'Exported a list';
  // Likewise a transfer: "Moved 9 records from R. Santos to E. Pascua", the one
  // sentence the feeds carry for a move (the line for each record is the audit
  // trail and is left out of them, backend activity/views.py).
  if (e.action === 'transferred') return e.entity_label || 'Moved records';
  if (e.action === 'flagged') return e.entity_label || 'A session needs attention';
  // The social worker's line for a filed report: the label is the child.
  if (e.entity_type === 'PsychologicalReport' && e.action === 'created') {
    return `A psychological report was filed for ${e.entity_label || 'a child'}`;
  }
  if (e.entity_type === 'CaseStudy') {
    return `${CASE_STUDY_TEXT[e.action] || 'Edited the case study for'} ${e.entity_label || 'a child'}`;
  }
  if (e.entity_type === 'Assignment') {
    return `${ASSIGNMENT_TEXT[e.action] || 'Assignment:'} ${e.entity_label || 'a child'}`;
  }
  // A referral filed or a survey started on a record (backend
  // activity/services.py tell_record_holder tells the record's social worker).
  // The label is the child's name, as for an appointment.
  if (e.entity_type === 'CaseReferral' && e.action === 'created') {
    return `Filed a case referral for ${e.entity_label || 'a child'}`;
  }
  // A session booked, moved, called off or given an outcome. A cancel is
  // stored as "cancelled"; a move and an outcome are both "updated", so that
  // line says changed and the card it opens shows the session as it stands.
  if (e.entity_type === 'Appointment' && e.action === 'created') {
    return `Booked a session for ${e.entity_label || 'a child'}`;
  }
  if (e.entity_type === 'Appointment' && e.action === 'cancelled') {
    return `Cancelled the session for ${e.entity_label || 'a child'}`;
  }
  if (e.entity_type === 'Appointment' && e.action === 'updated') {
    return `Changed the session for ${e.entity_label || 'a child'}`;
  }
  if (e.entity_type === 'OpinionnaireInvite' && e.action === 'created') {
    return `Started a survey for ${e.entity_label || 'a child'}`;
  }
  // A self sign-up's two lines carry their whole sentence ("ana@gmail.com - signed up",
  // "Ana Cruz - finished setting up as Staff"): "Added user" in front reads wrong.
  if (e.action === 'created' && e.category === 'security' && e.entity_type === 'User' && e.entity_label) return e.entity_label;
  const verb = e.action === 'created' ? 'Added' : e.action === 'updated' ? 'Edited' : 'Archived';
  const type = (e.entity_type || '').toLowerCase();
  return `${verb} ${type}${e.entity_label ? ` ${e.entity_label}` : ''}`.trim();
}

export function eventDestination(e, role) {
  const type = (e.entity_type || '').toLowerCase();
  // The sentence names nobody's record, and reaches the worker the records left
  // (for whom a child's page is a 404 now) as well as the one they went to;
  // Records is right for both, and for the ISA.
  if (e.action === 'transferred') return '/children';
  // A psychologist's answer lives on their Dashboard: the child is not
  // theirs yet (or, after a transfer, no longer), so its page would 404.
  if (type === 'assignment') {
    if (role === 'Psychologist') return '/';
    return e.entity_id ? `/report/child/${e.entity_id}` : '/children';
  }
  if (type === 'child') return e.entity_id ? `/report/child/${e.entity_id}` : '/children';
  // The id is the child's. Old case study lines remain in the history; the
  // feature was removed on 17 Nov 2026, so they open the child's page.
  if (type === 'casestudy') return e.entity_id ? `/report/child/${e.entity_id}` : '/children';
  // The id is the report's, not the child's: Results & Reports lists it.
  if (type === 'psychologicalreport') return '/reports';
  if (type === 'guardian') return '/children';
  if (type === 'appointment') return e.entity_id ? `/schedule?appointment=${e.entity_id}` : '/schedule';
  // These two lines carry the referral's or the survey's own id, not the
  // child's, so the page that lists the records is the honest destination.
  if (type === 'casereferral' || type === 'opinionnaireinvite') return '/children';
  if (type === 'availabilityblock') return '/schedule';
  if (['instrumentcatalog', 'instrument', 'agencyformtemplate', 'questionnaire'].includes(type)) return '/instruments';
  if (e.category === 'user' || e.category === 'security' || type === 'user') {
    return role === 'Administrator' ? '/users' : '/';
  }
  return '/';
}
