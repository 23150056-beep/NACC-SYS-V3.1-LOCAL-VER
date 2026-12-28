/* Everything dated on the child's record in one stream, newest first. Built only
 * from the report payload and the calendar's rows for this child, as the server
 * gave them to this account, so it shows nobody anything new. */
import { reportTypeLabel } from '../../config/caseData';
import { agencyDay } from '../../utils/time';
import { PURPOSE_LABEL } from '../../utils/child';

export const KINDS = [
  { key: 'session', label: 'Sessions', one: 'Session', icon: 'calendar-check' },
  { key: 'remark', label: 'Remarks', one: 'Remark', icon: 'pencil', tab: 'remarks', tabName: 'Remarks' },
  { key: 'result', label: 'Results', one: 'Result entry', icon: 'clipboard-list', tab: 'instruments', tabName: 'Results & reports' },
  { key: 'report', label: 'Reports', one: 'Psychological report', icon: 'file-text', tab: 'instruments', tabName: 'Results & reports' },
  { key: 'pa', label: 'Pre-assessments', one: 'Pre-assessment', icon: 'clipboard-check', tab: 'overview', tabName: 'Overview' },
];

const HELD = { completed: 'Completed', no_show: 'No-show', cancelled: 'Cancelled' };

export function timelineItems(data, sessions = [], now = Date.now()) {
  const out = [];
  sessions.forEach((a) => out.push({
    kind: 'session', id: a.id, when: a.start, timed: true, by: a.psychologist_name,
    title: `${PURPOSE_LABEL[a.purpose] || 'Session'} · ${HELD[a.status] || (new Date(a.start).getTime() > now ? 'Booked' : 'Not marked yet')}`,
  }));
  (data.remarks || []).forEach((n) => out.push({ kind: 'remark', id: n.id, when: n.date || n.created_at, title: n.author_name || '—', text: n.text }));
  (data.result_entries || []).forEach((r) => out.push({
    kind: 'result', id: r.id, when: r.date || r.created_at,
    title: [r.instrument_title || 'General findings', r.classification].filter(Boolean).join(' · '),
    text: r.summary, by: r.entered_by_name,
  }));
  (data.reports || []).forEach((f) => out.push({
    kind: 'report', id: f.id, when: f.created_at, title: f.original_filename,
    text: [reportTypeLabel(f.report_type), f.coverage].filter(Boolean).join(' · '), by: f.author_name, file: f,
  }));
  (data.pre_assessments || []).forEach((p) => out.push({
    kind: 'pa', id: p.id, when: p.date || p.created_at,
    title: p.status.replace('_', ' ').replace(/^./, (c) => c.toUpperCase()),
    text: (p.instrument_titles || []).join(', '), by: p.psychologist_name,
  }));
  return out.sort((a, b) => agencyDay(b.when).localeCompare(agencyDay(a.when))
    || (a.kind === b.kind ? String(b.when).localeCompare(String(a.when)) || b.id - a.id : 0));
}

