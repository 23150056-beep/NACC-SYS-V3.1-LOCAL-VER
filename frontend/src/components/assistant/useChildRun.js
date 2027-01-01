import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { useCensus } from '../../context/CensusContext';
import { useDesk } from '../../context/DeskContext';
import { SOCIAL_WORK } from '../../config/roles';
import * as runs from '../../utils/childRun';
import { officerGaps } from '../../utils/nowBoard';

/* The walk through waiting children (utils/childRun.js), kept in this tab's
 * sessionStorage as ids only so a reload resumes it. Signing out clears it
 * (api/session.js clearTokens). Names come from the figures on screen, or ones
 * seen earlier in memory. It saves nothing to the server and goes nowhere by
 * itself. */

function read(userId) {
  try {
    return userId == null ? null : runs.parseRun(sessionStorage.getItem(runs.RUN_KEY), userId);
  } catch {
    return null;
  }
}

function write(run) {
  try {
    if (run) sessionStorage.setItem(runs.RUN_KEY, JSON.stringify(run));
    else sessionStorage.removeItem(runs.RUN_KEY);
  } catch { /* storage blocked: the run lasts until a reload */ }
}

export function useChildRun() {
  const { user } = useAuth();
  const { stats, loaded, refresh } = useCensus();
  const userId = user?.id;
  const role = user?.role_name;
  const allowed = SOCIAL_WORK.includes(role) || role === 'Psychologist';
  const [stored, setStored] = useState(() => read(userId));
  const run = allowed && stored?.userId === userId ? stored : null;
  const { data: desk } = useDesk();
  const gaps = useMemo(() => stats.care_gaps || [], [stats.care_gaps]);
  // The Officer's walk starts with what their follow-up row counts. Only that:
  // a child's tasks are read from every gap, or a hidden one would look done.
  const walk = useMemo(() => (role === 'Officer' ? officerGaps(gaps, desk) : gaps), [role, gaps, desk]);

  const commit = useCallback((next) => { write(next); setStored(next); }, []);
  useEffect(() => { setStored(read(userId)); }, [userId]);

  // A new gap joins its child. Only from figures that loaded.
  useEffect(() => {
    if (!run || !loaded) return;
    const next = runs.learn(run, gaps);
    if (next !== run) commit(next);
  }, [run, loaded, gaps, commit]);

  const names = useRef({ userId, map: new Map() });
  if (names.current.userId !== userId) names.current = { userId, map: new Map() };
  [...gaps, ...(stats.today_schedule || [])].forEach((r) => {
    if (r.child_name) names.current.map.set(r.child_id, r.child_name);
  });

  // Coming back to the tab during a run asks again at once.
  const active = Boolean(run);
  useEffect(() => {
    if (!active) return undefined;
    const onBack = () => { if (document.visibilityState === 'visible') refresh(); };
    document.addEventListener('visibilitychange', onBack);
    return () => document.removeEventListener('visibilitychange', onBack);
  }, [active, refresh]);

  const atEnd = Boolean(run) && run.index >= run.ids.length;
  const id = run && !atEnd ? run.ids[run.index] : null;
  const tasks = id != null && loaded ? runs.tasksOf(run, id, gaps, role) : [];
  const queue = allowed && loaded ? runs.queueOf(walk, role) : [];

  return {
    active,
    loaded,
    role,
    atEnd,
    id,
    name: (id != null && names.current.map.get(id)) || null,
    position: run ? run.index + 1 : 0,
    total: run ? run.ids.length : 0,
    passed: run ? run.passed.length : 0,
    tasks,
    open: id != null && loaded ? runs.openCount(gaps, id, role) : 0,
    canBack: Boolean(run) && runs.canGoBack(run),
    summary: run && loaded ? runs.summary(run, gaps, role) : null,
    // How many children a new walk would cover.
    waiting: queue.length,
    start: () => commit(runs.startRun(userId, queue, gaps)),
    again: () => commit(runs.startRun(userId, runs.summary(run, gaps, role).rest, gaps)),
    next: () => { if (run && loaded) commit(runs.forward(run, gaps, role)); },
    previous: () => { if (run) commit(runs.back(run)); },
    end: () => commit(null),
  };
}

export const leftWords = (n) => (n ? `${n} left` : 'nothing left');
