import { useCallback, useEffect, useRef, useState } from 'react';
import api from '../../api/client';
import UserAvatar from '../../components/UserAvatar';
import { Alert, Button } from '../../ui';

/* "Mon, Dec 21" - the day written out, whatever the browser's region. */
function writtenDay(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ''));
  if (!m) return '';
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
    .toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric' });
}

/* Who has time soonest, for whoever books for others. One answer from
   /availability/psychologists/ with no child and no day: the server walks each
   person's diary to their first open day and says it (or why there is none).
   The rows come in the server's order. A row is a button that narrows the
   calendar to that person. A failed read says so and offers Try again; nobody
   is greyed on a guess. */
export default function WhoIsFree({ onPick, version = 0, offered = null }) {
  const [state, setState] = useState({ rows: null, error: false });
  const seq = useRef(0);
  const load = useCallback(() => {
    const mine = ++seq.current;
    api.get('/availability/psychologists/')
      .then((r) => { if (mine === seq.current) setState({ rows: r.data.psychologists || [], error: false }); })
      .catch(() => { if (mine === seq.current) setState((s) => ({ rows: s.rows, error: true })); });
  }, []);
  useEffect(() => { load(); return () => { seq.current += 1; }; }, [load, version]);

  const { error } = state;
  // Open first (stable), then the rest; a person the page does not offer for
  // booking (not in /psychologists/) is named as such.
  const rows = state.rows && [...state.rows].sort((a, b) => (b.state === 'open') - (a.state === 'open'));
  const notOffered = (p) => !!offered && !offered.some((o) => String(o.id) === String(p.id));
  return (
    <section aria-label="Who is free" style={{ marginBottom: 14 }}>
      <div className="racco-eyebrow" style={{ fontSize: 10, marginBottom: 8 }}>Who is free</div>
      {error && (
        <Alert tone="warning">
          <span style={{ marginRight: 10 }}>Could not check who is free.</span>
          <Button type="button" variant="secondary" size="sm" onClick={load}>Try again</Button>
        </Alert>
      )}
      {!error && rows === null && <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>Checking who is free…</div>}
      {rows && rows.length === 0 && !error && <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No psychologists to show yet.</div>}
      {rows && rows.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          {rows.map((p) => (
            <button
              key={p.id} type="button" className="racco-btn"
              onClick={() => onPick({ id: p.id, name: p.name })}
              style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 12px', borderRadius: 'var(--radius-lg)', border: p.state === 'open' ? '1px solid var(--border)' : '1px dashed var(--ink-400)', background: p.state === 'open' ? 'var(--surface)' : 'var(--ink-50)', cursor: 'pointer', font: 'inherit', textAlign: 'left', width: '100%' }}
            >
              <UserAvatar userId={p.id} name={p.name} tone="brand" size="sm" />
              <span style={{ flex: 1, minWidth: 0 }}>
                <span style={{ display: 'block', fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{p.name}{notOffered(p) ? ' (not offered for booking)' : ''}</span>
                <span style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)' }}>
                  {p.state === 'open' && p.next_open ? `Next open: ${writtenDay(p.next_open)}` : (p.label || 'Not open for booking')}
                </span>
              </span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
