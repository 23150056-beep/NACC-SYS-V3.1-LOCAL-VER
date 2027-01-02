import { useState } from 'react';
import { Icon, LiveStatus, Select } from '../../ui';

/* The Records list's footer: what is on screen, how many rows a page holds and
 * Previous / Next. It only slices what is shown; search, tiles, Export and the
 * record's Previous/Next child all work on the whole list. */
export default function Pager({ page, pages, size, onSize, onPage, from, to, count, total, children = 'children' }) {
  // Said only after a press, never as the screen opens.
  const [said, setSaid] = useState('');
  const go = (n) => {
    if (n < 1 || n > pages) return;
    setSaid(`Page ${n} of ${pages}`);
    onPage(n);
  };
  // An empty result says "0 of <all>", never "0 of 0 matching".
  const filtered = count > 0 && count < total.tab;
  const span = count === 0 ? '0' : `${from}–${to}`;
  const arrow = (label, icon, n, off) => (
    <button type="button" className="racco-rec-page racco-btn" aria-disabled={off || undefined} onClick={() => go(n)}>
      {icon === 'chevron-left' && <Icon name={icon} size={15} />}
      {label}
      {icon === 'chevron-right' && <Icon name={icon} size={15} />}
    </button>
  );
  return (
    <div className="racco-rec-foot">
      <span className="racco-rec-count">
        Showing <strong>{span}</strong> of {filtered ? <><strong>{count}</strong> matching · {total.all} {children}</> : <><strong>{count || total.all}</strong> {children}</>}
      </span>
      {/* Up to 15 every choice shows everything (a short last page joins the one before). */}
      {count > 15 && (
        <label className="racco-rec-rows">
          Rows
          <span>
            <Select size="sm" aria-label="Rows per page" value={String(size)} onChange={(e) => onSize(e.target.value)}>
              <option value="10">10</option>
              <option value="25">25</option>
              <option value="all">All</option>
            </Select>
          </span>
        </label>
      )}
      {pages > 1 && (
        <nav className="racco-rec-pages" aria-label="Records pages">
          {arrow('Previous', 'chevron-left', page - 1, page <= 1)}
          <span className="racco-rec-count">Page {page} of {pages}</span>
          {arrow('Next', 'chevron-right', page + 1, page >= pages)}
        </nav>
      )}
      <LiveStatus text={said === `Page ${page} of ${pages}` ? said : ''} />
    </div>
  );
}
