import { Modal } from '../../ui';
import { clock } from '../../utils/time';
import { SESSION_MINUTES, scheduleName } from '../../utils/child';
import { PURPOSES, STATUS_COLOR, STATUS_LABEL } from './scheduleHelpers';

/* One day's sessions in time order. Each row opens that session's card. Kept
   as its own component so it can move into a side panel later. */
export function DayListBody({ day, items, onPick }) {
  if (!items.length) return <p style={{ margin: 0, color: 'var(--text-muted)' }}>No sessions on {day}.</p>;
  return (
    <ul style={{ listStyle: 'none', margin: 0, padding: 0, display: 'flex', flexDirection: 'column', gap: 6 }}>
      {items.map((a) => {
        const start = new Date(a.start);
        const end = new Date(start.getTime() + (a.duration_minutes || SESSION_MINUTES) * 60000);
        const purpose = PURPOSES.find((p) => p.v === a.purpose)?.label || a.purpose;
        return (
          <li key={a.id}>
            <button
              type="button"
              className="racco-btn"
              onClick={() => onPick(a)}
              style={{ width: '100%', textAlign: 'left', display: 'flex', gap: 10, alignItems: 'center', padding: '10px 12px', background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, cursor: 'pointer', font: 'inherit', color: 'var(--text)' }}
            >
              <span aria-hidden="true" style={{ width: 10, height: 10, borderRadius: 5, flex: 'none', background: STATUS_COLOR[a.status] || 'var(--blue-600)' }} />
              <span style={{ minWidth: 0, flex: 1 }}>
                <span style={{ display: 'block', fontWeight: 600 }}>{clock(start)} – {clock(end)} · {scheduleName(a)}</span>
                <span style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)' }}>
                  {purpose} · {STATUS_LABEL[a.status] || a.status}{a.psychologist_name ? ` · ${a.psychologist_name}` : ''}
                </span>
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

export default function DayList({ date, items, onClose, onPick }) {
  if (!date) return null;
  const heading = date.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });
  const sorted = [...items].sort((x, y) => new Date(x.start) - new Date(y.start));
  return (
    <Modal open onClose={onClose} title={heading} subtitle={`${sorted.length} ${sorted.length === 1 ? 'session' : 'sessions'}`} width={520}>
      <DayListBody day={heading} items={sorted} onPick={onPick} />
    </Modal>
  );
}
