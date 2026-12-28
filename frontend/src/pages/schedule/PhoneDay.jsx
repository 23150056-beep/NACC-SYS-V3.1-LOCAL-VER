import { useEffect, useMemo, useRef } from 'react';
import { agencyDay, weekdayDate } from '../../utils/time';
import { Button, Icon } from '../../ui';
import { filterAppointments, isoOf, todayIso, weekDays } from './scheduleHelpers';
import { NoSessions, SessionList, sortByStart, useMinute } from './SessionList';
import { awayNames } from './TodayTab';

const dayOf = (iso) => { const [y, m, d] = iso.split('-').map(Number); return new Date(y, m - 1, d); };
const LETTER = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

/* The phone's calendar: a strip of the week's seven days and the chosen day's
   sessions under it. `date` is the calendar's own day, so Month and this agree. */
export default function PhoneDay({
  date, onDate, appointments, leave, filters, user, role, isPsych, onPick, askOutcome, canBook, onBookDay,
  focusDay, readState, onRetry,
}) {
  const now = useMinute();
  const iso = isoOf(date);
  const week = weekDays(date);
  const refs = useRef({});
  const shown = useMemo(() => filterAppointments(appointments, filters), [appointments, filters]);
  const perDay = useMemo(() => {
    const m = new Map();
    for (const a of shown) { const k = agencyDay(a.start); m.set(k, (m.get(k) || 0) + 1); }
    return m;
  }, [shown]);
  const items = sortByStart(shown.filter((a) => agencyDay(a.start) === iso));
  const away = awayNames(leave, iso, { isPsych, user, calPsy: filters.calPsy });
  useEffect(() => {
    if (!focusDay?.current) return;
    focusDay.current = false;
    refs.current[iso]?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const go = (days) => { const d = dayOf(iso); d.setDate(d.getDate() + days); onDate(d); };
  const onKey = (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, Home: -dayOf(iso).getDay(), End: 6 - dayOf(iso).getDay() }[e.key];
    if (step === undefined) return;
    e.preventDefault();
    const d = dayOf(iso); d.setDate(d.getDate() + step);
    onDate(d);
    setTimeout(() => refs.current[isoOf(d)]?.focus(), 0);
  };
  return (
    <div className="racco-phoneday racco-glass">
      <div className="racco-phoneday-nav">
        <Button variant="secondary" size="sm" aria-label="Previous week" onClick={() => go(-7)}><Icon name="chevron-left" size={16} /></Button>
        <Button variant="secondary" size="sm" onClick={() => onDate(dayOf(todayIso()))}>Today</Button>
        <Button variant="secondary" size="sm" aria-label="Next week" onClick={() => go(7)}><Icon name="chevron-right" size={16} /></Button>
      </div>
      <div className="racco-weekstrip" role="group" aria-label="Days of this week" onKeyDown={onKey}>
        {week.map((d) => {
          const n = perDay.get(d) || 0;
          return (
            <button
              key={d} type="button" ref={(el) => { refs.current[d] = el; }}
              className={`racco-btn racco-weekday${d === todayIso() ? ' is-today' : ''}`}
              aria-pressed={d === iso} tabIndex={d === iso ? 0 : -1}
              aria-label={`${LETTER[dayOf(d).getDay()]} ${Number(d.slice(8))} ${n ? `${n} ${n === 1 ? 'session' : 'sessions'}` : '– no sessions'}, ${weekdayDate(d)}`}
              onClick={() => onDate(dayOf(d))}
            >
              <span>{LETTER[dayOf(d).getDay()]}</span>{' '}
              <strong>{Number(d.slice(8))}</strong>{' '}
              <span className="racco-weekday-n">{n || '–'}</span>
            </button>
          );
        })}
      </div>
      <div className="racco-today">
        <div>
          <h2 className="racco-panel-h">{iso === todayIso() ? 'Today' : weekdayDate(iso)}</h2>
          {!readState && <div className="racco-panel-sub">{iso === todayIso() ? `${weekdayDate(iso)} · ` : ''}{items.length} {items.length === 1 ? 'session' : 'sessions'}</div>}
        </div>
        {away.length > 0 && (
          <div className="racco-today-away"><Icon name="plane" size={15} /><span><strong>Away:</strong> {away.join(', ')}</span></div>
        )}
        {items.length === 0
          ? <NoSessions readState={readState} onRetry={onRetry}>No sessions on this day.</NoSessions>
          : <SessionList items={items} now={now} user={user} role={role} onPick={onPick} askOutcome={askOutcome} />}
        {canBook && iso >= todayIso() && (
          <Button variant="secondary" fullWidth onClick={() => onBookDay(iso)} iconLeft={<Icon name="calendar-plus" size={16} />}>Book on this day</Button>
        )}
      </div>
    </div>
  );
}
