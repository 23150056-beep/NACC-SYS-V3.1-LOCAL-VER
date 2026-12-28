import { useEffect, useRef } from 'react';
import { weekdayDate } from '../../utils/time';
import { SessionRow } from './SessionList';

/* The "To mark" queue: each past session with Held and Missed, one after
   another. Marking goes through the same confirm as everywhere else. */
export default function ToMarkTab({ list, user, role, onPick, askOutcome }) {
  const { rows, error, refresh } = list;
  const box = useRef(null);
  const had = useRef(0);
  // The row just marked is gone: move on to the next one rather than losing
  // the place.
  useEffect(() => {
    const n = rows ? rows.length : 0;
    if (had.current > n && (!document.activeElement || document.activeElement === document.body)) {
      (box.current?.querySelector('[data-mark-first]') || box.current?.querySelector('h2'))?.focus();
    }
    had.current = n;
  }, [rows]);
  return (
    <div className="racco-today" ref={box}>
      <div>
        <h2 className="racco-panel-h" tabIndex={-1}>To mark</h2>
        <div className="racco-panel-sub">Past sessions not marked yet, oldest first.</div>
      </div>
      {error && (
        <p className="racco-panel-empty" role="alert">
          Could not load this list.{' '}<button type="button" className="racco-linkbtn" onClick={() => refresh()}>Try again</button>
        </p>
      )}
      {!rows && !error && <p className="racco-panel-empty" role="status">Loading…</p>}
      {rows && rows.length === 0 && <p className="racco-panel-empty">Nothing to mark. All past sessions are recorded.</p>}
      {rows && rows.length > 0 && (
        <ul className="racco-today-list">
          {rows.map((a, i) => (
            <SessionRow
              key={a.id} a={a} user={user} role={role} onPick={onPick} askOutcome={askOutcome}
              dateLine={weekdayDate(a.start)} words={['Held', 'Missed']} markFirst={i === 0} brief
            />
          ))}
        </ul>
      )}
    </div>
  );
}
