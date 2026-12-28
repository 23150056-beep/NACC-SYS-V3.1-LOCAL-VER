import { useEffect, useState } from 'react';
import { clock } from '../../utils/time';
import { SESSION_MINUTES, lengthNote, scheduleName } from '../../utils/child';
import { Button, Icon } from '../../ui';
import { useToast } from '../../context/ToastContext';
import {
  PURPOSES, STATUS_COLOR, STATUS_LABEL, canRecordOutcome, psychologistColor,
} from './scheduleHelpers';

/* The minute, from a clock that ticks once a minute: "in 20 min" must age. */
export function useMinute() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const tick = () => setNow(new Date());
    const id = setInterval(tick, 60000);
    document.addEventListener('visibilitychange', tick);
    return () => { clearInterval(id); document.removeEventListener('visibilitychange', tick); };
  }, []);
  return now;
}

export const sortByStart = (list) => [...list].sort((x, y) => new Date(x.start) - new Date(y.start));
export const endOf = (a) => new Date(new Date(a.start).getTime() + (a.duration_minutes || SESSION_MINUTES) * 60000);

/* One session: the row opens the card; one that has started and is still
   scheduled offers its outcome to whoever may record it (the card's rule),
   through the same confirm. The buttons sit beside the row button, not inside
   it. `color` marks whose it is when several psychologists are listed. */
export function SessionRow({
  a, now = new Date(), user, role, onPick, askOutcome, tag = '', color = false, dateLine = '',
  words = ['Completed', 'No-show'], markFirst = false, brief = false,
}) {
  const toast = useToast();
  const start = new Date(a.start);
  const purpose = PURPOSES.find((p) => p.v === a.purpose)?.label || a.purpose;
  const quick = a.status === 'scheduled' && start <= now && canRecordOutcome(a, user, role);
  return (
    <li className="racco-today-row" style={color ? { borderLeft: `5px solid ${psychologistColor(a.psychologist)}` } : undefined}>
      <button type="button" className="racco-btn racco-today-open" onClick={() => onPick(a)}>
        <span aria-hidden="true" className="racco-today-dot" style={{ background: STATUS_COLOR[a.status] || 'var(--fill-brand, var(--blue-600))' }} />
        <span style={{ minWidth: 0, flex: 1 }}>
          <span className="racco-today-time">
            {dateLine && `${dateLine}, `}{clock(start)} – {clock(endOf(a))}{lengthNote(a.duration_minutes)}
            {tag && <span className={`racco-today-tag racco-today-tag-${tag.toLowerCase()}`}>{tag}</span>}
          </span>
          <span className="racco-today-name">{scheduleName(a)}</span>
          <span className="racco-today-sub">
            {brief ? purpose : `${purpose} · ${STATUS_LABEL[a.status] || a.status}${a.psychologist_name ? ` · ${a.psychologist_name}` : ''}`}
          </span>
        </span>
      </button>
      {quick && (
        <div className="racco-today-actions" role="group" aria-label={`Record the outcome for ${scheduleName(a)}`}>
          <Button size="sm" variant="primary" iconLeft={<Icon name="check" size={14} />}
            data-mark-first={markFirst || undefined}
            onClick={() => askOutcome(a, 'complete')}>{words[0]}</Button>
          <Button size="sm" variant="secondary" iconLeft={<Icon name="alert-triangle" size={14} />}
            onClick={() => { if (new Date(a.start) > new Date()) { toast.info('This session has not happened yet.'); return; } askOutcome(a, 'no_show'); }}>{words[1]}</Button>
        </div>
      )}
    </li>
  );
}

/* What an empty list says: still reading, could not be read, or truly none. */
export function NoSessions({ readState, onRetry, children }) {
  if (readState === 'loading') return <p className="racco-panel-empty" role="status">Loading…</p>;
  if (readState === 'failed') {
    return (
      <p className="racco-panel-empty" role="alert">
        Could not load the sessions.{' '}<button type="button" className="racco-linkbtn" onClick={() => onRetry()}>Try again</button>
      </p>
    );
  }
  return <p className="racco-panel-empty">{children}</p>;
}

/* A list in time order. With several psychologists in it, sessions at the
   same time sit together under their time, each marked with its colour. */
export function SessionList({ items, now, tags = {}, byTime = true, ...rest }) {
  const color = new Set(items.map((a) => a.psychologist)).size > 1;
  const groups = [];
  for (const a of items) {
    const key = clock(new Date(a.start));
    if (byTime && color && groups.length && groups[groups.length - 1].key === key) groups[groups.length - 1].list.push(a);
    else groups.push({ key, list: [a] });
  }
  const row = (a) => <SessionRow key={a.id} a={a} now={now} tag={tags[a.id] || ''} color={color} {...rest} />;
  return (
    <ul className="racco-today-list">
      {groups.map((g) => (g.list.length === 1 ? row(g.list[0]) : (
        <li key={g.list[0].id} className="racco-today-group">
          <div className="racco-today-grouphead">{g.key} · {g.list.length} sessions</div>
          <ul className="racco-today-list">{g.list.map(row)}</ul>
        </li>
      )))}
    </ul>
  );
}
