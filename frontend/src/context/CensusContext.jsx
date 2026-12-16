import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import api from '../api/client';
import { getAccess } from '../api/session';
import { useAuth } from './AuthContext';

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
  total_children: 0, unassessed: 0, pending_pre_assessments: 0,
  today_schedule: [], availability_today: [], intake_vs_termination: [],
  trend: [], per_psychologist: [], by_case_type: {}, care_gaps: [],
  pre_assessed_per_psychologist: [],
};

const CensusContext = createContext(null);

export function CensusProvider({ children }) {
  const { user } = useAuth();
  const [stats, setStats] = useState(EMPTY);
  const [range, setRange] = useState('monthly');
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [pendingAssignments, setPendingAssignments] = useState(0);
  const isPsych = user?.role_name === 'Psychologist';

  const refresh = useCallback(() => {
    if (!getAccess()) return;
    setLoading(true);
    api.get(`/reports/dashboard/?range=${range}`)
      .then((r) => { setStats({ ...EMPTY, ...r.data }); setFailed(false); })
      // Recorded rather than announced. Falling back to EMPTY paints a
      // census of zero, which reads as an agency with no children rather
      // than a request that failed - but this context feeds the right rail
      // on EVERY screen, so announcing it here put a second message on top
      // of whatever the screen itself was already saying. The Dashboard
      // reads `failed` and says it once, where the figures actually are.
      .catch(() => { setStats(EMPTY); setFailed(true); })
      .finally(() => setLoading(false));
  }, [range]);

  useEffect(() => { if (user) refresh(); }, [user, refresh]);

  /* Children a psychologist has been asked to take and has not answered
   * (children/assignment.py). The badge
   * on Records has to be right on every other screen, or the question sits
   * until somebody happens to open the page it is on. */
  const refreshPendingAssignments = useCallback(() => {
    if (!isPsych) { setPendingAssignments(0); return; }
    api.get('/assignment-requests/', { params: { status: 'pending' } })
      .then((r) => setPendingAssignments((r.data || []).length))
      .catch(() => {});   // a badge count; the panel itself reports failures
  }, [isPsych]);

  useEffect(() => { if (user) refreshPendingAssignments(); }, [user, refreshPendingAssignments]);

  const value = useMemo(
    () => ({ stats, range, setRange, loading, failed, refresh, pendingAssignments, refreshPendingAssignments }),
    [stats, range, loading, failed, refresh, pendingAssignments, refreshPendingAssignments],
  );
  return <CensusContext.Provider value={value}>{children}</CensusContext.Provider>;
}

export function useCensus() {
  return useContext(CensusContext) || {
    stats: EMPTY, range: 'monthly', setRange: () => {}, loading: false, failed: false, refresh: () => {},
    pendingAssignments: 0, refreshPendingAssignments: () => {},
  };
}
