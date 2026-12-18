import { Icon } from '../../ui';
import { weekDays } from './scheduleHelpers';

const day = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString('en-US', { month: 'short', day: 'numeric' });

/* Who is away this week, from the leave already loaded. Each name is a button
   that narrows the calendar to that psychologist. */
export default function AwayBanner({ leave, setCalPsy }) {
  const week = weekDays();
  const first = week[0];
  const last = week[6];
  const away = new Map();
  for (const l of leave) {
    const from = String(l.starts_on || '').slice(0, 10);
    const to = String(l.ends_on || l.starts_on || '').slice(0, 10);
    if (!from || to < first || from > last) continue;
    if (!away.has(l.psychologist)) away.set(l.psychologist, { id: l.psychologist, name: l.psychologist_name || 'Someone', spans: [] });
    away.get(l.psychologist).spans.push(from === to ? day(from) : `${day(from)} – ${day(to)}`);
  }
  if (away.size === 0) return null;
  return (
    <div
      role="status"
      style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '4px 12px', padding: '8px 14px', borderRadius: 'var(--radius-lg)', background: 'var(--amber-50)', border: '1px solid var(--amber-500)', fontSize: 13, color: 'var(--text-strong)' }}
    >
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 800 }}>
        <Icon name="plane" size={15} />Away this week ({day(first)} – {day(last)})
      </span>
      {[...away.values()].map((a) => (
        <span key={a.id}>
          <button
            type="button" onClick={() => setCalPsy(String(a.id))} className="racco-btn"
            style={{ background: 'none', border: 'none', padding: 0, font: 'inherit', fontWeight: 700, color: 'var(--blue-700)', textDecoration: 'underline', cursor: 'pointer' }}
          >{a.name}</button>
          {' '}{a.spans.join(', ')}
        </span>
      ))}
    </div>
  );
}
