import { useEffect, useRef } from 'react';
import { Icon } from '../../ui';

/* Previous / Next through the list the child was opened from. Nothing at all
 * when the child is not in that list. */
let pressed = ''; // the button to give the keyboard back to after the next child loads

// `settled` is false while the child is still loading: the bar is drawn again
// when it arrives, and the keyboard has to come back a second time.
export default function ChildPager({ ids, id, onGo, settled }) {
  const i = ids.indexOf(id);
  const prev = useRef(null);
  const next = useRef(null);
  useEffect(() => {
    if (!pressed) return;
    if (document.activeElement === document.body) {
      const el = pressed === 'prev' ? prev.current : next.current;
      (el && !el.disabled ? el : prev.current?.disabled ? next.current : prev.current)?.focus({ preventScroll: true });
    }
    if (settled) pressed = '';
  }, [id, settled]);
  if (i < 0 || ids.length < 2) return null;
  const go = (dir) => { pressed = dir < 0 ? 'prev' : 'next'; onGo(ids[i + dir]); };
  return (
    <nav className="racco-cp-pager" aria-label="Previous and next child">
      <button ref={prev} type="button" className="racco-btn racco-cp-back" disabled={i === 0} onClick={() => go(-1)} aria-label="Previous child">
        <Icon name="chevron-left" size={16} /><span className="racco-cp-pager-word">Previous</span>
      </button>
      <span className="racco-cp-pager-count">{i + 1} of {ids.length}</span>
      <button ref={next} type="button" className="racco-btn racco-cp-back" disabled={i === ids.length - 1} onClick={() => go(1)} aria-label="Next child">
        <span className="racco-cp-pager-word">Next</span><Icon name="chevron-right" size={16} />
      </button>
    </nav>
  );
}
