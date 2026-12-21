import { useState } from 'react';
import { Button, Icon } from '../ui';
import { referrerLine } from '../config/referral';
import { shortDate } from '../utils/time';
import ReferralDocumentButtons from './ReferralDocumentButtons';

/* The case referrals of one child, newest first (the API's order): the
 * CURRENT one in full, with Replace, and every older one folded under a closed
 * "Earlier referrals (N)" with no Replace on them - replacing an old one would
 * only put an out-of-date document back in the way. One list for every screen
 * that shows referrals (the record window, the child's page, Results &
 * Reports), so they cannot disagree about what "current" means.
 *
 *   referrals     rows from /case-referrals/ (kind "file" | "typed")
 *   onOpen(row)   open or download a file row; omit to show no file button
 *   onReplace(row) the current row's Replace; omit where the viewer cannot
 *   renderActions(row) buttons beside a row's Replace (Report.jsx's Download)
 *   renderExtra(row) anything under a row (the child page's summary controls)
 */
const CARD = { display: 'flex', alignItems: 'center', gap: '8px 12px', flexWrap: 'wrap', padding: '10px 13px',
  borderRadius: 'var(--radius-lg)', border: '1px solid var(--border)', background: 'var(--ink-50)' };

function Card({ row, current, onOpen, onReplace, replaceBusy, renderExtra, renderActions }) {
  const typed = row.kind === 'typed';
  const details = referrerLine(row);
  const referred = row.referred_on ? `Referred ${shortDate(row.referred_on)}` : '';
  const entered = [row.uploaded_by_name ? `${typed ? 'Entered' : 'Filed'} by ${row.uploaded_by_name}` : '',
    shortDate(row.created_at)].filter(Boolean).join(' · ');
  return (
    <div style={CARD} data-referral-kind={row.kind}>
      <Icon name={typed ? 'user' : 'folder-heart'} size={17} style={{ color: current ? 'var(--success-600)' : 'var(--text-muted)', flex: 'none' }} />
      <div style={{ flex: '1 1 220px', minWidth: 0 }}>
        {typed ? (
          <div style={{ fontWeight: 700, fontSize: 14, color: 'var(--text-strong)', overflowWrap: 'anywhere' }}>
            {[details, referred].filter(Boolean).join(' · ')}
          </div>
        ) : (
          <>
            {onOpen ? (
              <button type="button" onClick={() => onOpen(row)} title="Open this file" className="racco-btn"
                style={{ all: 'unset', cursor: 'pointer', fontFamily: 'var(--font-sans)', fontSize: 14, fontWeight: 700,
                  color: 'var(--text-link)', textDecoration: 'underline', maxWidth: '100%', overflow: 'hidden',
                  textOverflow: 'ellipsis', whiteSpace: 'nowrap', display: 'block' }}>
                {row.original_filename || 'Case referral'}
              </button>
            ) : (
              <div style={{ fontWeight: 700, fontSize: 14, color: 'var(--text-strong)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {row.original_filename || 'Case referral'}
              </div>
            )}
            {(details || referred) && (
              <div className="racco-cd-small" style={{ marginTop: 2 }}>{[details, referred].filter(Boolean).join(' · ')}</div>
            )}
          </>
        )}
        <div className="racco-cd-small" style={{ fontSize: 12, color: 'var(--text-muted)' }}>{entered}</div>
        {renderExtra?.(row)}
      </div>
      {row.referrer_name && <ReferralDocumentButtons row={row} />}
      {renderActions?.(row)}
      {current && onReplace && (
        <Button variant="ghost" size="sm" aria-disabled={replaceBusy || undefined}
                onClick={() => { if (!replaceBusy) onReplace(row); }}
                iconLeft={<Icon name="refresh-cw" size={14} />}>
          Replace
        </Button>
      )}
    </div>
  );
}

export default function CaseReferralList({ referrals = [], onOpen, onReplace, replaceBusy = false, renderExtra, renderActions, compact = false }) {
  const [open, setOpen] = useState(false);
  if (!referrals.length) return null;
  const [current, ...earlier] = referrals;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: compact ? 6 : 8, minWidth: 0 }}>
      <Card row={current} current onOpen={onOpen} onReplace={onReplace} replaceBusy={replaceBusy} renderExtra={renderExtra} renderActions={renderActions} />
      {earlier.length > 0 && (
        <details open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
          <summary style={{ cursor: 'pointer', fontSize: 13, fontWeight: 700, color: 'var(--text-link)', padding: '2px 0' }}>
            Earlier referrals ({earlier.length})
          </summary>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 6 }}>
            {earlier.map((r) => <Card key={r.id} row={r} onOpen={onOpen} renderExtra={renderExtra} renderActions={renderActions} />)}
          </div>
        </details>
      )}
    </div>
  );
}
