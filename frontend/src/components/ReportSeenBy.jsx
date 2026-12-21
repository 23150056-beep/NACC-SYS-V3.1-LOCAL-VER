import { roleLabel } from '../ui';
import { exactDate } from '../utils/time';

/* Who else has opened a filed report (the server's `seen_by`, which leaves out
 * the person who filed it). Read receipts are kept by the server when a file
 * or its text is fetched; nothing here records anything. */
export default function ReportSeenBy({ report, style = {} }) {
  const seen = report?.seen_by;
  if (!Array.isArray(seen)) return null;
  const box = { margin: '6px 0 0', fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.5, ...style };
  if (!seen.length) return <p style={box}>Not opened by anyone else yet.</p>;
  return (
    <ul style={{ ...box, listStyle: 'none', padding: 0 }} aria-label="Who has opened this report">
      {seen.map((s) => {
        const role = s.role ? String(roleLabel(s.role)).split(' (')[0] : '';
        return (
          <li key={s.user_id}>
            Seen by {s.name}{role ? ` (${role})` : ''} on {exactDate(s.first_viewed_at)}
          </li>
        );
      })}
    </ul>
  );
}
