/* The agency's clock. The agency works in ONE zone, the backend's TIME_ZONE,
 * and the server words its own prose in it (config/clock.py). A browser set to
 * another zone must still show the same hour and judge "today" on the same day,
 * so every date or time a person reads, and every "which agency day is this"
 * decision, goes through this file instead of the Date getters.
 *
 * This file imports nothing, so Node can load it directly (scripts/agency-time
 * .test.mjs). utils/time.js re-exports all of it.
 *
 * The zone below is pinned to settings.TIME_ZONE by
 * backend/config/tests/test_agency_time_zone.py, which reads this statement
 * with a regex: keep it on one line, in single quotes.
 *
 * Wall-clock bridge: react-big-calendar places events by the LOCAL getters of
 * the Dates it is given. For it only, toWall() builds a Date whose local
 * fields are the agency's wall clock, and fromWall() turns one back into the
 * naive 'YYYY-MM-DDTHH:MM:00' string the server reads in TIME_ZONE. Only
 * toWall, addWallMinutes, wallClock and fromWall (and agencyNowWall, through
 * toWall) read getHours/getMinutes of a Date; nothing else should, and
 * scripts/check-local-time.mjs guards exactly that (getHours, getMinutes and
 * toLocaleTimeString only). getDate/getDay elsewhere are fine on a Date built
 * from a day or a wall Date, never on an instant.
 *
 * A NAIVE 'YYYY-MM-DDTHH:MM[:SS]' string (no Z, no offset) is agency wall
 * time, the way the server reads it in TIME_ZONE; every helper here takes its
 * parts from the string and never lets the browser's zone read it.
 *
 * Accepted residual: a wall time that does not exist in the BROWSER's zone (the
 * one-hour DST gap) is pushed forward an hour on the grid. Agency sessions are
 * 8 AM-5 PM, so real data never meets it. In a Manila browser toWall is the
 * identity.
 */

export const AGENCY_TIME_ZONE = 'Asia/Manila';

const DAY_ONLY = /^(\d{4})-(\d{2})-(\d{2})$/;
const NAIVE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?$/;
const WEEKDAYS = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };

let partsFormat = null;
const textFormats = new Map();

function toDate(value) {
  if (value instanceof Date) return value;
  if (value == null || value === '') return null;
  return new Date(value);
}

/** {year, month (1-12), day, hour (0-23), minute, weekday (0 = Sunday)} in the
 *  agency zone, or null when unreadable. A 'YYYY-MM-DD' string is a DAY, not an
 *  instant: its parts come from the string, hour 0. A NAIVE date-time string
 *  (no Z, no offset) is agency WALL time, as the server reads it: parts come
 *  from the string too. A string with Z or an offset, or a Date, is an instant
 *  and is read in the agency zone. */
export function agencyParts(value) {
  if (typeof value === 'string') {
    const n = NAIVE.exec(value);
    if (n) {
      const [year, month, day, hour, minute] = [1, 2, 3, 4, 5].map((i) => Number(n[i]));
      return { year, month, day, hour, minute, weekday: new Date(Date.UTC(year, month - 1, day)).getUTCDay() };
    }
    const m = DAY_ONLY.exec(value);
    if (m) {
      const [year, month, day] = [Number(m[1]), Number(m[2]), Number(m[3])];
      return { year, month, day, hour: 0, minute: 0, weekday: new Date(Date.UTC(year, month - 1, day)).getUTCDay() };
    }
  }
  const d = toDate(value);
  if (!d || Number.isNaN(d.getTime())) return null;
  if (!partsFormat) {
    partsFormat = new Intl.DateTimeFormat('en-US', {
      timeZone: AGENCY_TIME_ZONE,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      weekday: 'short',
      hourCycle: 'h23',
    });
  }
  const p = {};
  for (const { type, value: v } of partsFormat.formatToParts(d)) p[type] = v;
  return {
    year: Number(p.year),
    month: Number(p.month),
    day: Number(p.day),
    hour: Number(p.hour) % 24,
    minute: Number(p.minute),
    weekday: WEEKDAYS[p.weekday],
  };
}

const pad = (n, w = 2) => String(n).padStart(w, '0');

/** 'YYYY-MM-DD' of the agency day. A day-only string passes through. */
export function agencyDay(value) {
  const p = agencyParts(value);
  return p ? `${pad(p.year, 4)}-${pad(p.month)}-${pad(p.day)}` : '';
}

/** Today in the agency zone. `now` is for tests. */
export function agencyToday(now = new Date()) {
  return agencyDay(now);
}

/** Minutes since an epoch on the agency's wall clock: two of these compare and
 *  subtract correctly whether each side was a naive string or an instant. */
export function agencyWallMinutes(value) {
  const p = agencyParts(value);
  return p ? Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute) / 60000 : NaN;
}

/** Calendar arithmetic on 'YYYY-MM-DD' strings, through Date.UTC (no DST). */
export function addDays(iso, n) {
  const m = DAY_ONLY.exec(iso);
  if (!m) return '';
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]) + n));
  return `${pad(d.getUTCFullYear(), 4)}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
}

/** Whole days from a to b (b - a). */
export function dayDiff(aIso, bIso) {
  const a = DAY_ONLY.exec(aIso);
  const b = DAY_ONLY.exec(bIso);
  if (!a || !b) return NaN;
  const ms = Date.UTC(Number(b[1]), Number(b[2]) - 1, Number(b[3])) - Date.UTC(Number(a[1]), Number(a[2]) - 1, Number(a[3]));
  return Math.round(ms / 86400000);
}

/** toLocaleDateString with the agency zone forced in. The caller's locale and
 *  options are kept, so the wording is unchanged and only the zone is fixed. A
 *  day-only string is formatted from noon UTC so the day never shifts, and a
 *  naive date-time string from its own fields (agency wall time). Empty
 *  for an unreadable value. */
export function agencyDateText(value, options = {}, locale = undefined) {
  let date;
  let zone = AGENCY_TIME_ZONE;
  const m = typeof value === 'string' ? DAY_ONLY.exec(value) : null;
  const n = typeof value === 'string' ? NAIVE.exec(value) : null;
  if (m) {
    date = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]), 12));
    zone = 'UTC';
  } else if (n) {
    // Wall time: format the string's own fields, so no zone can move them.
    date = new Date(Date.UTC(Number(n[1]), Number(n[2]) - 1, Number(n[3]), Number(n[4]), Number(n[5])));
    zone = 'UTC';
  } else {
    date = toDate(value);
    if (!date || Number.isNaN(date.getTime())) return '';
  }
  const key = `${locale || ''}|${zone}|${JSON.stringify(options)}`;
  let f = textFormats.get(key);
  if (!f) {
    f = new Intl.DateTimeFormat(locale, { ...options, timeZone: zone });
    textFormats.set(key, f);
  }
  return f.format(date);
}

/* ---- Wall-clock bridge (react-big-calendar only) ---- */

/** A Date whose LOCAL getters read the agency's wall time for `value`. */
export function toWall(value) {
  const p = agencyParts(value);
  return p ? new Date(p.year, p.month - 1, p.day, p.hour, p.minute) : null;
}

/** Local field arithmetic, so a browser DST change cannot shift the end time. */
export function addWallMinutes(wall, n) {
  return new Date(wall.getFullYear(), wall.getMonth(), wall.getDate(), wall.getHours(), wall.getMinutes() + n);
}

/** "2:05 PM" from a wall Date's local getters. */
export function wallClock(wall) {
  if (!(wall instanceof Date) || Number.isNaN(wall.getTime())) return '';
  const h = wall.getHours();
  return `${h % 12 || 12}:${pad(wall.getMinutes())} ${h < 12 ? 'AM' : 'PM'}`;
}

/** Naive 'YYYY-MM-DDTHH:MM:00' from a wall Date; the server reads it in TIME_ZONE. */
export function fromWall(wall) {
  return `${pad(wall.getFullYear(), 4)}-${pad(wall.getMonth() + 1)}-${pad(wall.getDate())}T${pad(wall.getHours())}:${pad(wall.getMinutes())}:00`;
}

/** The agency's current wall time, as a wall Date. */
export function agencyNowWall() {
  return toWall(new Date());
}
