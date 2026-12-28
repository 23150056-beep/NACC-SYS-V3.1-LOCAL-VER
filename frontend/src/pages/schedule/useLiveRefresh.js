import { useEffect, useRef, useState } from 'react';
import { isIdle, onWake } from '../../utils/idle';

/* Re-reads the Calendar every minute while the page is visible, and once when
   the tab becomes visible again. Nothing is read from an idle page
   (utils/idle.js) until somebody is back. A tick is skipped while `paused()` says
   somebody is in the middle of something (a form, the card, a dialog, a drag)
   and the next tick runs it. One refresh at a time. A test can shorten the
   interval with `window.__RACCO_LIVE_REFRESH_MS` before the page loads. */
const MINUTE = 60000;
const intervalMs = () => {
  const n = Number(typeof window !== 'undefined' && window.__RACCO_LIVE_REFRESH_MS);
  return n > 0 ? n : MINUTE;
};

export function updatedWords(updatedAt, now) {
  if (!updatedAt) return '';
  const mins = Math.floor((now - updatedAt) / MINUTE);
  if (mins < 1) return 'Updated just now';
  return `Updated ${mins} min ago`;
}

export default function useLiveRefresh({ refresh, paused, updatedAt }) {
  const refreshRef = useRef(refresh);
  const pausedRef = useRef(paused);
  refreshRef.current = refresh;
  pausedRef.current = paused;
  const running = useRef(false);

  useEffect(() => {
    const run = () => {
      if (document.visibilityState !== 'visible' || running.current || isIdle() || pausedRef.current()) return;
      running.current = true;
      Promise.resolve(refreshRef.current()).catch(() => {}).finally(() => { running.current = false; });
    };
    const id = setInterval(run, intervalMs());
    const onVisible = () => { if (document.visibilityState === 'visible') run(); };
    document.addEventListener('visibilitychange', onVisible);
    const stopWake = onWake(run);
    return () => { clearInterval(id); stopWake(); document.removeEventListener('visibilitychange', onVisible); };
  }, []);

  // The wording moves on each minute, whether or not a refresh ran.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), Math.min(intervalMs(), MINUTE));
    return () => clearInterval(id);
  }, []);
  return updatedWords(updatedAt, Math.max(now, updatedAt || 0));
}
