import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Calendar, dateFnsLocalizer } from 'react-big-calendar';
import withDragAndDrop from 'react-big-calendar/lib/addons/dragAndDrop';
import { format, parse, startOfWeek, getDay } from 'date-fns';
import { enUS } from 'date-fns/locale';
import 'react-big-calendar/lib/css/react-big-calendar.css';
import 'react-big-calendar/lib/addons/dragAndDrop/styles.css';
import './calendarToolbar.css';
import { Icon, Modal } from '../../ui';
import { SessionList } from './SessionList';
import { clock, wallClock, toWall, addWallMinutes, agencyDay, agencyNowWall } from '../../utils/time';
import { SESSION_MINUTES, scheduleName, shortName } from '../../utils/child';
import {
  AWAY_STRIPES, PURPOSES, STATUS_COLOR, STATUS_LABEL, daysOfLeave, filterAppointments, isUnmarked, isoOf, psychologistColor, canDragReschedule,
} from './scheduleHelpers';

/* Wall-Date convention: every Date this calendar holds or is handed back is a
   WALL Date, whose local fields (getHours, getDate...) read the agency's
   clock (Asia/Manila), whatever zone the browser is in. toWall/addWallMinutes
   build them from server instants; fromWall turns one back into the naive
   string the server reads in its own zone. Residual risk, accepted: a wall
   time that does not exist in the browser's zone (its DST gap, 1 hour a year)
   is pushed forward an hour on the grid; sessions are 8 AM-5 PM so real data
   never meets it. In a Manila browser the bridge is the identity. */
const localizer = dateFnsLocalizer({ format, parse, startOfWeek, getDay, locales: { 'en-US': enUS } });
// Every time the calendar draws, on the 12-hour clock. The localizer's own
// defaults ask the locale ('p'), which is 12-hour in en-US only by luck.
const CAL_FORMATS = {
  timeGutterFormat: (d) => wallClock(d),
  agendaTimeFormat: (d) => wallClock(d),
  eventTimeRangeFormat: ({ start, end }) => `${wallClock(start)} – ${wallClock(end)}`,
  eventTimeRangeStartFormat: ({ start }) => `${wallClock(start)} – `,
  eventTimeRangeEndFormat: ({ end }) => ` – ${wallClock(end)}`,
  selectRangeFormat: ({ start, end }) => `${wallClock(start)} – ${wallClock(end)}`,
  agendaTimeRangeFormat: ({ start, end }) => `${wallClock(start)} – ${wallClock(end)}`,
};

const DnDCalendar = withDragAndDrop(Calendar);
const NO_EVENTS = [];
const NEVER = () => false;
/* What a shaded day says, in words (colour is never the only signal). `short`
   is for cells too narrow for the long form. */
const SHADE_WORDS = {
  open: (n) => ({ full: `${n} ${n === 1 ? 'time' : 'times'} open`, short: 'Open' }),
  full: () => ({ full: 'Full', short: 'Full' }),
  leave: () => ({ full: 'Away', short: 'Away' }),
  off: () => ({ full: 'Day off', short: 'Off' }),
};
const SCROLL_TO = new Date(1970, 0, 1, 8, 0, 0);

/* Agenda rows are plain text; the status shows as a dot and a word. */
function AgendaEvent({ event }) {
  const a = event.resource;
  return (
    <span title={event.title}>
      {a.many && <span aria-hidden="true" className="racco-psy-swatch" style={{ display: 'inline-block', marginRight: 6, background: psychologistColor(a.psychologist) }} />}
      <span aria-hidden="true" style={{ display: 'inline-block', width: 9, height: 9, borderRadius: 5, marginRight: 8, background: STATUS_COLOR[a.status] || 'var(--fill-brand, var(--blue-600))' }} />
      {event.title} <span style={{ color: 'var(--text-muted)' }}>· {STATUS_LABEL[a.status] || a.status}</span>
    </span>
  );
}

/* Week and Day: time and name on the first line, purpose on the second, the
   whole of it in the hover title. */
function TimedEvent({ event }) {
  const a = event.resource;
  if (event.group) {
    const names = event.group.map((x) => x.psychologist_name).filter(Boolean).join(', ');
    return (
      <div title={`${clock(a.start)}, ${event.group.length} sessions: ${names}`} style={{ lineHeight: 1.2 }}>
        <div style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{event.group.length} sessions</div>
        <div className="racco-group-dots" aria-hidden="true">
          {event.group.map((x) => <i key={x.id} style={{ background: psychologistColor(x.psychologist) }} />)}
        </div>
      </div>
    );
  }
  const purpose = PURPOSES.find((p) => p.v === a.purpose)?.label || a.purpose;
  const first = `${clock(a.start)} ${scheduleName(a)}`;
  return (
    <div title={`${first} · ${purpose}`} style={{ lineHeight: 1.2 }}>
      <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{first}</div>
      <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontWeight: 500 }}>{purpose}</div>
    </div>
  );
}
const UNIT = { month: 'month', week: 'week', day: 'day', agenda: 'agenda' };

/* One row at every width: icon arrows with names, the title shrinking with an
   ellipsis, and the views as short buttons. */
function CalendarToolbar({ label, date, view, views, onNavigate, onView }) {
  const unit = UNIT[view] || 'month';
  return (
    <div className="rbc-toolbar racco-cal-toolbar">
      <span className="rbc-btn-group">
        <button type="button" aria-label={`Previous ${unit}`} title={`Previous ${unit}`} className="racco-cal-arrow" onClick={() => onNavigate('PREV')}><Icon name="chevron-left" size={16} /></button>
        <button type="button" className="racco-cal-today" onClick={() => onNavigate('TODAY')}>Today</button>
        <button type="button" aria-label={`Next ${unit}`} title={`Next ${unit}`} className="racco-cal-arrow" onClick={() => onNavigate('NEXT')}><Icon name="chevron-right" size={16} /></button>
      </span>
      <span className="rbc-toolbar-label">
        <span className="racco-cal-long">{label}</span>
        <span className="racco-cal-short" aria-hidden="true">{view === 'month' ? format(date, 'MMM yyyy') : label}</span>
      </span>
      <select aria-label="View" className="racco-cal-viewselect" value={view} onChange={(e) => onView(e.target.value)}>
        {views.map((v) => <option key={v} value={v}>{v.charAt(0).toUpperCase() + v.slice(1)}</option>)}
      </select>
      <span className="rbc-btn-group racco-cal-viewbtns">
        {views.map((v) => (
          <button key={v} type="button" aria-pressed={view === v} className={view === v ? 'rbc-active' : ''} onClick={() => onView(v)}>{v.charAt(0).toUpperCase() + v.slice(1)}</button>
        ))}
      </span>
    </div>
  );
}

export default function ScheduleCalendar({
  appointments, leave, calPsy, isPsych, user, calDate, setCalDate, calView, setCalView,
  canBook, setSel, startBooking, setError, hiddenStatuses, onlyMine, onOpenDay, shading, drag,
  setCalPsy, views = ['month', 'week', 'day', 'agenda'], role, askOutcome,
}) {
  const [group, setGroup] = useState(null);   // sessions at one time, listed
  /* Who is away on which day, for the calendar. A psychologist's calendar is
     their own, so only their own leave; with one psychologist picked it is
     theirs; with everyone showing it is everybody's, and a day is not closed
     because ONE person is away - so there it is only named, never shaded. */
  const awayByDay = useMemo(() => {
    const map = new Map();
    const mine = isPsych ? String(user?.id) : calPsy;
    for (const l of leave) {
      if (mine && String(l.psychologist) !== String(mine)) continue;
      for (const day of daysOfLeave(l)) {
        if (!map.has(day)) map.set(day, []);
        map.get(day).push({ name: l.psychologist_name || 'Someone', reason: l.reason });
      }
    }
    return map;
  }, [leave, isPsych, user?.id, calPsy]);
  const shadeAway = isPsych || !!calPsy;
  /* One psychologist's month, shaded by what the server says about each day. A
     past day gets nothing. */
  const dayState = shading?.dayState;
  const shaded = useCallback((date) => {
    const s = shading?.active && calView === 'month' && dayState ? dayState(isoOf(date)) : null;
    return s && s.state !== 'past' ? s : null;
  }, [shading?.active, calView, dayState]);
  const dayPropGetter = useCallback((date) => {
    const s = shaded(date);
    const out = shadeAway && awayByDay.has(isoOf(date)) ? { style: { background: AWAY_STRIPES } } : {};
    return s ? { ...out, className: `racco-shade racco-shade-${s.state}` } : out;
  }, [awayByDay, shadeAway, shaded]);
  const allEvents = useMemo(() => filterAppointments(appointments, { calPsy, hiddenStatuses, onlyMine })
    .map((a) => {
    const start = toWall(a.start);
    return {
      id: a.id,
      // A social worker sees names only for children they referred; others
      // read "C-0042 · Ref. E. Pascua" (utils/child.js scheduleName).
      title: `${isUnmarked(a) ? 'Needs marking · ' : ''}${scheduleName(a)} · ${PURPOSES.find((p) => p.v === a.purpose)?.label || a.purpose}`,
      start,
      end: addWallMinutes(start, a.duration_minutes || SESSION_MINUTES),
      resource: a,
    };
  }), [appointments, calPsy, hiddenStatuses, onlyMine]);

  // Whose diary an event belongs to, shown only when more than one is on screen.
  const manyPsychologists = useMemo(
    () => new Set(allEvents.map((e) => e.resource.psychologist)).size > 1,
    [allEvents],
  );
  // The psychologists on screen, for the colour key.
  const people = useMemo(() => [...new Map(allEvents.map((e) => [e.resource.psychologist, e.resource.psychologist_name || 'Psychologist']))]
    .sort((x, y) => x[1].localeCompare(y[1])), [allEvents]);

  // Month cells carry a count and dots instead of chips, so the month grid
  // draws no events of its own. In a week with several psychologists, the
  // sessions that start together are one block ("3 sessions") that opens the
  // list: side by side they were slivers nobody could read.
  const events = useMemo(() => {
    if (calView === 'month') return NO_EVENTS;
    const list = allEvents.map((e) => ({ ...e, resource: { ...e.resource, many: manyPsychologists } }));
    if (calView !== 'week' || !manyPsychologists) return list;
    const byStart = new Map();
    for (const e of list) {
      const k = e.start.getTime();
      if (!byStart.has(k)) byStart.set(k, []);
      byStart.get(k).push(e);
    }
    return [...byStart.values()].map((g) => (g.length === 1 ? g[0] : {
      id: `g${g[0].start.getTime()}`,
      title: `${g.length} sessions`,
      start: g[0].start,
      end: new Date(Math.max(...g.map((e) => e.end.getTime()))),
      resource: g[0].resource,
      group: g.map((e) => e.resource),
    }));
  }, [allEvents, calView, manyPsychologists]);
  const byDay = useMemo(() => {
    const map = new Map();
    for (const e of allEvents) {
      const k = agencyDay(e.resource.start);
      if (!map.has(k)) map.set(k, []);
      map.get(k).push(e.resource);
    }
    return map;
  }, [allEvents]);

  // react-big-calendar's own date number, plus who is away that day.
  const calComponents = useMemo(() => ({
    toolbar: CalendarToolbar,
    agenda: { event: AgendaEvent },
    week: { event: TimedEvent },
    day: { event: TimedEvent },
    month: {
      dateHeader: ({ label, date, drilldownView, onDrillDown }) => {
        const away = awayByDay.get(isoOf(date));
        const who = away ? [...new Set(away.map((a) => a.name))] : [];
        const day = byDay.get(isoOf(date)) || [];
        const shade = shaded(date);
        const word = shade ? SHADE_WORDS[shade.state](shade.count) : null;
        const dots = day.slice(0, 6);
        return (
          <div style={{ padding: '0 3px' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 4 }}>
            {who.length > 0 && !(shade && shade.state === 'leave') ? (
              <span
                className="racco-away-tag"
                title={`Away: ${who.join(', ')}${away[0].reason ? ` (${away[0].reason})` : ''}`}
              >
                Away{shadeAway ? '' : `: ${who.length === 1 ? shortName(who[0]) : `${who.length} people`}`}
              </span>
            ) : <span />}
            {drilldownView
              ? (
                <button
                  type="button" className="rbc-button-link" onClick={onDrillDown}
                  aria-label={word ? `${label}, ${word.full}, ${format(date, 'EEEE, MMMM d')}` : undefined}
                >{label}</button>
              ) : <span>{label}</span>}
          </div>
          {word && (
            <div aria-hidden="true" className={`racco-shade-word racco-shade-word-${shade.state}`} title={`${word.full}, ${format(date, 'EEEE, MMMM d')}`}>
              <span className="racco-shade-long">{word.full}</span>
              <span className="racco-shade-short" aria-hidden="true">{word.short}</span>
            </div>
          )}
            {day.length > 0 && (
              <button
                type="button"
                className="racco-cal-count rbc-show-more"
                title={`${day.length} ${day.length === 1 ? 'session' : 'sessions'}`}
                aria-label={`${day.length} ${day.length === 1 ? 'session' : 'sessions'}, ${format(date, 'EEEE, MMMM d')}, ${[...new Set(day.map((a) => STATUS_LABEL[a.status] || a.status))].join(', ')}`}
                onClick={(e) => { e.stopPropagation(); onOpenDay(date); }}
              >
                <span>{day.length}<span className="racco-cal-word"> {day.length === 1 ? 'session' : 'sessions'}</span></span>
                <span aria-hidden="true" className="racco-cal-dots">
                  {dots.map((a) => <i key={a.id} style={{ background: STATUS_COLOR[a.status] || 'var(--fill-brand, var(--blue-600))' }} />)}
                </span>
              </button>
            )}
          </div>
        );
      },
    },
  }), [awayByDay, shadeAway, byDay, onOpenDay, shaded]);

  // Drag is a pointer shortcut for Week and Day; Reschedule on the card stays
  // the keyboard way. Length is kept, so nothing resizes.
  const draggableAccessor = useCallback(
    (ev) => (calView === 'week' || calView === 'day') && !!drag && !ev.group && canDragReschedule(ev.resource, canBook),
    [calView, drag, canBook],
  );
  const eventStyleGetter = useCallback((event) => (calView === 'agenda' ? {} : event.group ? {
    style: { backgroundColor: 'var(--fill-brand-strong, var(--blue-700))', borderRadius: 8, border: 0, color: '#fff', fontSize: 12, fontWeight: 700,
      ...(event.group.some((a) => isUnmarked(a)) ? { outline: '2px solid var(--amber-500)', outlineOffset: 1 } : {}) },
  } : {
    style: {
      backgroundColor: STATUS_COLOR[event.resource.status] || 'var(--fill-brand, var(--blue-600))',
      borderRadius: 6, borderWidth: 0, borderStyle: 'solid', ...(manyPsychologists ? { borderLeftWidth: 5, borderLeftColor: psychologistColor(event.resource.psychologist), boxShadow: 'inset 1.5px 0 0 #fff' } : {}), color: '#fff', fontSize: 12, fontWeight: 600,
      /* No opacity fade. Dimming the whole chip took the white label down to
         1.6:1 against its own washed-out background — a cancelled session was
         the least readable thing on the calendar, when it is still a fact
         somebody needs to read. The strike-through already says cancelled,
         and the faint background is quiet enough on its own at 5.2:1. */
      textDecoration: event.resource.status === 'cancelled' ? 'line-through' : 'none',
      // A past session nobody marked: amber outline, so it reads as unfinished.
      ...(isUnmarked(event.resource) ? { outline: '2px solid var(--amber-500)', outlineOffset: 1 } : {}),
    },
  }), [manyPsychologists, calView]);

  // The agenda's list scrolls on its own, so the keyboard has to be able to
  // land on it (axe scrollable-region-focusable). react-big-calendar draws it.
  const rootRef = useRef(null);
  useEffect(() => {
    const list = rootRef.current && rootRef.current.querySelector('.rbc-agenda-content');
    if (!list) return;
    list.setAttribute('tabindex', '0');
    list.setAttribute('role', 'region');
    list.setAttribute('aria-label', 'Agenda list');
  });

  const openEvent = (ev) => (ev.group ? setGroup(ev) : setSel(ev.resource));

  return (
      <div ref={rootRef} className="racco-glass racco-cal-card" style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', overflow: 'hidden' }}>
        <div className="racco-cal-body">
          <DnDCalendar
            localizer={localizer}
            getNow={agencyNowWall}
            formats={CAL_FORMATS}
            events={events}
            startAccessor="start"
            endAccessor="end"
            views={views}
            scrollToTime={SCROLL_TO}
            enableAutoScroll
            draggableAccessor={draggableAccessor}
            resizableAccessor={NEVER}
            resizable={false}
            onEventDrop={drag?.onEventDrop}
            onDragStart={drag?.onDragStart}
            popup
            eventPropGetter={eventStyleGetter}
            dayPropGetter={dayPropGetter}
            components={calComponents}
            onSelectEvent={openEvent}
            onKeyPressEvent={(ev, e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openEvent(ev); } }}
            selectable="ignoreEvents"
            date={calDate}
            onNavigate={setCalDate}
            view={calView}
            onView={setCalView}
            onSelectSlot={(slot) => {
              if (!canBook) return;
              setError('');
              // Take the DAY from the click and let the grid supply the time.
              // Carrying the clicked time through was how somebody landed on
              // 14:20 in a window that closes at noon and only found out on
              // pressing Book.
              startBooking({
                child: '', psychologist: '',
                date: format(slot.start, 'yyyy-MM-dd'), time: '',
                purpose: 'session', duration: SESSION_MINUTES, notes: '',
                every: '0', count: 4,
              });
            }}
            style={{ fontFamily: 'var(--font-sans)', fontSize: 13, height: '100%' }}
          />
        </div>
        <div className="racco-shade-legend">
          {calView !== 'month' && manyPsychologists && (
            <div className="racco-psy-key" role="group" aria-label="Psychologists by colour">
              {people.map(([id, name]) => (setCalPsy ? (
                <button key={id} type="button" className="racco-btn" title={`Show only ${name}`} onClick={() => setCalPsy(String(id))}>
                  <span aria-hidden="true" className="racco-psy-swatch" style={{ background: psychologistColor(id) }} />{name}
                </button>
              ) : (
                <span key={id} className="racco-psy-item"><span aria-hidden="true" className="racco-psy-swatch" style={{ background: psychologistColor(id) }} />{name}</span>
              )))}
            </div>
          )}
          <span><span aria-hidden="true" className="racco-shade-swatch" style={{ background: AWAY_STRIPES, borderColor: 'var(--amber-500)' }} />Striped days: away on leave</span>
          {shading?.active && calView === 'month' && (
            <>
              <span><span aria-hidden="true" className="racco-shade-swatch racco-shade-open" />Green: times open</span>
              <span><span aria-hidden="true" className="racco-shade-swatch racco-shade-full" />Red: full</span>
              <span><span aria-hidden="true" className="racco-shade-swatch racco-shade-off" />Grey: day off</span>
              <span>Each day also says which.</span>
            </>
          )}
        </div>
        {group && (
          <Modal
            title={`${clock(group.resource.start)}, ${group.group.length} sessions`} subtitle={format(group.start, 'EEE, MMM d, yyyy')}
            onClose={() => setGroup(null)} width={440}
          >
            <SessionList items={group.group} byTime={false} now={new Date()} user={user} role={role}
              onPick={(a) => { setGroup(null); setSel(a); }} askOutcome={(a, action) => { setGroup(null); askOutcome(a, action); }} />
          </Modal>
        )}
      </div>
  );
}
