import { useLayout } from '../../context/LayoutContext';
import { isInNextSevenDays } from '../../utils/time';
import { paNotFinished } from '../../utils/preAssessment';

/* The summary tiles above Progress Monitoring.
 *
 * Counted from the rows the page has already loaded, by the SAME `inTile` rule
 * the list filters with, so "Session this week 3" can never open a list of 4.
 * Pressing a tile filters the list; pressing it again lets go. A tile at zero
 * is drawn quietly and never hidden, so the layout holds. */

export const TILES = [
  { key: 'all', label: 'All children', hint: 'Everyone being monitored' },
  { key: 'week', label: 'Session this week', hint: 'In the next 7 days', empty: 'No sessions are booked in the next 7 days.' },
  { key: 'pa', label: 'Pre-assessment not finished', hint: 'Not started or in progress', empty: 'Every pre-assessment is finished.' },
  { key: 'quiet', label: 'No update in 30 days', hint: 'Nothing changed for a month', alert: true, empty: 'Every child has had an update in the last 30 days.' },
];

/* "2026-12-18" (or "2026-12-18 9:00 AM") as a local day, or null. */
export function localDay(text) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(text || ''));
  return m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : null;
}

const shiftDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);

/* The one rule for which child a tile holds. */
export function inTile(key, r, now = new Date()) {
  switch (key) {
    case 'all': return true;
    case 'week': {
      const day = /^\d{4}-\d{2}-\d{2}/.test(String(r.next_session || '')) ? String(r.next_session).slice(0, 10) : null;
      return !!day && isInNextSevenDays(day, now);
    }
    case 'pa': return paNotFinished(r);
    case 'quiet': {
      const d = r.last_updated ? new Date(r.last_updated) : null;
      return !d || Number.isNaN(d.getTime()) || d < shiftDays(now, -30);
    }
    default: return false;
  }
}

export default function MonitoringSummary({ rows, value, onChange, loading }) {
  const { paneWidth } = useLayout();
  const cols = paneWidth >= 700 ? 4 : 2;
  const now = new Date();
  return (
    <div
      className="racco-tiles racco-glass"
      role="group" aria-label="Monitoring summary. Press a tile to filter the list."
      style={{ display: 'grid', gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gap: 1, background: 'var(--border)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', overflow: 'hidden' }}
    >
      {TILES.map((t) => {
        const n = rows.filter((r) => inTile(t.key, r, now)).length;
        // "all" is the unfiltered list, so it is pressed when no other tile is.
        const on = t.key === 'all' ? !value : value === t.key;
        const live = n > 0;
        const warn = t.alert && live;
        return (
          <button
            key={t.key} type="button" className="racco-queue-tile"
            aria-pressed={on}
            aria-label={`${loading ? 'Loading' : n} ${t.label}. ${t.hint}`}
            onClick={() => onChange(t.key === 'all' || on ? null : t.key)}
            style={{
              background: on ? 'var(--blue-50)' : 'var(--surface)', border: 'none', textAlign: 'left',
              borderBottom: on ? '3px solid var(--blue-500)' : '3px solid transparent',
              padding: '14px 16px 11px', display: 'flex', flexDirection: 'column', gap: 5, minWidth: 0,
              fontFamily: 'var(--font-sans)', cursor: 'pointer',
            }}
          >
            <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 28, lineHeight: 1, color: warn ? 'var(--amber-700)' : live ? 'var(--text-strong)' : 'var(--text-muted)', fontVariantNumeric: 'tabular-nums' }}>
              {loading ? '–' : n}
            </span>
            <span style={{ fontWeight: 700, fontSize: 14, lineHeight: '19px', color: live ? 'var(--text-strong)' : 'var(--text-muted)' }}>{t.label}</span>
            <span style={{ fontSize: 12.5, lineHeight: '17px', color: 'var(--text-muted)', overflowWrap: 'break-word' }}>{t.hint}</span>
          </button>
        );
      })}
    </div>
  );
}
