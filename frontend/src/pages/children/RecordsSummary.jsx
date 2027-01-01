import { useLayout } from '../../context/LayoutContext';
import { needsAttention } from './shared';
import { paNotFinished } from '../../utils/preAssessment';

/* The summary tiles above the Records list.
 *
 * They count ACTIVE records only, and only from the rows the page has already
 * loaded plus its seven-day appointment map: no request of its own, so a tile
 * can never disagree with the list under it. The same `inTile` rule feeds the
 * counts and the list's filter, which is what keeps "Need something 3" from
 * opening a list of 4. Pressing a tile filters the list; pressing it again lets
 * go. A tile at zero is drawn quietly and never hidden, so the layout holds. */

const MANAGE_TILES = (isAdmin) => [
  { key: 'all', label: isAdmin ? 'Active records' : 'My children', hint: 'All open cases' },
  { key: 'action', label: 'Need something', hint: 'Referral, psychologist or consent missing', alert: true },
  { key: 'week', label: 'Session this week', hint: 'In the next 7 days' },
  { key: 'nopsych', label: 'No psychologist yet', hint: 'Not assigned' },
];
const PSYCH_TILES = [
  { key: 'all', label: 'My children', hint: 'All open cases' },
  { key: 'week', label: 'Session this week', hint: 'In the next 7 days' },
  { key: 'pa', label: 'Pre-assessment not finished', hint: 'Not started or in progress' },
  { key: 'consent', label: 'No consent yet', hint: 'No signed consent on file' },
];

export const tilesFor = ({ isPsych, isAdmin }) => (isPsych ? PSYCH_TILES : MANAGE_TILES(isAdmin));

/* The one rule for which active record a tile holds. */
export function inTile(key, c, apptsByChild) {
  if (c.status !== 'active') return false;
  switch (key) {
    case 'all': return true;
    case 'action': return needsAttention(c).some((i) => i.tone !== 'neutral');
    case 'week': return (apptsByChild[c.id] || []).length > 0;
    case 'nopsych': return !c.psychologist;
    case 'pa': return paNotFinished(c);
    case 'consent': return c.needs_consent;
    default: return false;
  }
}

export default function RecordsSummary({ rows, apptsByChild, tiles, value, onChange, loading }) {
  const { paneWidth } = useLayout();
  const cols = paneWidth >= 700 ? 4 : 2;
  return (
    <div
      className="racco-tiles racco-rec-tiles racco-glass"
      role="group" aria-label="Records summary. Press a tile to filter the list."
      style={{ display: 'grid', gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gap: 1, background: 'var(--border)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', overflow: 'hidden' }}
    >
      {tiles.map((t) => {
        const n = rows.filter((c) => inTile(t.key, c, apptsByChild)).length;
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
              padding: '10px 14px 7px', display: 'flex', flexDirection: 'column', gap: 3, minWidth: 0,
              fontFamily: 'var(--font-sans)', cursor: 'pointer',
            }}
          >
            {/* The number beside its label: a line less on every tile. */}
            <span style={{ display: 'flex', alignItems: 'center', gap: 9, minWidth: 0 }}>
              <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 28, lineHeight: 1, color: warn ? 'var(--amber-700)' : live ? 'var(--text-strong)' : 'var(--text-muted)', fontVariantNumeric: 'tabular-nums' }}>
                {loading ? '–' : n}
              </span>{' '}
              <span style={{ fontWeight: 700, fontSize: 14, lineHeight: '18px', color: live ? 'var(--text-strong)' : 'var(--text-muted)', minWidth: 0 }}>{t.label}</span>
            </span>
            <span className="racco-rec-hint">{t.hint}</span>
          </button>
        );
      })}
    </div>
  );
}
