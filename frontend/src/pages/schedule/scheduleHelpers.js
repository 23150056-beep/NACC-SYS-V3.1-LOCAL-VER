import { agencyToday, agencyNowWall, clockRange, weekdayDate } from '../../utils/time';
import { RECORDS_OWN_SESSION_OUTCOMES } from '../../config/roles';

export const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
export const PURPOSES = [
  { v: 'pre_assessment', label: 'Pre-Assessment' },
  { v: 'session', label: 'Session' },
  { v: 'follow_up', label: 'Follow-up' },
];
export const STATUS_TONE = { scheduled: 'brand', completed: 'success', no_show: 'amber', cancelled: 'neutral' };

/* What each outcome button asks before it does anything.
 *
 * `cancel` is the reason this exists. The other two are claims about a session
 * that has already happened and can be corrected by recording the other one;
 * a cancelled appointment cannot be marked completed at all — the server
 * refuses and tells you to book a new one — so it is the single button on this
 * screen that cannot be taken back. It also reads "Cancel", which everywhere
 * else in this app closes a panel.
 *
 * `consequence` is what the reader does not already know. "This cannot be
 * undone" on its own is the kind of warning people learn to click past, so
 * each says the specific thing: what stops being possible, or where it lands. */
export const OUTCOME_CONFIRM = {
  cancel: {
    tone: 'danger',
    icon: 'calendar-x',
    title: 'Cancel this session?',
    consequence: 'A cancelled session cannot be marked completed later — you would book a new one instead.',
    confirmLabel: 'Cancel the session',
    cancelLabel: 'Keep it',
  },
  complete: {
    tone: 'brand',
    icon: 'check',
    title: 'Mark this session completed?',
    consequence: 'This records that the session went ahead, and it shows on the child’s record.',
    confirmLabel: 'Mark completed',
    cancelLabel: 'Not yet',
  },
  no_show: {
    tone: 'warning',
    icon: 'alert-triangle',
    title: 'Mark this as a no-show?',
    consequence: 'This records that the child did not attend, and it stays on their record.',
    confirmLabel: 'Mark no-show',
    cancelLabel: 'Not yet',
  },
};

/* Correcting a recorded outcome says what it replaces. `from` is the status the
   session has now (completed or no-show); a scheduled one uses OUTCOME_CONFIRM
   as it is. Cancelling is final, so that wording names what is given up. */
const STATUS_WORD = { completed: 'completed', no_show: 'a no-show' };
export function confirmCopy(action, from) {
  const base = OUTCOME_CONFIRM[action];
  if (!from || from === 'scheduled') return base;
  const was = STATUS_WORD[from] || from;
  if (action === 'cancel') {
    return {
      ...base,
      title: 'Cancel this recorded session?',
      consequence: `It is recorded as ${was} now. Cancelling replaces that, and a cancelled session cannot be marked completed again — you would book a new one instead.`,
      confirmLabel: 'Yes, cancel it',
    };
  }
  if (action === 'complete') {
    return {
      ...base,
      title: 'Correct this to completed?',
      consequence: 'It is recorded as a no-show now. This changes it to a session that went ahead, and it shows on the child’s record.',
      confirmLabel: 'Yes, correct it',
    };
  }
  return {
    ...base,
    title: 'Correct this to a no-show?',
    consequence: 'It is recorded as completed now. This changes it to a session the child did not attend, and it stays on their record.',
    confirmLabel: 'Yes, correct it',
  };
}
export const SLOT_EMPTY = {
  fontSize: 12.5, color: 'var(--text-muted)', padding: '9px 12px',
  border: '1px dashed var(--border)', borderRadius: 'var(--radius-control)',
};

/* A working week is one pattern, not ten rows.

   Listing every block separately meant "Mondays 08:00-12:00 / Mondays
   13:00-17:00 / Tuesdays 08:00-12:00 / ..." — ten near-identical lines for an
   ordinary Monday-to-Friday schedule, five edits to move a lunch break, and no
   way to see the shape of somebody's week at a glance. Blocks that share a
   time and a capacity are one line with the days beside it. */
export function patternsOf(blocks) {
  const byShape = new Map();
  for (const b of blocks.filter((x) => x.date == null && x.weekday != null)) {
    const key = `${b.start_time}|${b.end_time}|${b.capacity}`;
    if (!byShape.has(key)) {
      byShape.set(key, {
        key,
        start: String(b.start_time).slice(0, 5),
        end: String(b.end_time).slice(0, 5),
        capacity: b.capacity,
        days: [],
        blocks: [],
        booked: 0,
      });
    }
    const p = byShape.get(key);
    p.days.push(b.weekday);
    p.blocks.push(b);
    p.booked += b.booked_ahead || 0;
  }
  return [...byShape.values()]
    .map((p) => ({ ...p, days: [...p.days].sort((a, b) => a - b) }))
    .sort((a, b) => a.start.localeCompare(b.start));
}

/* Which weekdays this psychologist actually works, read off their own blocks.
   The date field accepts any day, and a native <input type="date"> cannot grey
   out a weekday — so rather than let somebody wander onto a dead day and find
   out only from the empty panel underneath, the field says which days exist
   and offers the real ones. */
export function workingWeekdays(blocks, psychologistId) {
  return [...new Set(blocks
    .filter((b) => String(b.psychologist) === String(psychologistId)
                   && b.active !== false && b.weekday != null)
    .map((b) => b.weekday))].sort((a, b) => a - b);
}

/* One window a day (owner, 9 Nov 2026): a day holds a single window and its
   slot count is the day's limit, so adding availability to a day that has one
   means editing it. These read the active windows the page already holds. */
export const slotsWord = (n) => `${n} slot${n === 1 ? '' : 's'}`;
export const describeBlock = (b) => `${clockRange(b.start_time, b.end_time)}, ${slotsWord(b.capacity)}`;
export const forPsychologist = (blocks, psyId) => blocks.filter(
  (b) => b.active !== false && psyId !== '' && psyId != null
    && String(b.psychologist) === String(psyId));
export const holderOfWeekday = (list, weekday, ignoreId) => list.find(
  (b) => b.id !== ignoreId && b.date == null && Number(b.weekday) === Number(weekday));
export const holderOfDate = (list, date, ignoreId) => list.find(
  (b) => b.id !== ignoreId && date && b.date === date);

/* Days that still hold two or more active windows (data from before the rule).
   They keep working; "Combine into one" folds them into a single window with
   the earliest start, the latest end and the slots added up. */
export function crowdedDays(blocks) {
  const groups = new Map();
  for (const b of blocks.filter((x) => x.active !== false)) {
    const key = `${b.psychologist}|${b.date ? `d:${b.date}` : `w:${b.weekday}`}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(b);
  }
  return [...groups.entries()].filter(([, list]) => list.length > 1).map(([key, list]) => {
    const sorted = [...list].sort((a, b) => a.id - b.id);
    const starts = sorted.map((b) => String(b.start_time).slice(0, 5)).sort();
    const ends = sorted.map((b) => String(b.end_time).slice(0, 5)).sort();
    return {
      key, blocks: sorted, ids: sorted.map((b) => b.id),
      day: blockDay(sorted[0]), date: sorted[0].date, name: sorted[0].psychologist_name,
      start: starts[0], end: ends[ends.length - 1],
      capacity: sorted.reduce((n, b) => n + (b.capacity || 0), 0),
    };
  });
}


// The day of a wall or day Date (its local fields), never toISOString().
export const isoOf = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
export const todayIso = () => agencyToday();

/* "Mondays", or "Sat, Oct 10, 2026" for a window on one date. The list used to
   add an "s" to whichever it had, and read "2026-10-10s". */
export const blockDay = (b) => (b.date ? weekdayDate(b.date) : `${WEEKDAYS[b.weekday]}s`);

/* A leave row's days, written out: one day or "from -> to". */
export const leaveSpan = (l) => (l.starts_on === l.ends_on
  ? weekdayDate(l.starts_on)
  : `${weekdayDate(l.starts_on)} → ${weekdayDate(l.ends_on)}`);

/* Every day a leave row covers, inclusive at both ends - the server's own
   rule (scheduling/models.py Unavailability). Capped so a mistyped year cannot
   build a ten-thousand-day list. */
export function daysOfLeave(l) {
  const [y, m, d] = String(l.starts_on).split('-').map(Number);
  const [y2, m2, d2] = String(l.ends_on).split('-').map(Number);
  const out = [];
  const cursor = new Date(y, m - 1, d);
  const last = new Date(y2, m2 - 1, d2);
  for (let i = 0; i < 400 && cursor <= last; i += 1) {
    out.push(isoOf(cursor));
    cursor.setDate(cursor.getDate() + 1);
  }
  return out;
}

/* Days somebody is away, shaded on the calendar. The one thing that tells the
   people booking, before they try, that a day is closed. */
export const AWAY_STRIPES = 'repeating-linear-gradient(135deg, var(--amber-50), var(--amber-50) 7px, var(--amber-100) 7px, var(--amber-100) 14px)';

export const STATUS_COLOR = { scheduled: 'var(--fill-brand, var(--blue-600))', completed: 'var(--fill-success, var(--success-600))', no_show: 'var(--fill-noshow, var(--amber-500))', cancelled: 'var(--fill-muted, var(--text-faint))' };
export const STATUS_LABEL = { scheduled: 'Scheduled', completed: 'Completed', no_show: 'No-show', cancelled: 'Cancelled' };

/* A stable colour for each psychologist, by id: eight fixed dark tones that
   read against a white card. It marks the left edge of an event; the status
   colour stays the fill. */
export const PSYCHOLOGIST_PALETTE = [
  '#1d4ed8', '#7c3aed', '#be185d', '#b45309', '#047857', '#0e7490', '#4d7c0f', '#9f1239',
];
export const psychologistColor = (id) => PSYCHOLOGIST_PALETTE[Math.abs(Number(id) || 0) % PSYCHOLOGIST_PALETTE.length];

// The seven days of the calendar's own week (Sunday first, as the Week view
// draws it) holding `date`, as ISO days.
export function weekDays(date = agencyNowWall()) {
  const start = new Date(date.getFullYear(), date.getMonth(), date.getDate() - date.getDay());
  return Array.from({ length: 7 }, (_, i) => isoOf(new Date(start.getFullYear(), start.getMonth(), start.getDate() + i)));
}

/* Whoever may record this session's outcome: the ISA on any, and the session's
   own psychologist (a Staff account that holds it as its psychologist too).
   The same rule as the server's, so a button is offered only where it would be
   allowed. The card and the Today row both ask this. */
export const canRecordOutcome = (appt, user, role) => role === 'Administrator'
  || (RECORDS_OWN_SESSION_OUTCOMES.includes(role) && String(appt.psychologist) === String(user?.id));

/* Whether this role may reschedule this session: a scheduled one whose child
   the asker can see by name. The card's Reschedule button and the calendar's
   drag both ask this, so a drag is offered only where the button is. The
   server still decides every move. */
export const canReschedule = (appt, canBook) => !!canBook && appt.status === 'scheduled' && !appt.name_hidden;

/* A session can be dragged to a new time when it can be rescheduled and has
   not started. */
export const canDragReschedule = (appt, canBook, now = new Date()) => canReschedule(appt, canBook) && new Date(appt.start) > now;

/* The sessions the toolbar's filters leave showing: one psychologist, the
   statuses not hidden, and "Only my children". The calendar and the Today tab
   both read it, so they cannot disagree about what is on screen. */
export const filterAppointments = (appointments, { calPsy, hiddenStatuses, onlyMine }) => appointments
  .filter((a) => !calPsy || String(a.psychologist) === String(calPsy))
  .filter((a) => !hiddenStatuses.has(a.status))
  // A row with a name on it is one the social worker may see by name: theirs.
  .filter((a) => !onlyMine || !a.name_hidden);

/* "in 20 min", "in 1 hr 5 min", "in 3 hr": how far off a start is, from a
   whole number of minutes. */
export function inWords(minutes) {
  if (minutes < 1) return 'now';
  if (minutes < 60) return `in ${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return `in ${h} hr${m ? ` ${m} min` : ''}`;
}


/* The server's rule (scheduling/unmarked.py): still "scheduled" 30 minutes after
 * its end. A flag on the calendar; nothing is marked for anyone. */
export const UNMARKED_GRACE_MIN = 30;
export function isUnmarked(a, now = new Date()) {
  if (!a || a.status !== 'scheduled') return false;
  const end = new Date(a.start).getTime() + (a.duration_minutes || 60) * 60000;
  return end + UNMARKED_GRACE_MIN * 60000 <= now.getTime();
}
