import { useMemo } from 'react';
import { useLayout } from '../../context/LayoutContext';
import { TILES, countsFor, roleBreakdown } from './accountTiles';

/* The overview strip at the top of User Management. Each tile is a button that
 * sets the directory's filter and shows as pressed; pressing it again lets go.
 * A tile at zero is drawn quietly, never hidden, so the layout stays put. */
export default function OverviewStrip({ users, value, onChange, loading }) {
  const { paneWidth } = useLayout();
  const counts = useMemo(() => countsFor(users), [users]);
  const breakdown = useMemo(() => roleBreakdown(users), [users]);
  // Six tiles: 6, 3 or 2 to a row, so no row is left short.
  const cols = paneWidth >= 900 ? 6 : paneWidth >= 340 ? 3 : 2;
  const tight = paneWidth < 560;   // a phone: the hint stays in the name only

  return (
    <div
      className="racco-tiles"
      role="group" aria-label="Account overview. Press a tile to filter the list."
      style={{ display: 'grid', gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gap: 1, background: 'var(--border)', borderBottom: '1px solid var(--border)' }}
    >
      {TILES.map((t) => {
        const n = counts[t.key];
        const on = value === t.key;
        const hint = t.key === 'active' ? breakdown : t.hint;
        const live = n > 0;
        return (
          <button
            key={t.key} type="button" className="racco-queue-tile"
            aria-pressed={on}
            aria-label={`${n} ${t.label}. ${hint}`}
            onClick={() => onChange(on ? null : t.key)}
            style={{
              background: on ? 'var(--blue-50)' : 'var(--surface)', border: 'none', textAlign: 'left',
              borderBottom: on ? '3px solid var(--blue-500)' : '3px solid transparent',
              padding: tight ? '9px 8px 6px 10px' : '12px 12px 9px 14px', display: 'flex', flexDirection: 'column', gap: 4, minWidth: 0,
              fontFamily: 'var(--font-sans)', cursor: 'pointer',
            }}
          >
            <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: tight ? 22 : 28, lineHeight: 1, color: live ? 'var(--text-strong)' : 'var(--text-muted)', fontVariantNumeric: 'tabular-nums' }}>
              {loading ? '–' : n}
            </span>
            <span style={{ fontWeight: 800, fontSize: 12.5, lineHeight: '16px', color: live ? 'var(--text-strong)' : 'var(--text-muted)' }}>{t.label}</span>
            {!tight && <span style={{ fontSize: 11, lineHeight: '15px', color: 'var(--text-muted)', overflowWrap: 'break-word' }}>{hint}</span>}
          </button>
        );
      })}
    </div>
  );
}
