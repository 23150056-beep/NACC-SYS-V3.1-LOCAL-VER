import { gapButton, gapMeta, gapTarget } from '../config/careGaps';
import { SOCIAL_WORK } from '../config/roles';
import { PURPOSE_LABEL, scheduleName } from './child';
import { waitsOnOther } from './childRun';
import { agencyParts, clock } from './time';

/* What is waiting on this person right now, from the figures the Dashboard
 * already holds. Pure: the same input gives the same board. Every sentence
 * says only what the data says - a session has a start time and no length, so
 * it has "started", never "in progress". */

const ROWS = 3;
const SOON_MINUTES = 60;

const minutesOf = (hhmm) => {
  const [h, m] = String(hhmm).split(':').map(Number);
  return h * 60 + m;
};
const purposeOf = (a) => (PURPOSE_LABEL[a.purpose] || 'Session');
const sessionLink = (a) => ({ label: 'Open session', to: `/schedule?appointment=${a.id}` });

// Today's sessions still marked scheduled, earliest first, with minutes to go.
function scheduled(stats, now) {
  const { hour, minute } = agencyParts(now);
  const at = hour * 60 + minute;
  return (stats.today_schedule || [])
    .filter((a) => a.status === 'scheduled' && a.time)
    .map((a) => ({ a, inMinutes: minutesOf(a.time) - at }))
    .sort((x, y) => x.inMinutes - y.inMinutes);
}

function upcomingItem({ a, inMinutes }, detail) {
  return {
    key: `session-${a.id}`,
    tone: 'brand',
    title: `${scheduleName(a)} at ${clock(a.time)}`,
    detail: detail || (inMinutes === 0 ? 'Starts now' : `Starts in ${inMinutes} min`) + ` · ${purposeOf(a)}`,
    action: sessionLink(a),
    childId: a.child_id ?? null,
  };
}

// One item per child, in the order the server ranked the gaps.
function byChild(gaps, role) {
  const groups = new Map();
  for (const g of gaps) {
    if (!groups.has(g.child_id)) groups.set(g.child_id, []);
    groups.get(g.child_id).push(g);
  }
  // What only the psychologist can do never leads over anything else.
  const waits = (g) => waitsOnOther(g.type, role);
  return [...groups.values()].map((list) => {
    const ordered = [...list].sort((x, y) => Number(waits(x)) - Number(waits(y)));
    const first = ordered[0];
    const meta = gapMeta(first.type, first.severity, role);
    const more = ordered.length - 1;
    return {
      waits: waits(first),
      item: {
        key: `gap-${first.child_id}`,
        tone: meta.tone,
        title: first.child_name,
        detail: more ? `${first.message} +${more} more for this child` : first.message,
        action: { label: gapButton(meta, first.type, role), to: gapTarget(first, role) },
        childId: first.child_id,
      },
    };
  });
}

function psychologistItems(stats, pendingAssignments, now) {
  const today = scheduled(stats, now);
  const soon = today.filter((s) => s.inMinutes >= 0 && s.inMinutes <= SOON_MINUTES)
    .map((s) => upcomingItem(s));
  const passed = today.filter((s) => s.inMinutes < 0);
  const unmarked = passed.map(({ a }) => ({
    key: `unmarked-${a.id}`,
    tone: 'warning',
    title: `Did the ${clock(a.time)} ${purposeOf(a).toLowerCase()} happen?`,
    detail: `${scheduleName(a)}, started at ${clock(a.time)}, not marked yet`,
    action: sessionLink(a),
    childId: a.child_id ?? null,
  }));
  const asked = pendingAssignments > 0 ? [{
    key: 'assignments',
    tone: 'warning',
    title: pendingAssignments === 1
      ? '1 child is waiting for your answer'
      : `${pendingAssignments} children are waiting for your answer`,
    detail: 'A social worker has asked you to take them.',
    action: { label: 'Answer', to: '/children' },
    childId: null,
  }] : [];
  // The "did it happen" row already says so for that child.
  const said = new Set(passed.map(({ a }) => a.child_id));
  const gaps = (stats.care_gaps || [])
    .filter((g) => !(g.type === 'session_unmarked' && said.has(g.child_id)));
  return [...soon, ...unmarked, ...asked, ...byChild(gaps, 'Psychologist').map((g) => g.item)];
}

function staffItems(stats, role, now) {
  const groups = byChild(stats.care_gaps || [], role);
  const ahead = scheduled(stats, now).filter((s) => s.inMinutes >= 0)
    .map((s) => upcomingItem(s, `Later today · ${purposeOf(s.a)}`));
  return [
    ...groups.filter((g) => !g.waits).map((g) => g.item),
    ...ahead,
    ...groups.filter((g) => g.waits).map((g) => g.item),
  ];
}

// The ISA is IT support: nothing here is theirs to act on.
export function nowBoard({ role, stats = {}, pendingAssignments = 0, now = new Date() }) {
  const items = role === 'Psychologist' ? psychologistItems(stats, pendingAssignments, now)
    : SOCIAL_WORK.includes(role) ? staffItems(stats, role, now)
      : [];
  return {
    lead: items[0] || null,
    rows: items.slice(1, 1 + ROWS),
    more: Math.max(0, items.length - 1 - ROWS),
  };
}

export const waitingCount = (board) => (board.lead ? 1 : 0) + board.rows.length + board.more;
