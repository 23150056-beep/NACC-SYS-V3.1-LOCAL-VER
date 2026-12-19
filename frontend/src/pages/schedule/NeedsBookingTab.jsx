import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import api from '../../api/client';
import { weekdayDate, clock } from '../../utils/time';
import { firstError } from '../../utils/errors';
import { Button, Icon } from '../../ui';

const lastSeen = (r) => (r.last_completed ? `Last session ${weekdayDate(r.last_completed)}` : 'Never seen');

/* "Find a time": asked for this row only, when pressed. Up to three times,
   each a button that opens the booking form filled in. */
function FindATime({ row, onPick }) {
  const [open, setOpen] = useState(false);
  const [st, setSt] = useState({ loading: false, error: '', slots: null, reason: '' });
  const seq = useRef(0);
  const ask = () => {
    const mine = ++seq.current;
    setSt({ loading: true, error: '', slots: null, reason: '' });
    api.get(`/availability/next-slots/?child=${row.child_id}`)
      .then((r) => { if (mine === seq.current) setSt({ loading: false, error: '', slots: r.data.slots || [], reason: r.data.reason || '' }); })
      .catch((err) => { if (mine === seq.current) setSt({ loading: false, error: firstError(err.response?.data, 'Could not look for a time.'), slots: null, reason: '' }); });
  };
  const toggle = () => { const next = !open; setOpen(next); if (next) ask(); };
  const regionId = `racco-find-${row.child_id}`;
  return (
    <>
      <Button size="sm" variant="secondary" aria-expanded={open} aria-controls={regionId} onClick={toggle}
        data-return-focus={`needs-${row.child_id}`} iconLeft={<Icon name="clock" size={14} />}>Find a time</Button>
      {open && (
        <div id={regionId} role="region" aria-label={`Times for ${row.child_name}`} className="racco-needs-times">
          {st.loading && <p className="racco-panel-empty" role="status">Looking for times…</p>}
          {st.error && (
            <p className="racco-panel-empty" role="alert">{st.error}{' '}
              <button type="button" className="racco-linkbtn" onClick={ask}>Try again</button></p>
          )}
          {st.slots && st.slots.length === 0 && (
            <p className="racco-panel-empty">{st.reason || 'No open time was found.'}</p>
          )}
          {st.slots && st.slots.length > 0 && (
            <div className="racco-needs-slots" role="group" aria-label="Open times">
              {st.slots.slice(0, 3).map((s) => (
                <Button key={`${s.date}-${s.start}`} size="sm" variant="primary" data-return-focus={`needs-${row.child_id}`} onClick={() => onPick(row, s)}>
                  {weekdayDate(s.date)}, {clock(s.start)}
                </Button>
              ))}
            </div>
          )}
        </div>
      )}
    </>
  );
}

function Name({ row }) {
  return <Link className="racco-needs-name" to={`/report/child/${row.child_id}`}>{row.child_name}</Link>;
}

/* Why a row cannot be booked yet, and where to put it right. */
function whyNot(r) {
  if (!r.has_referral) return { text: 'No case referral on file.', to: `/reports?upload=1&child=${r.child_id}`, label: 'File the referral' };
  return { text: 'No psychologist yet.', to: `/children?edit=${r.child_id}`, label: 'Ask a psychologist' };
}

export default function NeedsBookingTab({ list, onPick }) {
  const { rows, error, refresh } = list;
  const bookable = (rows || []).filter((r) => r.bookable);
  const blocked = (rows || []).filter((r) => !r.bookable);
  return (
    <div className="racco-today">
      <div>
        <h3 className="racco-panel-h">Needs booking</h3>
        <div className="racco-panel-sub">Children with no session to come, or a follow-up overdue.</div>
      </div>
      {error && (
        <p className="racco-panel-empty" role="alert">
          {rows ? 'Could not refresh this list; showing what was loaded.' : 'Could not load this list.'}{' '}
          <button type="button" className="racco-linkbtn" onClick={refresh}>Try again</button>
        </p>
      )}
      {!rows && !error && <p className="racco-panel-empty" role="status">Loading…</p>}
      {rows && rows.length === 0 && <p className="racco-panel-empty">Everyone has a session to come.</p>}
      {bookable.length > 0 && (
        <ul className="racco-today-list" aria-label="Ready to book">
          {bookable.map((r) => (
            <li key={r.child_id} className="racco-today-row racco-needs-row">
              <div className="racco-needs-head">
                <Name row={r} />
                {r.overdue && <span className="racco-needs-chip">Overdue</span>}
              </div>
              <div className="racco-today-sub">{r.case_number} · {r.psychologist?.name}</div>
              <div className="racco-today-sub">{lastSeen(r)}</div>
              <FindATime row={r} onPick={onPick} />
            </li>
          ))}
        </ul>
      )}
      {blocked.length > 0 && (
        <section aria-labelledby="racco-needs-blocked-h">
          <h4 id="racco-needs-blocked-h" className="racco-needs-sub">Can&apos;t book yet</h4>
          <ul className="racco-today-list">
            {blocked.map((r) => {
              const w = whyNot(r);
              return (
                <li key={r.child_id} className="racco-today-row racco-needs-row">
                  <div className="racco-needs-head"><Name row={r} />{r.overdue && <span className="racco-needs-chip">Overdue</span>}</div>
                  <div className="racco-today-sub">{r.case_number} · {lastSeen(r)}</div>
                  <div className="racco-today-sub">{w.text} <Link className="racco-needs-link" to={w.to}>{w.label}</Link></div>
                </li>
              );
            })}
          </ul>
        </section>
      )}
    </div>
  );
}
