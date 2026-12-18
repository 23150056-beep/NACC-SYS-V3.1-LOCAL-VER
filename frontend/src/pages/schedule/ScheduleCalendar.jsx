import { useCallback, useMemo } from 'react';
import { Calendar, dateFnsLocalizer } from 'react-big-calendar';
import { format, parse, startOfWeek, getDay } from 'date-fns';
import { enUS } from 'date-fns/locale';
import 'react-big-calendar/lib/css/react-big-calendar.css';
import './calendarToolbar.css';
import { Icon } from '../../ui';
import { clock } from '../../utils/time';
import { SESSION_MINUTES, scheduleName, shortName } from '../../utils/child';
import {
  AWAY_STRIPES, PURPOSES, STATUS_COLOR, daysOfLeave, isoOf, psychologistColor,
} from './scheduleHelpers';

const localizer = dateFnsLocalizer({ format, parse, startOfWeek, getDay, locales: { 'en-US': enUS } });
// Every time the calendar draws, on the 12-hour clock. The localizer's own
// defaults ask the locale ('p'), which is 12-hour in en-US only by luck.
const CAL_FORMATS = {
  timeGutterFormat: (d) => clock(d),
  agendaTimeFormat: (d) => clock(d),
  eventTimeRangeFormat: ({ start, end }) => `${clock(start)} – ${clock(end)}`,
  eventTimeRangeStartFormat: ({ start }) => `${clock(start)} – `,
  eventTimeRangeEndFormat: ({ end }) => ` – ${clock(end)}`,
  selectRangeFormat: ({ start, end }) => `${clock(start)} – ${clock(end)}`,
  agendaTimeRangeFormat: ({ start, end }) => `${clock(start)} – ${clock(end)}`,
};

const UNIT = { month: 'month', week: 'week', day: 'day', agenda: 'agenda' };

/* One row at every width: icon arrows with names, the title shrinking with an
   ellipsis, and the views as short buttons. */
function CalendarToolbar({ label, view, views, onNavigate, onView }) {
  const unit = UNIT[view] || 'month';
  return (
    <div className="rbc-toolbar racco-cal-toolbar">
      <span className="rbc-btn-group">
        <button type="button" aria-label={`Previous ${unit}`} title={`Previous ${unit}`} className="racco-cal-arrow" onClick={() => onNavigate('PREV')}><Icon name="chevron-left" size={16} /></button>
        <button type="button" className="racco-cal-today" onClick={() => onNavigate('TODAY')}>Today</button>
        <button type="button" aria-label={`Next ${unit}`} title={`Next ${unit}`} className="racco-cal-arrow" onClick={() => onNavigate('NEXT')}><Icon name="chevron-right" size={16} /></button>
      </span>
      <span className="rbc-toolbar-label">{label}</span>
      <span className="rbc-btn-group">
        {views.map((v) => (
          <button key={v} type="button" aria-pressed={view === v} className={view === v ? 'rbc-active' : ''} onClick={() => onView(v)}>{v.charAt(0).toUpperCase() + v.slice(1)}</button>
        ))}
      </span>
    </div>
  );
}

export default function ScheduleCalendar({
  appointments, leave, calPsy, isPsych, user, calDate, setCalDate, calView, setCalView,
  canBook, setSel, setBooking, setError, hiddenStatuses, onlyMine,
}) {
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
  const dayPropGetter = useCallback((date) => (
    shadeAway && awayByDay.has(isoOf(date)) ? { style: { background: AWAY_STRIPES } } : {}
  ), [awayByDay, shadeAway]);
  // react-big-calendar's own date number, plus who is away that day.
  const calComponents = useMemo(() => ({
    toolbar: CalendarToolbar,
    month: {
      dateHeader: ({ label, date, drilldownView, onDrillDown }) => {
        const away = awayByDay.get(isoOf(date));
        const who = away ? [...new Set(away.map((a) => a.name))] : [];
        return (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 4, padding: '0 3px' }}>
            {who.length > 0 ? (
              <span
                className="racco-away-tag"
                title={`Away: ${who.join(', ')}${away[0].reason ? ` (${away[0].reason})` : ''}`}
              >
                Away{shadeAway ? '' : `: ${who.length === 1 ? shortName(who[0]) : `${who.length} people`}`}
              </span>
            ) : <span />}
            {drilldownView
              ? <button type="button" className="rbc-button-link" onClick={onDrillDown}>{label}</button>
              : <span>{label}</span>}
          </div>
        );
      },
    },
  }), [awayByDay, shadeAway]);

  const events = useMemo(() => appointments
    .filter((a) => !calPsy || String(a.psychologist) === String(calPsy))
    .filter((a) => !hiddenStatuses.has(a.status))
    // A row with a name on it is one the social worker may see by name: theirs.
    .filter((a) => !onlyMine || !a.name_hidden)
    .map((a) => {
    const start = new Date(a.start);
    return {
      id: a.id,
      // A social worker sees names only for children they referred; others
      // read "C-0042 · Ref. E. Pascua" (utils/child.js scheduleName).
      title: `${scheduleName(a)} · ${PURPOSES.find((p) => p.v === a.purpose)?.label || a.purpose}`,
      start,
      end: new Date(start.getTime() + (a.duration_minutes || SESSION_MINUTES) * 60000),
      resource: a,
    };
  }), [appointments, calPsy, hiddenStatuses, onlyMine]);

  // Whose diary an event belongs to, shown only when more than one is on screen.
  const manyPsychologists = useMemo(
    () => new Set(events.map((e) => e.resource.psychologist)).size > 1,
    [events],
  );
  const eventStyleGetter = useCallback((event) => ({
    style: {
      backgroundColor: STATUS_COLOR[event.resource.status] || 'var(--blue-600)',
      borderRadius: 6, border: 'none', ...(manyPsychologists ? { borderLeft: `5px solid ${psychologistColor(event.resource.psychologist)}` } : {}), color: '#fff', fontSize: 12, fontWeight: 600,
      /* No opacity fade. Dimming the whole chip took the white label down to
         1.6:1 against its own washed-out background — a cancelled session was
         the least readable thing on the calendar, when it is still a fact
         somebody needs to read. The strike-through already says cancelled,
         and the faint background is quiet enough on its own at 5.2:1. */
      textDecoration: event.resource.status === 'cancelled' ? 'line-through' : 'none',
    },
  }), [manyPsychologists]);

  return (
      <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', overflow: 'hidden' }}>
        <div style={{ height: 620 }}>
          <Calendar
            localizer={localizer}
            formats={CAL_FORMATS}
            events={events}
            startAccessor="start"
            endAccessor="end"
            views={['month', 'week', 'day']}
            popup
            eventPropGetter={eventStyleGetter}
            dayPropGetter={dayPropGetter}
            components={calComponents}
            onSelectEvent={(ev) => setSel(ev.resource)}
            selectable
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
              setBooking({
                child: '', psychologist: '',
                date: format(slot.start, 'yyyy-MM-dd'), time: '',
                purpose: 'session', duration: SESSION_MINUTES, notes: '',
              });
            }}
            style={{ fontFamily: 'var(--font-sans)', fontSize: 13, height: '100%' }}
          />
        </div>
      </div>
  );
}
