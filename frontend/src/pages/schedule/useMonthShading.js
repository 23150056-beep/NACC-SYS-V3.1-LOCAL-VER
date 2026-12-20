import { useCallback, useEffect, useRef, useState } from 'react';
import api from '../../api/client';
import { agencyParts } from '../../utils/time';

const pad = (n) => String(n).padStart(2, '0');
const monthKey = (y, m) => `${y}-${pad(m + 1)}`;

/* The months a month grid draws: the one in view and the days of its
   neighbours that spill into the first and last rows. */
export function monthsOnScreen(date) {
  // The server refuses a month already over, so it is not asked.
  const now = agencyParts(new Date());
  const thisMonth = monthKey(now.year, now.month - 1);
  const last = new Date(now.year, now.month - 1 + 12, 1);
  const lastMonth = monthKey(last.getFullYear(), last.getMonth());
  const y = date.getFullYear();
  const m = date.getMonth();
  return [-1, 0, 1].map((n) => {
    const d = new Date(y, m + n, 1);
    return monthKey(d.getFullYear(), d.getMonth());
  }).filter((k) => k >= thisMonth && k <= lastMonth);
}

/* Open / full / away / day off for each day of the months on screen, for ONE
   psychologist, as the server's month answer says it (no child: the booking
   rule with nothing about a child in it). The browser never works out whether
   a time is open; it draws what it was told.

   Cached per (psychologist, month) for the life of the page. `invalidate()`
   drops it all after a booking, move, cancel, outcome or a change of hours or
   leave. Each invalidation starts a new generation, and a reply that was asked
   in an older one is thrown away, so a slow answer never paints over a newer
   picture. A month the server refuses (one already past, or beyond its
   window) or fails to answer is left unshaded and not asked again until the
   next invalidation. */
export default function useMonthShading({ psychologist, date, enabled }) {
  const cache = useRef(new Map());     // key -> Map(iso -> {state, count}) | null (not shaded)
  const generation = useRef(0);
  const [gen, setGen] = useState(0);
  const stale = useRef(new Map());     // the last picture, drawn until the new answer lands (no flicker)
  const asked = useRef(new Set());     // keys in flight or settled this generation
  const [tick, setTick] = useState(0);
  const months = enabled && psychologist ? monthsOnScreen(date) : null;
  const monthsKey = months ? months.join(',') : '';

  const invalidate = useCallback(() => {
    generation.current += 1;
    stale.current = new Map([...stale.current, ...cache.current]);
    cache.current = new Map();
    asked.current = new Set();
    setGen(generation.current);
  }, []);

  useEffect(() => {
    if (!monthsKey) return;
    const mine = generation.current;
    monthsKey.split(',').forEach((month) => {
      const key = `${psychologist}|${month}`;
      if (asked.current.has(key)) return;
      asked.current.add(key);
      api.get('/availability/month/', { params: { psychologist, month } })
        .then((r) => {
          if (mine !== generation.current) return;
          stale.current.delete(key);
          cache.current.set(key, new Map(r.data.days.map((d) => [d.date, { state: d.state, count: d.slots.length }])));
          setTick((t) => t + 1);
        })
        .catch(() => {
          if (mine !== generation.current) return;
          stale.current.delete(key);
          cache.current.set(key, null);
        });
    });
  }, [psychologist, monthsKey, gen]);

  const dayState = useCallback((iso) => {
    if (!enabled || !psychologist) return null;
    const key = `${psychologist}|${iso.slice(0, 7)}`;
    return (cache.current.get(key) || stale.current.get(key))?.get(iso) || null;
    // `tick` is what makes a new answer reach the cells.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, psychologist, tick]);

  return { active: !!months, dayState, invalidate };
}
