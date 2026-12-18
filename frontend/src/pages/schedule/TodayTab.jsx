import { useEffect, useMemo, useState } from 'react';
import { clock, weekdayDate } from '../../utils/time';
import { SESSION_MINUTES, lengthNote, scheduleName } from '../../utils/child';
import { Button, Icon } from '../../ui';
import { useToast } from '../../context/ToastContext';
import {
  PURPOSES, STATUS_COLOR, STATUS_LABEL, canRecordOutcome, daysOfLeave, filterAppointments, inWords, isoOf, todayIso,
} from './scheduleHelpers';

/* The minute, from a clock that ticks once a minute: "in 20 min" must age. */
function useMinute() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const tick = () => setNow(new Date());
    const id = setInterval(tick, 60000);
    document.addEventListener('visibilitychange', tick);
    return () => { clearInterval(id); document.removeEventListener('visibilitychange', tick); };
  }, []);
  return now;
}

const sortByStart = (list) => [...list].sort((x, y) => new Date(x.start) - new Date(y.start));

/* One session in the list: the row opens the card; a past one that is still
   scheduled offers its outcome to whoever may record it (the card's rule),
   through the same confirm. The buttons sit beside the row button, not inside
   it. */
function Row({ a, now, user, role, onPick, askOutcome }) {
  const toast = useToast();
  const start = new Date(a.start);
  const end = new Date(start.getTime() + (a.duration_minutes || SESSION_MINUTES) * 60000);
  const purpose = PURPOSES.find((p) => p.v === a.purpose)?.label || a.purpose;
  const quick = a.status === 'scheduled' && start <= now && !a.name_hidden && canRecordOutcome(a, user, role);
  return (
    <li className="racco-today-row">
      <button type="button" className="racco-btn racco-today-open" onClick={() => onPick(a)}>
        <span aria-hidden="true" className="racco-today-dot" style={{ background: STATUS_COLOR[a.status] || 'var(--blue-600)' }} />
        <span style={{ minWidth: 0, flex: 1 }}>
          <span className="racco-today-time">{clock(start)} – {clock(end)}{lengthNote(a.duration_minutes)}</span>
          <span className="racco-today-name">{scheduleName(a)}</span>
          <span className="racco-today-sub">
            {purpose} · {STATUS_LABEL[a.status] || a.status}{a.psychologist_name ? ` · ${a.psychologist_name}` : ''}
          </span>
        </span>
      </button>
      {quick && (
        <div className="racco-today-actions" role="group" aria-label={`Record the outcome for ${scheduleName(a)}`}>
          <Button size="sm" variant="primary" iconLeft={<Icon name="check" size={14} />}
            onClick={() => askOutcome(a, 'complete')}>Completed</Button>
          <Button size="sm" variant="secondary" iconLeft={<Icon name="alert-triangle" size={14} />}
            onClick={() => { if (new Date(a.start) > new Date()) { toast.info('This session has not happened yet.'); return; } askOutcome(a, 'no_show'); }}>No-show</Button>
        </div>
      )}
    </li>
  );
}

/* The Today tab: today's sessions in time order, who is away, and what is
   next; or, after a click on a calendar day, that day's list with a way back.
   It honours the status chips and "Only my children" the calendar honours. */
export default function TodayTab({
  appointments, todayAppointments, leave, filters, day, onBackToToday, user, role, isPsych, onPick, askOutcome,
}) {
  const now = useMinute();
  const iso = day ? isoOf(day) : todayIso();
  const isToday = iso === todayIso();
  // Today's list has its own read; another day comes from the calendar's.
  const items = useMemo(() => sortByStart(
    filterAppointments(isToday ? todayAppointments : appointments, filters)
      .filter((a) => isoOf(new Date(a.start)) === iso),
  ), [isToday, todayAppointments, appointments, filters, iso]);
  const away = useMemo(() => {
    const names = new Map();
    for (const l of leave) {
      if (isPsych && String(l.psychologist) !== String(user?.id)) continue;
      if (filters.calPsy && String(l.psychologist) !== String(filters.calPsy)) continue;
      if (daysOfLeave(l).includes(iso)) names.set(l.psychologist, l.psychologist_name || 'Someone');
    }
    return [...names.values()];
  }, [leave, isPsych, user?.id, filters.calPsy, iso]);

  const next = isToday
    ? items.find((a) => a.status === 'scheduled' && new Date(a.start) > now)
    : null;
  const heading = isToday ? 'Today' : weekdayDate(iso);
  const nextLine = !isToday ? '' : next
    ? `Next: ${clock(next.start)}, ${inWords(Math.max(0, Math.ceil((new Date(next.start) - now) / 60000)))}`
    : items.some((a) => a.status === 'scheduled') ? 'No more sessions to come today' : '';

  return (
    <div className="racco-today">
      {!isToday && (
        <Button variant="ghost" size="sm" onClick={onBackToToday} iconLeft={<Icon name="arrow-left" size={15} />}>Back to today</Button>
      )}
      <div>
        <h3 className="racco-panel-h">{heading}</h3>
        <div className="racco-panel-sub">
          {isToday ? `${weekdayDate(iso)} · ` : ''}{items.length} {items.length === 1 ? 'session' : 'sessions'}
        </div>
      </div>
      {nextLine && (
        <div role="status" className="racco-today-next"><Icon name="clock" size={15} />{nextLine}</div>
      )}
      {away.length > 0 && (
        <div className="racco-today-away">
          <Icon name="plane" size={15} />
          <span><strong>{isToday ? 'Away today' : 'Away'}:</strong> {away.join(', ')}</span>
        </div>
      )}
      {items.length === 0 ? (
        <p className="racco-panel-empty">No sessions {isToday ? 'today' : `on ${weekdayDate(iso)}`}.</p>
      ) : (
        <ul className="racco-today-list">
          {items.map((a) => (
            <Row key={a.id} a={a} now={now} user={user} role={role} onPick={onPick} askOutcome={askOutcome} />
          ))}
        </ul>
      )}
    </div>
  );
}
