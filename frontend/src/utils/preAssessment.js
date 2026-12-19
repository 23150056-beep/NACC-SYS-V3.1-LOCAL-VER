import { clock } from './time';

/* The pre-assessment wizard's steps and the status the rest of the app shows
 * for them. `index` is the wizard's internal step number in PreAssessment.jsx
 * (1 consent, 2 interview, 3 instruments, 4 problems, 5 review, 6 done), so
 * the badge's "step index + 1" is the number the server reports; the server
 * keeps the key (clinical PreAssessment.current_step). */
export const PA_STEPS = [
  { key: 'consent', label: 'Consent', index: 1 },
  { key: 'interview', label: 'Clinical interview', index: 2 },
  { key: 'instruments', label: 'Instruments', index: 3 },
  { key: 'problems', label: 'Presenting problems', index: 4 },
  { key: 'review', label: 'Review', index: 5 },
];

// The wizard's index once the pre-assessment is completed.
export const PA_DONE_INDEX = 6;

export const stepKeyFor = (index) => PA_STEPS.find((s) => s.index === index)?.key || null;
export const stepIndexFor = (key) => PA_STEPS.find((s) => s.key === key)?.index || null;

/* progress is Child.pre_assessment_progress from the server. */
export const paProgressLabel = (progress) => progress?.label || 'Not started';

const TONES = { not_started: 'neutral', started: 'amber', in_progress: 'brand', completed: 'success' };
export const paProgressTone = (progress) => TONES[progress?.state] || 'neutral';

export const paProgressDetail = (progress) => {
  if (progress?.state !== 'in_progress' && progress?.state !== 'started') return '';
  const parts = [];
  // The server's numbering, the wizard's "step N of 6": Child is 1, Consent 2,
  // ... Review 6. Not the tracker's five-step count.
  if (progress.step_number) parts.push(`Step ${progress.step_number} of ${progress.total_steps || 6}`);
  if (progress.reassessment) parts.push('re-assessment');
  return parts.join(' · ');
};

/* The tracker: when each step was started, last edited and done. The server
 * sends five entries { step, label, started_at, last_edited_at, done_at,
 * seconds } (clinical/step_times.py). Times are the 12-hour clock via clock(),
 * never toLocaleTimeString. */
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const dayKey = (d) => d.getFullYear() * 10000 + d.getMonth() * 100 + d.getDate();

/** "Today, 9:30 AM" · "Yesterday, 9:30 AM" · "Nov 3, 9:30 AM" (+ year when not this year). */
export function formatStepMoment(iso, now = new Date()) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const time = clock(d);
  const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
  if (dayKey(d) === dayKey(now)) return `Today, ${time}`;
  if (dayKey(d) === dayKey(yesterday)) return `Yesterday, ${time}`;
  const year = d.getFullYear() === now.getFullYear() ? '' : `, ${d.getFullYear()}`;
  return `${MONTHS[d.getMonth()]} ${d.getDate()}${year}, ${time}`;
}

/** "45 sec" · "12 min" · "1 hr 5 min" · "2 days 3 hr". */
export function formatDuration(seconds) {
  if (seconds == null || Number.isNaN(Number(seconds))) return '';
  const total = Math.max(0, Math.round(Number(seconds)));
  if (total < 60) return `${total} sec`;
  const mins = Math.round(total / 60);
  if (mins < 60) return `${mins} min`;
  const hours = Math.floor(mins / 60);
  const restMin = mins % 60;
  if (hours < 24) return restMin ? `${hours} hr ${restMin} min` : `${hours} hr`;
  const days = Math.floor(hours / 24);
  const restHr = hours % 24;
  const dayWord = `${days} ${days === 1 ? 'day' : 'days'}`;
  return restHr ? `${dayWord} ${restHr} hr` : dayWord;
}

/** The single most relevant short line for one step entry. */
export function stepSummary(entry, now = new Date()) {
  if (!entry) return 'Not started';
  if (entry.done_at) {
    const spent = entry.seconds != null ? ` · ${formatDuration(entry.seconds)}` : '';
    return `Done ${formatStepMoment(entry.done_at, now)}${spent}`;
  }
  if (entry.last_edited_at) return `Edited ${formatStepMoment(entry.last_edited_at, now)}`;
  if (entry.started_at) return `Started ${formatStepMoment(entry.started_at, now)}`;
  return 'Not started';
}

/** Short moment for a narrow place: "10:06 AM" today, "Nov 3" any other day. */
export function shortMoment(iso, now = new Date()) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  if (dayKey(d) === dayKey(now)) return clock(d);
  const year = d.getFullYear() === now.getFullYear() ? '' : ` ${d.getFullYear()}`;
  return `${MONTHS[d.getMonth()]} ${d.getDate()}${year}`;
}

/** The short line under a wizard rail step: "Done 9:14 AM · 9 min",
 *  "Edited 10:06 AM", "Started 9:58 AM", "Not started". */
export function stepRailLine(entry, now = new Date()) {
  if (!entry) return 'Not started';
  if (entry.done_at) {
    const spent = entry.seconds != null ? ` · ${formatDuration(entry.seconds)}` : '';
    return `Done ${shortMoment(entry.done_at, now)}${spent}`;
  }
  if (entry.last_edited_at) return `Edited ${shortMoment(entry.last_edited_at, now)}`;
  if (entry.started_at) return `Started ${shortMoment(entry.started_at, now)}`;
  return 'Not started';
}

/** The entry for one step key out of a list of entries. */
export const stepEntry = (entries, key) => (entries || []).find((e) => e.step === key) || null;

/* THE rule for "pre-assessment not finished", read by Records' and Monitoring's
 * tiles: the child's progress state is not 'completed'. A live re-assessment is
 * state 'in_progress', so a child with one counts as not finished although
 * Child.pre_assessment_status still says Completed. */
export const paNotFinished = (child) => child?.pre_assessment_progress?.state !== 'completed';

/* The pre-assessment word a Records row shows: the pipeline word, except that a
 * completed child with a live re-assessment reads as Monitoring's label. */
export const paRecordWord = (child) => (
  child?.pre_assessment_status === 'Completed' && paNotFinished(child)
    ? paProgressLabel(child.pre_assessment_progress)
    : child?.pre_assessment_status
);

// Child.pre_assessment_progress states that mean a row is open.
export const paIsOpen = (progress) => progress?.state === 'started' || progress?.state === 'in_progress';

/* One reading of the census's `by_pre_assessment` for every tile, so they agree
 * with Monitoring. `reassessing` children are inside `completed` but have a live
 * re-assessment open: they count as not finished, never as finished too.
 * notFinished + finished is the active count. Missing keys are 0 ({} is the
 * CensusContext default). */
export function preAssessmentCounts(byPa) {
  const n = (k) => Number(byPa?.[k]) || 0;
  const reassessing = n('reassessing');
  return {
    notFinished: n('not_started') + n('in_progress') + reassessing,
    finished: Math.max(0, n('completed') - reassessing),
    inProgress: n('in_progress') + reassessing,
    reassessing,
  };
}
