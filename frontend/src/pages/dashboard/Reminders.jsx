import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { IconChip } from '../../ui';
import { caseRef, initialsOf } from '../../utils/child';
import { gapMeta, gapTarget } from '../../config/careGaps';
import { cardStyle } from './consoleParts';

const CHIP = {
  danger: ['var(--red-50)', 'var(--red-700)'],
  warning: ['var(--warning-50)', 'var(--warning-700)'],
  info: ['var(--blue-50)', 'var(--blue-700)'],
};
const PREVIEW = 4;

const many = (n, one, more) => `${n} ${n === 1 ? one : more}`;

/* The reminders, one row a child. The server sorts the most urgent first, so a
 * child's first reminder gives the button and the rest are listed under it. */
export default function Reminders({ gaps, role }) {
  const navigate = useNavigate();
  const [all, setAll] = useState(false);
  const byChild = new Map();
  gaps.forEach((g) => byChild.set(g.child_id, [...(byChild.get(g.child_id) || []), g]));
  const children = [...byChild.values()];
  if (!children.length) return null;
  const urgent = children.filter((list) => list.some((g) => g.severity === 'danger')).length;
  const shown = all ? children : children.slice(0, PREVIEW);
  return (
    <div className="racco-glass" style={{ ...cardStyle, border: '1px solid var(--red-200)' }}>
      <div style={{ padding: '11px 14px', display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', background: 'var(--red-50)', borderBottom: '1px solid var(--red-100)' }}>
        <IconChip icon="siren" tone="danger" style={{ background: 'var(--red-100)' }} />
        <div style={{ flex: '1 1 150px', minWidth: 0 }}>
          <h2 id="dash-reminders" tabIndex={-1} style={{ scrollMarginTop: 14, fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: 15, color: 'var(--text-strong)' }}>
            {many(children.length, 'child needs', 'children need')} following up
          </h2>
          <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>
            {many(gaps.length, 'reminder', 'reminders')}
            {urgent > 0 && `, ${many(urgent, 'child needs', 'children need')} a decision today`}. Worked out from dates and what is on file.
          </div>
        </div>
        {children.length > PREVIEW && (
          <button type="button" className="dash-btn racco-btn" onClick={() => setAll((v) => !v)} aria-expanded={all}>
            {all ? 'Show fewer' : `Show all ${children.length}`}
          </button>
        )}
      </div>
      <div className="dash-list">
        {shown.map((list) => {
          const [first, ...rest] = list;
          const meta = gapMeta(first.type, first.severity, role);
          const [bg, fg] = CHIP[meta.tone] || CHIP.info;
          const open = `/report/child/${first.child_id}`;
          return (
            <div key={first.child_id} className="dash-row">
              <span className="dash-avatar" aria-hidden="true">{initialsOf(first.child_name)}</span>
              <div className="dash-main">
                <button type="button" className="dash-name racco-btn" onClick={() => navigate(open)}>
                  {first.child_name} <span className="dash-ref">{caseRef(first.child_id)}</span>
                </button>
                <div className="dash-line">
                  <span className="dash-chip" style={{ background: bg, color: fg }}>{meta.chip}</span>
                  <span>{first.message}</span>
                </div>
                {rest.length > 0 && (
                  <ul className="dash-more" aria-label={`Also for ${first.child_name}`}>
                    {rest.map((g) => {
                      const other = gapMeta(g.type, g.severity, role);
                      return (
                        <li key={g.type} className="dash-line">
                          <span>{g.message}</span>
                          <button type="button" className="dash-link racco-btn" onClick={() => navigate(gapTarget(g, role))}
                                  aria-label={`${other.action}: ${first.child_name}, ${other.chip}`}>
                            {other.action}
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </div>
              <div className="dash-buttons">
                <button type="button" className="dash-btn racco-btn" onClick={() => navigate(gapTarget(first, role))}
                        aria-label={`${meta.action}: ${first.child_name}, ${meta.chip}`}>
                  {meta.action}
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
