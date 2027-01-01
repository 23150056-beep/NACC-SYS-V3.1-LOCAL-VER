import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import api, { FRESH_MS, WRITE_EVENT, writeStamp } from '../api/client';
import { getAccess } from '../api/session';
import { agencyToday } from '../utils/time';
import { isIdle, onWake } from '../utils/idle';
import { useAuth } from './AuthContext';
import { confirmIsOpen } from './ConfirmContext';

/* /reports/dashboard/ answers two screens at once: the Dashboard's own body
 * and the right rail's census, day and care-gap counts. Fetched here so the
 * two share one request and cannot disagree — the rail showing "9 care gaps"
 * beside a list of four was the previous arrangement's failure mode.
 *
 * The range control on the Dashboard lives here too, because changing it has
 * to re-fetch the figures the rail is reading.
 */
const EMPTY = {
  census: { active: 0, inactive: 0, by_case_type: {}, by_pre_assessment: {} },
  total_children: 0,
  today_schedule: [], availability_today: [], intake_vs_termination: [],
  trend: [], per_psychologist: [], by_case_type: {}, care_gaps: [],
  pre_assessed_per_psychologist: [],
};

const CensusContext = createContext(null);

// Each answer is tagged with whose it is, so another person never reads it.
const BLANK = { owner: null, stats: EMPTY, loaded: false, failed: false, day: '', at: null };
const NONE = [];
const NO_COUNT = { owner: null, count: 0, list: NONE, loaded: false, failed: false, day: '' };

// Somebody is in the middle of something: a timed refresh waits.
export const busyWithDialog = () => confirmIsOpen() || !!document.querySelector('[aria-modal="true"]');

// The agency's date figures were fetched on: yesterday's are not today's board.
export const localDay = () => agencyToday();

export function CensusProvider({ children }) {
  const { user } = useAuth();
  // Nothing is asked while a password change is forced: the server refuses it.
  // Clearing the flag changes this, which asks.
  const userId = user && !user.must_change_password ? user.id : null;
  const [census, setCensus] = useState(BLANK);
  const [range, setRange] = useState('monthly');
  const [assignments, setAssignments] = useState(NO_COUNT);
  const isPsych = user?.role_name === 'Psychologist';
  // Only the newest request of each kind may write.
  const seq = useRef({ census: 0, assignments: 0 });
  const lastAsked = useRef(0);

  // `quiet` (the timed refresh) never raises the "could not be refreshed" flag.
  const refresh = useCallback(({ quiet = false } = {}) => {
    if (!getAccess() || userId == null) return Promise.resolve();
    lastAsked.current = Date.now();
    const mine = ++seq.current.census;
    return api.get(`/reports/dashboard/?range=${range}`)
      .then((r) => {
        if (mine !== seq.current.census) return;
        setCensus({ owner: userId, stats: { ...EMPTY, ...r.data }, loaded: true, failed: false, day: localDay(), at: Date.now() });
      })
      // Recorded rather than announced: this context feeds the right rail on
      // every screen. A failed refresh keeps the figures already held; only a
      // failed first load is EMPTY, which the Dashboard says in words.
      .catch(() => {
        if (mine !== seq.current.census) return;
        setCensus((c) => {
          if (c.owner === userId && c.loaded) return quiet ? c : { ...c, failed: true };
          return { owner: userId, stats: EMPTY, loaded: false, failed: true, day: '', at: null };
        });
      });
  }, [range, userId]);

  useEffect(() => { refresh(); }, [refresh]);

  // The last read of the pending requests: out, or how old.
  const asked = useRef({ owner: null, at: 0, stamp: -1, promise: null });

  /* Children a psychologist has been asked to take and has not answered
   * (children/assignment.py). The badge on Records has to be right on every
   * other screen, or the question sits until somebody happens to open the page
   * it is on. The "Waiting for your answer" panel reads this same list, so the
   * two are one request. */
  const refreshPendingAssignments = useCallback(() => {
    if (!isPsych || userId == null) return Promise.resolve();
    const mine = ++seq.current.assignments;
    const read = { owner: userId, at: Date.now(), stamp: writeStamp(), promise: null };
    read.promise = api.get('/assignment-requests/', { params: { status: 'pending' } })
      .then((r) => {
        if (mine !== seq.current.assignments) return;
        const list = r.data || [];
        setAssignments({ owner: userId, count: list.length, list, loaded: true, failed: false, day: localDay() });
      })
      // A failed refresh keeps the number it had.
      .catch(() => {
        if (mine !== seq.current.assignments) return;
        read.at = 0;
        setAssignments((c) => (c.owner === userId
          ? { ...c, failed: true }
          : { ...NO_COUNT, owner: userId, failed: true }));
      })
      .finally(() => { read.promise = null; });
    asked.current = read;
    return read.promise;
  }, [isPsych, userId]);

  // As a screen opens: joins a read already out, and asks nothing when the
  // answer is fresh and this tab has changed nothing since.
  const revalidatePendingAssignments = useCallback(() => {
    const { owner, at, stamp, promise } = asked.current;
    if (owner === userId && stamp === writeStamp()) {
      if (promise) return promise;
      if (Date.now() - at < FRESH_MS) return Promise.resolve();
    }
    return refreshPendingAssignments();
  }, [userId, refreshPendingAssignments]);

  useEffect(() => { revalidatePendingAssignments(); }, [revalidatePendingAssignments]);

  const refreshAll = useCallback((options) => Promise.all(
    [refresh(options), refreshPendingAssignments()],
  ), [refresh, refreshPendingAssignments]);

  // Opening the assistant or coming back to the tab asks again, at most once a
  // minute.
  const refreshIfStale = useCallback(() => {
    if (Date.now() - lastAsked.current < 60000) return;
    refreshAll({ quiet: true });
  }, [refreshAll]);

  // After any save anywhere, once the saves have settled.
  useEffect(() => {
    let timer = null;
    const onWrite = () => {
      clearTimeout(timer);
      timer = setTimeout(() => refreshAll(), 1500);
    };
    const onBack = () => { if (document.visibilityState === 'visible' && !busyWithDialog()) refreshIfStale(); };
    // Every minute while the page is in view and somebody is at it.
    const every = setInterval(() => {
      if (document.visibilityState === 'visible' && !isIdle() && !busyWithDialog()) refreshAll({ quiet: true });
    }, 60000);
    const stopWake = onWake(onBack);
    window.addEventListener(WRITE_EVENT, onWrite);
    window.addEventListener('focus', onBack);
    document.addEventListener('visibilitychange', onBack);
    return () => {
      clearTimeout(timer);
      clearInterval(every);
      stopWake();
      window.removeEventListener(WRITE_EVENT, onWrite);
      window.removeEventListener('focus', onBack);
      document.removeEventListener('visibilitychange', onBack);
    };
  }, [refreshAll, refreshIfStale]);

  const value = useMemo(() => {
    const mine = census.owner === userId ? census : BLANK;
    const asg = assignments.owner === userId ? assignments : NO_COUNT;
    return {
      stats: mine.stats, range, setRange,
      loading: !mine.loaded && !mine.failed, loaded: mine.loaded, failed: mine.failed,
      day: mine.day, updatedAt: mine.at, refresh, refreshAll, refreshIfStale,
      pendingRequests: asg.list, revalidatePendingAssignments,
      pendingAssignments: asg.count, assignmentsDay: asg.day, assignmentsLoaded: asg.loaded,
      assignmentsFailed: asg.failed, refreshPendingAssignments,
    };
  }, [census, assignments, userId, range, refresh, refreshAll, refreshIfStale,
    refreshPendingAssignments, revalidatePendingAssignments]);
  return <CensusContext.Provider value={value}>{children}</CensusContext.Provider>;
}

export function useCensus() {
  return useContext(CensusContext) || {
    stats: EMPTY, range: 'monthly', setRange: () => {}, loading: false, loaded: false, failed: false,
    day: '', updatedAt: null, assignmentsDay: '',
    refresh: () => {}, refreshAll: () => {}, refreshIfStale: () => {},
    pendingRequests: NONE, revalidatePendingAssignments: () => {},
    pendingAssignments: 0, assignmentsLoaded: false, assignmentsFailed: false,
    refreshPendingAssignments: () => {},
  };
}
