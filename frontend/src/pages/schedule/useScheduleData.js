import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import api from '../../api/client';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import { useChildren } from '../../context/ChildrenContext';
import { loadAll } from '../../utils/load';
import { agencyDay, agencyNowWall } from '../../utils/time';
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
  const [calDate, setCalDate] = useState(() => agencyNowWall());
  const [calView, setCalView] = useState('month');
  const [firstLoaded, setFirstLoaded] = useState(false);
  // When everything was last read in full, for the toolbar's "Updated ...".
  const [updatedAt, setUpdatedAt] = useState(null);
  // Only the newest read may write: a slow older one is dropped.
  const seq = useRef(0);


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


  // `quiet` is the timed refresh: no error toast (the next tick tries again)
  // and the stamp stays as it was when something failed.
  const load = useCallback(({ quiet = false } = {}) => {
    const mine = ++seq.current;
    const keep = (set) => (r) => { if (mine === seq.current) set(r.data); };
    const silent = { error: () => {} };
    // Today is usually inside the months on screen, so it is taken from that
    // answer; only a calendar paged away asks for it on its own.
    const today = todayIso();
    const covered = range.from <= today && today <= range.to;
    return loadAll(quiet ? silent : toast, [
      () => api.get(`/appointments/?from=${range.from}&to=${range.to}`).then(keep((list) => {
        setAppointments(list);
        if (covered) setTodayAppointments(list.filter((a) => agencyDay(a.start) === today));
      })),
      !covered && (() => api.get(`/appointments/?from=${today}&to=${today}`).then(keep(setTodayAppointments))),
      () => api.get('/availability/').then(keep(setBlocks)),
      () => api.get('/unavailability/?upcoming=true').then(keep(setLeave)),
      () => revalidateChildren(),
      !isPsych && (() => api.get('/psychologists/').then(keep(setPsychologists))),
    ], 'Could not load the calendar. Check your connection and refresh.').then((results) => {
      if (mine === seq.current) {
        setFirstLoaded(true);
        if (results.every((r) => r.status === 'fulfilled')) setUpdatedAt(Date.now());
      }
      return results;
    });
  }, [isPsych, range.from, range.to, toast, revalidateChildren]);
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
    calDate, setCalDate, calView, setCalView, firstLoaded, load, updatedAt,
  };
}
