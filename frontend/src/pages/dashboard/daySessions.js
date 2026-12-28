import { useEffect, useState } from 'react';
import { agencyParts } from '../../utils/time';
import { SESSION_MINUTES } from '../../utils/child';

/* Where each of today's sessions stands, from the clock: the figures carry
 * "HH:MM" and a status, and "Next" is only the first one still to come. */
export const SESSION_STATE = {
  done: { label: 'Done', tone: 'var(--success-700)' },
  missed: { label: 'No-show', tone: 'var(--warning-700)' },
  unmarked: { label: 'Not marked', tone: 'var(--warning-700)' },
  now: { label: 'Now', tone: 'var(--blue-700)' },
  next: { label: 'Next', tone: 'var(--blue-700)' },
  later: { label: 'Later', tone: 'var(--text-muted)' },
};

export const minutesOf = (time) => {
  const [h, m] = String(time).split(':').map(Number);
  return h * 60 + (m || 0);
};

export function withStates(sessions, now) {
  const p = agencyParts(now);
  const nowMin = p.hour * 60 + p.minute;
  let nextTaken = false;
  return [...sessions].sort((a, b) => minutesOf(a.time) - minutesOf(b.time)).map((a) => {
    const start = minutesOf(a.time);
    const end = start + (a.duration_minutes || SESSION_MINUTES);
    let state = 'later';
    if (a.status === 'completed') state = 'done';
    else if (a.status === 'no_show') state = 'missed';
    else if (end <= nowMin) state = 'unmarked';
    else if (start <= nowMin) state = 'now';
    else if (!nextTaken) { state = 'next'; nextTaken = true; }
    return { ...a, start_min: start, end_min: end, state };
  });
}

// A clock that ticks, and ticks again on return to the page.
export function useNow(ms = 30000) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const tick = () => setNow(new Date());
    const id = setInterval(tick, ms);
    document.addEventListener('visibilitychange', tick);
    return () => { clearInterval(id); document.removeEventListener('visibilitychange', tick); };
  }, [ms]);
  return now;
}
