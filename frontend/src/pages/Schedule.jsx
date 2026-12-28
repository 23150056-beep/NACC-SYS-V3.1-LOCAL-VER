import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import api from '../api/client';
import { useToast } from '../context/ToastContext';
import { useConfirm, confirmIsOpen } from '../context/ConfirmContext';
import { SESSION_MINUTES, scheduleName } from '../utils/child';
import { agencyDay, clockRange, toWall } from '../utils/time';
import { PAGE, Segmented } from '../ui';
import './schedule/panel.css';
import { prefetchBriefs } from '../api/assistant';
import { useAssistant } from '../context/AssistantContext';
import { useOpenFromLink } from '../utils/links';
import { PURPOSES } from './schedule/scheduleHelpers';
import { firstError } from '../utils/errors';
import { useSingleFlight } from '../utils/singleFlight';
import { EVERY_ROLE, HOLDS_RECORDS, KEEPS_RECORDS, MANAGES_AVAILABILITY } from '../config/roles';
import { useLayout } from '../context/LayoutContext';
import useScheduleData from './schedule/useScheduleData';
import ScheduleToolbar from './schedule/ScheduleToolbar';
import ScheduleCalendar from './schedule/ScheduleCalendar';
import BookingForm from './schedule/BookingForm';
import AvailabilityForm from './schedule/AvailabilityForm';
import LeaveForm from './schedule/LeaveForm';
import AppointmentCard from './schedule/AppointmentCard';
import AwayBanner from './schedule/AwayBanner';
import TodayTab from './schedule/TodayTab';
import ToMarkTab from './schedule/ToMarkTab';
import useToMark from './schedule/useToMark';
import PhoneDay from './schedule/PhoneDay';
import NeedsBookingTab from './schedule/NeedsBookingTab';
import useNeedsBooking from './schedule/useNeedsBooking';
import useMonthShading from './schedule/useMonthShading';
import WhoIsFree from './schedule/WhoIsFree';
import useDragMove from './schedule/useDragMove';
import useLiveRefresh from './schedule/useLiveRefresh';
import useOutcomeConfirm from './schedule/OutcomeConfirm';
import { PanelBody, PanelTabs } from './schedule/SchedulePanel';
import AvailabilityPanel, { PsychologistPage, RemoveDialogs } from './schedule/AvailabilityPanel';

/* The Calendar & booking page: it owns what the parts share (which form is
   open, the refusal under it, the one-save-at-a-time guard) and puts them
   together. What each part does is in pages/schedule/. */
export default function Schedule() {
  const toast = useToast();
  const confirm = useConfirm();
  const {
    user, role, isPsych, appointments, todayAppointments, blocks, children, psychologists, leave,
    setCalDate, calDate, calView, setCalView, firstLoaded, load, updatedAt,
  } = useScheduleData();
  /* The server queues the custodian's text after answering, so "limit" in the
     answer is the only way to learn it was held back (a limit on texts: the
     detail is the server's sentence saying which): the SW is told to phone
     instead. */
  const tellIfNoText = (answer) => {
    if (answer?.custodian_text === 'limit') {
      toast.warning(`No text was sent to the custodian: ${answer.custodian_text_detail || 'a limit on texts was reached.'} Phone them instead.`);
    }
  };
  // Booking, availability and leave are written one at a time: the drawer stays
  // open behind the confirmation and the request, and a second press added the
  // row again (9 Oct 2026).
  const [once, saving] = useSingleFlight();
  const canBook = EVERY_ROLE.includes(role);
  const [booking, setBooking] = useState(null);
  const [blockForm, setBlockForm] = useState(null);
  // Id of the window a refused save says already holds the day (a race).
  const [conflictId, setConflictId] = useState(null);
  const [combining, setCombining] = useState(false);
  const [sel, setSel] = useState(null);
  const [error, setError] = useState('');
  const [removing, setRemoving] = useState(null);  // the weekly pattern awaiting confirmation
  const [calPsy, setCalPsy] = useState('');        // '' = everyone
  const [leaveForm, setLeaveForm] = useState(null);
  const [removingLeave, setRemovingLeave] = useState(null);
  // Cancelled sessions are hidden until asked for.
  const [hiddenStatuses, setHiddenStatuses] = useState(() => new Set(['cancelled']));
  const toggleStatus = (k) => setHiddenStatuses((prev) => {
    const next = new Set(prev);
    if (next.has(k)) next.delete(k); else next.add(k);
    return next;
  });
  const [onlyMine, setOnlyMine] = useState(false);
  const canFilterMine = HOLDS_RECORDS.includes(role);
  const [wantAppt, setWantAppt] = useState(null);   // an appointment a link asked for
  const [linkParams, setLinkParams] = useSearchParams();
  const { width, dockOpen, paneWidth } = useLayout();
  // Beside a kept-open assistant the pane can be too narrow for two columns.
  const wide = width >= 1100 && (!dockOpen || paneWidth >= 1000);
  const [day, setDay] = useState(null);             // a calendar day shown in the Today tab

  /* The psychologist whose availability is open lives in the address
     (`?psy=<id>`), so Back returns to the calendar and a link reopens it.
     Opening one also narrows the calendar to them, so the dropdown, the
     calendar and the page say the same thing. The name is read from what the
     page already holds. */
  const psyParam = /^\d+$/.test(linkParams.get('psy') || '') ? linkParams.get('psy') : null;
  const openPsy = useMemo(() => {
    if (!psyParam) return null;
    const known = psychologists.find((p) => String(p.id) === psyParam)?.name
      || blocks.find((b) => String(b.psychologist) === psyParam)?.psychologist_name
      || leave.find((l) => String(l.psychologist) === psyParam)?.psychologist_name
      || (String(user?.id) === psyParam ? (user.fullname || 'You') : '');
    return { id: psyParam, name: known || 'Psychologist' };
  }, [psyParam, psychologists, blocks, leave, user]);
  const setOpenPsy = useCallback((p) => {
    const next = new URLSearchParams(linkParams);
    if (p) { next.set('psy', String(p.id)); next.set('panel', 'availability'); } else next.delete('psy');
    // Closing replaces the entry, so Back does not reopen the page.
    setLinkParams(next, { replace: !p });
  }, [linkParams, setLinkParams]);

  /* The panel's tab lives in the address (`?panel=`). Wide screens show the
     panel beside the calendar (Today, Needs booking, Availability; the
     default is Today); narrower ones show one tab at a time with the Calendar
     among them (the default). A psychologist's page (?psy=) is the
     Availability tab. Needs booking is for the roles that keep records. */
  const canNeedsBooking = KEEPS_RECORDS.includes(role);
  const [needsVersion, setNeedsVersion] = useState(0);
  const panelParam = linkParams.get('panel');
  const needsActive = canNeedsBooking && panelParam === 'needs';
  const needs = useNeedsBooking({ enabled: canNeedsBooking, active: needsActive, version: needsVersion });
  const toMarkActive = isPsych && panelParam === 'mark';
  const toMark = useToMark({ enabled: isPsych, userId: user?.id, active: toMarkActive, version: needsVersion });
  // A phone opens on the day list; Month is one tap away.
  const phone = width < 640;
  const [phoneMode, setPhoneMode] = useState('day');
  const phoneList = phone && phoneMode === 'day';
  const focusDay = useRef(false);                   // the month cell just pressed is gone: focus its day
  useEffect(() => { if (phone && !['month', 'agenda'].includes(calView)) setCalView('month'); }, [phone, calView, setCalView]);
  // The calendar and the panel end at the foot of the window, wherever the
  // header above them wraps to.
  const gridRef = useRef(null);
  const [schedH, setSchedH] = useState(0);
  useLayoutEffect(() => {
    const grid = gridRef.current;
    if (!grid) return undefined;
    const measure = () => {
      const main = grid.closest('main');
      const top = grid.getBoundingClientRect().top + (main ? main.scrollTop : window.scrollY);
      setSchedH(Math.max(520, Math.floor(window.innerHeight - top - 16)));
    };
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(grid.parentElement);
    for (const el of grid.parentElement.children) if (el !== grid) watch.observe(el);
    window.addEventListener('resize', measure);
    return () => { watch.disconnect(); window.removeEventListener('resize', measure); };
  });
  /* Shading only where the calendar shows ONE psychologist's month: a
     psychologist's own, or the one picked. */
  const shadeFor = isPsych ? (user?.id ? String(user.id) : '') : calPsy;
  const shading = useMonthShading({ psychologist: shadeFor, date: calDate, enabled: calView === 'month' && !phoneList && !!shadeFor });
  const { invalidate: invalidateShading } = shading;
  // A booking changes the calendar, who still needs one and what is open.
  const loadAll = useCallback(() => { setNeedsVersion((v) => v + 1); invalidateShading(); return load(); }, [load, invalidateShading]);
  const drag = useDragMove({ load: loadAll, tellIfNoText });
  // `drag.dragging` is true while a session is being dragged; live refresh waits on it.
  /* The timed refresh: everything the page shows, read quietly. The booking
     form, the availability and leave drawers, the card, a dialog and a drag
     are all somebody mid-task, so those ticks are skipped. */
  const liveRefresh = () => {
    invalidateShading();
    return Promise.all([load({ quiet: true }), needsActive ? needs.refresh({ quiet: true }) : null, toMarkActive ? toMark.refresh({ quiet: true }) : null]);
  };
  const liveWords = useLiveRefresh({
    refresh: liveRefresh,
    updatedAt,
    paused: () => !!(booking || blockForm || leaveForm || removing || removingLeave || sel || saving
      || confirmIsOpen() || drag.dragging || outcome.open || !firstLoaded),
  });
  const outcome = useOutcomeConfirm({ load: loadAll, tellIfNoText, onDone: () => setSel(null) });
  const tabs = useMemo(() => [
    ...(wide ? [] : [{ key: 'calendar', label: 'Calendar' }]),
    { key: 'today', label: 'Today' },
    ...(isPsych ? [{ key: 'mark', label: 'To mark', badge: toMark.count || null, badgeNote: 'sessions' }] : []),
    ...(canNeedsBooking ? [{ key: 'needs', label: 'Needs booking', badge: needs.count || null, badgeNote: 'to book' }] : []),
    { key: 'availability', label: 'Availability' },
  ], [wide, isPsych, toMark.count, canNeedsBooking, needs.count]);
  const activePanel = psyParam ? 'availability'
    : (tabs.some((t) => t.key === panelParam) ? panelParam : tabs[0].key);
  const setPanel = useCallback((key, { keepDay = false } = {}) => {
    const next = new URLSearchParams(linkParams);
    next.set('panel', key);
    next.delete('psy');
    setLinkParams(next, { replace: true });
    if (key === 'today' && !keepDay) setDay(null);
  }, [linkParams, setLinkParams]);
  // A click on a calendar day shows that day in the Today tab (on a phone, the
  // day list).
  const openDay = useCallback((date) => {
    if (phone) { focusDay.current = true; setCalDate(date); setPhoneMode('day'); return; }
    setDay(date); setPanel('today', { keepDay: true });
  }, [setPanel, phone, setCalDate]);
  // A day picked in the calendar belongs to the month it was picked in.
  const dayRef = useRef(null);
  dayRef.current = day;
  useEffect(() => {
    const d = dayRef.current;
    if (d && (d.getFullYear() !== calDate.getFullYear() || d.getMonth() !== calDate.getMonth())) setDay(null);
  }, [calDate]);
  const calPsyName = psychologists.find((p) => String(p.id) === String(calPsy))?.name
    || blocks.find((b) => String(b.psychologist) === String(calPsy))?.psychologist_name
    || leave.find((l) => String(l.psychologist) === String(calPsy))?.psychologist_name || '';
  useEffect(() => { if (psyParam && !isPsych) setCalPsy(psyParam); }, [psyParam, isPsych]);

  // Quietly warms today's brief cache in the background. prefetchBriefs()
  // already swallows its own errors (including a 503 when the assistant is
  // off) — this screen must never know or care whether it succeeded.
  // Skipped where drafting is off (a hosted deployment): there is nothing to
  // warm, and the server would only refuse. Until the capabilities answer
  // arrives `drafting` reads true, as it does for the buttons.
  // Psychologists only: the written brief is theirs alone, and the server
  // refuses everyone else's request (a social worker and the ISA get the case
  // facts, which need no warming).
  const { drafting } = useAssistant();
  useEffect(() => {
    if (drafting && user?.role_name === 'Psychologist') prefetchBriefs();
    /* eslint-disable-next-line */
  }, []);

  /* Every way of opening the booking form goes through here. With the form
     already open beside the calendar there is no scrim, so a second opener
     asks first when something was typed (the form says whether it was). Each
     opening bumps `openKey`, which moves focus to the form's heading and
     tells the form what "unchanged" means. `returnFocus` names the control
     the person came from, so closing puts focus back on it. */
  const [openKey, setOpenKey] = useState(0);
  const discard = useRef(null);
  const returnFocus = useRef('');
  const startBooking = async (next) => {
    if (booking && discard.current && !(await discard.current())) return;
    returnFocus.current = document.activeElement?.closest?.('[data-return-focus]')?.dataset.returnFocus || '';
    setOpenKey((k) => k + 1);
    setBooking(next);
  };
  const openBooking = (childId = '', preset = {}) => {
    setError('');
    // No default day or time: the month is shown and somebody picks. A prefilled 09:00 was the reason everybody booked
    // 09:00 and the second one was refused.
    return startBooking({
      child: childId ? String(childId) : '', psychologist: '',
      date: '', time: '', purpose: 'session', duration: SESSION_MINUTES, notes: '',
      every: '0', count: 4,
      ...preset,
    });
  };
  // `?book=1&child=12` — opening the drawer from a child's record should not
  // then ask which child. Both parameters are cleared afterwards so a refresh
  // does not reopen it.
  // `purpose` and `pre_assessment` come from the pre-assessment's "schedule a
  // follow-up", so the booking is tied to the assessment it follows.
  useOpenFromLink('book', '1', (params) => {
    const purpose = params?.get('purpose');
    const paId = params?.get('pre_assessment');
    openBooking(params?.get('child'), {
      ...(PURPOSES.some((p) => p.v === purpose) ? { purpose } : {}),
      ...(paId && /^\d+$/.test(paId) ? { pre_assessment: paId } : {}),
    });
  }, !!booking, ['child', 'purpose', 'pre_assessment']);

  /* Continuity: the next session after one that has just been held, a week on,
     for the same child and psychologist and tied to the same pre-assessment. */
  const openNextSession = (appt) => {
    setSel(null);
    const next = new Date(toWall(appt.start).getTime() + 7 * 24 * 3600 * 1000);
    const pad = (n) => String(n).padStart(2, '0');
    return openBooking(String(appt.child), {
      psychologist: String(appt.psychologist),
      purpose: 'follow_up',
      duration: appt.duration_minutes || SESSION_MINUTES,
      date: `${next.getFullYear()}-${pad(next.getMonth() + 1)}-${pad(next.getDate())}`,
      ...(appt.pre_assessment ? { pre_assessment: String(appt.pre_assessment) } : {}),
    });
  };

  /* `?appointment=<id>` opens that one appointment's card. The parameter is
     taken into state and removed from the address at once (as useOpenFromLink
     does), so a reload does not reopen it. The appointment comes from what is
     already loaded or, failing that, from the detail endpoint, whose scoping
     decides; the calendar then moves to its day. */
  const appointmentParam = linkParams.get('appointment');
  useEffect(() => {
    if (appointmentParam === null) return;
    if (/^\d+$/.test(appointmentParam)) setWantAppt(appointmentParam);
    else toast.warning('That appointment is not available to you.');
    const next = new URLSearchParams(linkParams);
    next.delete('appointment');
    setLinkParams(next, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [appointmentParam]);
  useEffect(() => {
    if (!wantAppt || !firstLoaded) return;
    const show = (a) => {
      setCalDate(toWall(a.start));
      setSel(a);
    };
    const found = appointments.find((a) => String(a.id) === wantAppt);
    setWantAppt(null);
    if (found) { show(found); return; }
    api.get(`/appointments/${wantAppt}/`)
      .then((r) => show(r.data))
      .catch(() => toast.warning('That appointment is not available to you.'));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wantAppt, firstLoaded]);


  /* Reopen the booking drawer over an existing appointment. The day is kept
     so the grid opens on it; the time is cleared because picking a new one is
     the entire point. */
  const openReschedule = (appt) => {
    setError('');
    // The card the button was on closes: it used to stay open over the drawer,
    // so the first click anywhere only dismissed it.
    setSel(null);
    // The API writes the start with the agency's own offset (+08:00), so its
    // first ten characters are the agency's day. Going through the browser's
    // Date read an early appointment as the previous day on any other clock.
    const day = /^\d{4}-\d{2}-\d{2}/.test(appt.start || '')
      ? appt.start.slice(0, 10)
      : agencyDay(appt.start);
    startBooking({
      id: appt.id,
      // Moving keeps the child, so it is shown the way the calendar shows it
      // rather than as a pick from the named list.
      label: scheduleName(appt),
      child: String(appt.child),
      psychologist: String(appt.psychologist),
      date: day,
      time: '',
      purpose: appt.purpose,
      duration: appt.duration_minutes || SESSION_MINUTES,
      notes: appt.notes || '',
    });
  };

  const openCreateBlock = () => {
    setError(''); setConflictId(null);
    setBlockForm({ mode: 'weekly', weekdays: [], date: '', start_time: '09:00', end_time: '12:00', capacity: 2, psychologist: '' });
  };

  // The link is used up for everyone; only a role that manages availability gets the drawer.
  useOpenFromLink('availability', '1', () => { if (MANAGES_AVAILABILITY.includes(role)) openCreateBlock(); }, !!blockForm);

  const openEditBlock = (b) => {
    setError(''); setConflictId(null);
    setBlockForm({
      id: b.id,
      mode: b.date ? 'date' : 'weekly',
      weekday: b.weekday ?? 0,
      date: b.date || '',
      start_time: String(b.start_time).slice(0, 5),
      end_time: String(b.end_time).slice(0, 5),
      capacity: b.capacity,
      psychologist: b.psychologist,
      psychologist_name: b.psychologist_name,
    });
  };

  /* Days that still hold two or more windows (from before the one-window
     rule) are folded into one on request, never on their own. */
  const combineDay = async (day) => {
    if (!(await confirm({
      description: 'This replaces the windows with one. Sessions already booked are kept as they are.',
      confirmLabel: 'Yes, combine them',
      details: [
        ['Day', day.day],
        ['Hours', clockRange(day.start, day.end)],
        ['Sessions that day', `${day.capacity} (${day.blocks.map((b) => b.capacity).join(' + ')})`],
      ],
    }))) return;
    setCombining(true);
    try {
      await api.post('/availability/combine/', { ids: day.ids });
      toast.success(`${day.day} now has one window`);
      loadAll();
    } catch (err) {
      toast.error(firstError(err.response?.data, 'Could not combine those windows.'));
    } finally { setCombining(false); }
  };

  /* Removing a window never cancels what is booked inside it — those sessions
     were agreed with somebody. But the old prompt was a bare browser confirm
     saying "Remove this availability block?", which hid the one fact that
     decides the answer. The dialog now names the days and the count. */
  const askRemoveBlock = (b) => setRemoving({
    key: `one-${b.id}`,
    start: String(b.start_time).slice(0, 5),
    end: String(b.end_time).slice(0, 5),
    capacity: b.capacity,
    days: b.weekday == null ? [] : [b.weekday],
    date: b.date || null,
    blocks: [b],
    booked: b.booked_ahead || 0,
  });

  /* Edit the pattern, not one day of it. Ticking a day adds that window,
     unticking removes it, and the times and capacity apply across the lot —
     which is how somebody thinks about their own week. */
  const openEditPattern = (pattern) => {
    setError(''); setConflictId(null);
    setBlockForm({
      ids: pattern.blocks.map((b) => b.id),
      byDay: Object.fromEntries(pattern.blocks.map((b) => [b.weekday, b.id])),
      mode: 'weekly',
      weekdays: [...pattern.days],
      date: '',
      start_time: pattern.start,
      end_time: pattern.end,
      capacity: pattern.capacity,
      psychologist: String(pattern.blocks[0]?.psychologist ?? ''),
      psychologist_name: pattern.blocks[0]?.psychologist_name,
    });
  };

  const filters = useMemo(() => ({ calPsy, hiddenStatuses, onlyMine }), [calPsy, hiddenStatuses, onlyMine]);
  const bookingForm = (inPanel) => (
    <BookingForm
      booking={booking} setBooking={setBooking} error={error} setError={setError} inPanel={inPanel}
      openKey={openKey} discardRef={discard} returnFocus={returnFocus}
      once={once} saving={saving} load={loadAll} setSel={setSel} tellIfNoText={tellIfNoText}
      childList={children} psychologists={psychologists} blocks={blocks} isPsych={isPsych} user={user}
    />
  );
  // An empty list must not read as "no sessions" before the first answer, or
  // when there never was one.
  const readState = !firstLoaded ? 'loading' : (!updatedAt && !appointments.length && !todayAppointments.length ? 'failed' : '');
  const tabContent = activePanel === 'today' ? (
    <TodayTab
      appointments={appointments} todayAppointments={todayAppointments} leave={leave} filters={filters}
      day={day} onBackToToday={() => setDay(null)} user={user} role={role} isPsych={isPsych}
      onPick={setSel} askOutcome={outcome.ask} readState={readState} onRetry={loadAll}
    />
  ) : activePanel === 'mark' ? (
    <ToMarkTab list={toMark} user={user} role={role} onPick={setSel} askOutcome={outcome.ask} />
  ) : activePanel === 'needs' ? (
    <NeedsBookingTab
      list={needs}
      onPick={(row, slot) => openBooking(row.child_id, {
        psychologist: row.psychologist ? String(row.psychologist.id) : '', date: slot.date, time: slot.start,
      })}
    />
  ) : activePanel === 'availability' ? (
    openPsy ? (
      <PsychologistPage
        openPsy={openPsy} setOpenPsy={setOpenPsy} blocks={blocks} leave={leave} user={user}
        role={role} isPsych={isPsych} combining={combining} combineDay={combineDay}
        setError={setError} setConflictId={setConflictId} setBlockForm={setBlockForm}
        setLeaveForm={setLeaveForm} setRemoving={setRemoving} setRemovingLeave={setRemovingLeave}
        openEditPattern={openEditPattern} openEditBlock={openEditBlock} askRemoveBlock={askRemoveBlock}
      />
    ) : (
      <>
      {canNeedsBooking && <WhoIsFree onPick={setOpenPsy} version={needsVersion} offered={psychologists} />}
      <AvailabilityPanel
        blocks={blocks} leave={leave} psychologists={psychologists} user={user} isPsych={isPsych} role={role} combining={combining}
        openCreateBlock={openCreateBlock} combineDay={combineDay} setOpenPsy={setOpenPsy} openEditBlock={openEditBlock}
        askRemoveBlock={askRemoveBlock} openEditPattern={openEditPattern} setRemoving={setRemoving}
        setRemovingLeave={setRemovingLeave} setError={setError} setLeaveForm={setLeaveForm}
      />
      </>
    )
  ) : null;
  const strip = <PanelTabs tabs={tabs} active={activePanel} onSelect={(k) => setPanel(k)} idBase="racco-sched" hasPanel={wide || activePanel !== 'calendar'} />;
  const showCalendar = wide || activePanel === 'calendar';

  return (
    <div className="racco-schedule" style={{ ...PAGE, position: 'relative' }}>
      <ScheduleToolbar
        isPsych={isPsych} psychologists={psychologists} calPsy={calPsy} calPsyName={calPsyName} setCalPsy={setCalPsy}
        canBook={canBook} openBooking={openBooking}
        hiddenStatuses={hiddenStatuses} toggleStatus={toggleStatus}
        canFilterMine={canFilterMine} onlyMine={onlyMine} setOnlyMine={setOnlyMine}
        updatedWords={liveWords}
      />
      {!isPsych && <AwayBanner leave={leave} setCalPsy={setCalPsy} />}
      {!wide && <div className="racco-panel">{strip}</div>}
      {showCalendar && phone && (
        <div className="racco-phone-mode racco-solid">
          <Segmented label="Calendar view" value={phoneMode} onChange={setPhoneMode}
            options={[{ value: 'day', label: 'Day list' }, { value: 'month', label: 'Month' }]} />
        </div>
      )}
      <div ref={gridRef} className={`racco-sched-grid${wide ? ' is-wide' : ''}`} style={schedH ? { '--sched-h': `${schedH}px` } : undefined}>
        {showCalendar && phoneList && (
          <PhoneDay
            date={calDate} onDate={setCalDate} appointments={appointments} leave={leave} filters={filters}
            user={user} role={role} isPsych={isPsych} onPick={setSel} askOutcome={outcome.ask}
            focusDay={focusDay} readState={readState} onRetry={loadAll}
            canBook={canBook} onBookDay={(date) => openBooking('', { date })}
          />
        )}
        {showCalendar && !phoneList && (
          <ScheduleCalendar
            setCalPsy={isPsych ? null : setCalPsy} role={role} askOutcome={outcome.ask}
            views={phone ? ['month', 'agenda'] : undefined}
            appointments={appointments} leave={leave} calPsy={calPsy} isPsych={isPsych} user={user}
            calDate={calDate} setCalDate={setCalDate} calView={calView} setCalView={setCalView}
            canBook={canBook} setSel={setSel} startBooking={startBooking} setError={setError}
            hiddenStatuses={hiddenStatuses} onlyMine={onlyMine} onOpenDay={openDay} shading={shading} drag={drag}
          />
        )}
        {wide && (
          <div className="racco-panel">
            {booking ? (
              <div className="racco-panel-body racco-scroll">{bookingForm(true)}</div>
            ) : (
              <>
                {strip}
                <PanelBody idBase="racco-sched" active={activePanel}>{tabContent}</PanelBody>
              </>
            )}
          </div>
        )}
        {!wide && !showCalendar && (
          <div className="racco-panel">
            <PanelBody idBase="racco-sched" active={activePanel}>{tabContent}</PanelBody>
          </div>
        )}
      </div>

      <LeaveForm
        leaveForm={leaveForm} setLeaveForm={setLeaveForm} error={error} setError={setError}
        once={once} saving={saving} load={loadAll}
      />
      <RemoveDialogs
        removingLeave={removingLeave} setRemovingLeave={setRemovingLeave}
        removing={removing} setRemoving={setRemoving} load={loadAll}
      />
      {!wide && bookingForm(false)}
      <AvailabilityForm
        blockForm={blockForm} setBlockForm={setBlockForm} blocks={blocks} psychologists={psychologists}
        isPsych={isPsych} user={user} error={error} setError={setError}
        conflictId={conflictId} setConflictId={setConflictId} once={once} saving={saving} load={loadAll}
        combineDay={combineDay} combining={combining} openEditBlock={openEditBlock}
      />
      <AppointmentCard
        sel={sel} setSel={setSel} user={user} role={role} canBook={canBook}
        askOutcome={outcome.ask} openReschedule={openReschedule} openNextSession={openNextSession}
      />
      {outcome.dialog}
    </div>
  );
}
