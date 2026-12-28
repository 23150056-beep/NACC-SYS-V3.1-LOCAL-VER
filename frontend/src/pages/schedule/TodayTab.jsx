import { useMemo, useState } from 'react';
import { agencyDay, clock, weekdayDate } from '../../utils/time';
import { Button, Icon } from '../../ui';
import { daysOfLeave, filterAppointments, inWords, isoOf, isUnmarked, canRecordOutcome, todayIso } from './scheduleHelpers';
import { NoSessions, SessionList, endOf, sortByStart, useMinute } from './SessionList';

/* The names of those away on a day, for the lists. */
export function awayNames(leave, iso, { isPsych, user, calPsy }) {
  const names = new Map();
  for (const l of leave) {
    if (isPsych && String(l.psychologist) !== String(user?.id)) continue;
    if (calPsy && String(l.psychologist) !== String(calPsy)) continue;
    if (daysOfLeave(l).includes(iso)) names.set(l.psychologist, l.psychologist_name || 'Someone');
  }
  return [...names.values()];
}

/* The Today tab: today's sessions in time order, who is away, and what is
   next; or, after a click on a calendar day, that day's list with a way back.
   Sessions already over fold into "Earlier today". It honours the status chips
   and "Only my children" the calendar honours. */
export default function TodayTab({
  appointments, todayAppointments, leave, filters, day, onBackToToday, user, role, isPsych, onPick, askOutcome, readState, onRetry,
}) {
  const now = useMinute();
  const [showEarlier, setShowEarlier] = useState(false);
  const iso = day ? isoOf(day) : todayIso();
  const isToday = iso === todayIso();
  // Today's list has its own read; another day comes from the calendar's.
  const items = useMemo(() => sortByStart(
    filterAppointments(isToday ? todayAppointments : appointments, filters)
      .filter((a) => agencyDay(a.start) === iso),
  ), [isToday, todayAppointments, appointments, filters, iso]);
  const away = useMemo(() => awayNames(leave, iso, { isPsych, user, calPsy: filters.calPsy }), [leave, isPsych, user, filters.calPsy, iso]);

  const next = isToday ? items.find((a) => a.status === 'scheduled' && new Date(a.start) > now) : null;
  const tags = {};
  if (isToday) {
    for (const a of items) if (a.status === 'scheduled' && new Date(a.start) <= now && endOf(a) > now) tags[a.id] = 'Now';
    if (next) tags[next.id] = 'Next';
  }
  const earlier = isToday ? items.filter((a) => endOf(a) <= now) : [];
  const rest = items.filter((a) => !earlier.includes(a));
  const unmarked = earlier.filter((a) => isUnmarked(a, now) && canRecordOutcome(a, user, role)).length;
  const heading = isToday ? 'Today' : weekdayDate(iso);
  const nextLine = !isToday ? '' : next
    ? `Next: ${clock(next.start)}, ${inWords(Math.max(0, Math.ceil((new Date(next.start) - now) / 60000)))}`
    : items.some((a) => a.status === 'scheduled') ? 'No more sessions to come today' : '';
  const listProps = { now, tags, user, role, onPick, askOutcome };

  return (
    <div className="racco-today">
      {!isToday && (
        <Button variant="ghost" size="sm" onClick={onBackToToday} iconLeft={<Icon name="arrow-left" size={15} />}>Back to today</Button>
      )}
      <div>
        <h2 className="racco-panel-h">{heading}</h2>
        <div className="racco-panel-sub">
          {isToday ? weekdayDate(iso) : ''}{readState ? '' : `${isToday ? ' · ' : ''}${items.length} ${items.length === 1 ? 'session' : 'sessions'}`}
        </div>
      </div>
      {nextLine && (
        <div className="racco-today-next"><Icon name="clock" size={15} />{nextLine}</div>
      )}
      {away.length > 0 && (
        <div className="racco-today-away">
          <Icon name="plane" size={15} />
          <span><strong>{isToday ? 'Away today' : 'Away'}:</strong> {away.join(', ')}</span>
        </div>
      )}
      {items.length === 0 && (
        <NoSessions readState={readState} onRetry={onRetry}>No sessions {isToday ? 'today' : `on ${weekdayDate(iso)}`}.</NoSessions>
      )}
      {earlier.length > 0 && (
        <button type="button" className="racco-btn racco-today-fold" aria-expanded={showEarlier} onClick={() => setShowEarlier((v) => !v)}>
          <Icon name={showEarlier ? 'chevron-down' : 'chevron-right'} size={15} />
          Earlier today ({earlier.length}){unmarked > 0 && <span className="racco-today-foldnote">{unmarked} to mark</span>}
        </button>
      )}
      {showEarlier && earlier.length > 0 && <SessionList items={earlier} {...listProps} />}
      {rest.length > 0 && <SessionList items={rest} {...listProps} />}
    </div>
  );
}
