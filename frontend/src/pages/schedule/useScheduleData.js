import { useCallback, useEffect, useMemo, useState } from 'react';
import api from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { useChildren } from '../../context/ChildrenContext';
import { loadAll } from '../../utils/load';
import { isoOf, todayIso } from './scheduleHelpers';

/* Everything the Calendar page reads from the server, and the one `load` that
   reads it again. The calendar is controlled here so the page knows which month
   is on screen and can fetch that range rather than the entire history. */
export default function useScheduleData() {
  const { user } = useAuth();
  const toast = useToast();
  const role = user?.role_name || 'Staff';
  const isPsych = role === 'Psychologist';
  const [appointments, setAppointments] = useState([]);
  // Today's sessions, read on their own: the calendar's window follows the
  // month on screen, and the Today tab must not empty when it is paged away.
  const [todayAppointments, setTodayAppointments] = useState([]);
  const [blocks, setBlocks] = useState([]);
  const { children: allChildren, revalidate: revalidateChildren } = useChildren();
  const children = useMemo(() => allChildren.filter((c) => c.status === 'active'), [allChildren]);
  const [psychologists, setPsychologists] = useState([]);
  const [leave, setLeave] = useState([]);          // declared absences
  const [calDate, setCalDate] = useState(() => new Date());
  const [calView, setCalView] = useState('month');
  const [firstLoaded, setFirstLoaded] = useState(false);


  // Which appointments to hold in memory. The page used to ask for EVERY
  // appointment ever booked on every load - the endpoint is unpaginated, and
  // this database is already at 200 and only grows. A three-month window
  // around the month on screen covers the calendar plus a month either side,
  // so ordinary month-stepping never shows a gap.
  const range = useMemo(() => {
    const from = new Date(calDate.getFullYear(), calDate.getMonth() - 1, 1);
    const to = new Date(calDate.getFullYear(), calDate.getMonth() + 2, 0);
    return { from: isoOf(from), to: isoOf(to) };
  }, [calDate]);


  const load = useCallback(() => loadAll(toast, [
    () => api.get(`/appointments/?from=${range.from}&to=${range.to}`).then((r) => setAppointments(r.data)),
    () => { const t = todayIso(); return api.get(`/appointments/?from=${t}&to=${t}`).then((r) => setTodayAppointments(r.data)); },
    () => api.get('/availability/').then((r) => setBlocks(r.data)),
    () => api.get('/unavailability/?upcoming=true').then((r) => setLeave(r.data)),
    () => revalidateChildren(),
    !isPsych && (() => api.get('/psychologists/').then((r) => setPsychologists(r.data))),
  ], 'Could not load the calendar. Check your connection and refresh.').then(() => setFirstLoaded(true)),
  [isPsych, range.from, range.to, toast, revalidateChildren]);
  useEffect(() => { load(); }, [load]);
  // A page left open past midnight: today's list is read again when the day turns.
  useEffect(() => {
    let day = todayIso();
    const tick = () => { const t = todayIso(); if (t !== day) { day = t; load(); } };
    const id = setInterval(tick, 60000);
    document.addEventListener('visibilitychange', tick);
    return () => { clearInterval(id); document.removeEventListener('visibilitychange', tick); };
  }, [load]);

  return {
    user, role, isPsych, appointments, todayAppointments, blocks, children, psychologists, leave,
    calDate, setCalDate, calView, setCalView, firstLoaded, load,
  };
}
