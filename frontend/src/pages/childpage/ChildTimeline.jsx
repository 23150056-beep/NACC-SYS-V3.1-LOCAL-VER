import { useState } from 'react';
import { Button, Card, Icon } from '../../ui';
import { clock, shortDate } from '../../utils/time';
import { KINDS } from './timeline';

/* The child's history in one stream (./timeline.js), with a filter by kind. */
export default function ChildTimeline({ items, sessionsFailed, onOpenTab, onView, onOpenSession }) {
  const [only, setOnly] = useState('all');
  const present = KINDS.filter((k) => items.some((x) => x.kind === k.key));
  const active = present.some((k) => k.key === only) ? only : 'all';
  const shown = active === 'all' ? items : items.filter((x) => x.kind === active);
  const chip = (key, label, n) => (
    <button key={key} type="button" className="racco-btn racco-cp-chip" aria-pressed={active === key} onClick={() => setOnly(key)}>
      {label} <span className="racco-cp-chip-n">{n}</span>
    </button>
  );
  return (
    <Card eyebrow="History" title="Timeline" padding="0">
      {sessionsFailed && <p className="racco-cp-track-note" role="status"><Icon name="alert-triangle" size={15} />Sessions could not be loaded, so they are missing here. The calendar has them.</p>}
      {items.length === 0 ? (
        <div style={{ padding: 18, fontSize: 14, color: 'var(--text-muted)' }}>Nothing is dated on this record yet.</div>
      ) : (
        <>
          <div role="group" aria-label="Show in timeline" className="racco-cp-chips-row">
            {chip('all', 'All', items.length)}
            {present.map((k) => chip(k.key, k.label, items.filter((x) => x.kind === k.key).length))}
          </div>
          <ol className="racco-cp-line">
            {shown.map((x) => {
              const k = KINDS.find((y) => y.key === x.kind);
              return (
                <li key={`${x.kind}-${x.id}`} className="racco-cp-event">
                  <span className="racco-cp-event-icon" aria-hidden="true"><Icon name={k.icon} size={15} /></span>
                  <div className="racco-cp-event-main">
                    <div className="racco-cp-event-head">
                      <span className="racco-cp-event-date">{shortDate(x.when)}{x.timed ? `, ${clock(x.when)}` : ''}</span>
                      <span className="racco-cp-event-kind">{k.one}{x.by ? ` · ${x.by}` : ''}</span>
                    </div>
                    <div className="racco-cp-event-title">{x.title}</div>
                    {x.text && <p className="racco-cp-event-text">{x.text}</p>}
                  </div>
                  <Button
                    variant="ghost" size="sm" className="racco-cp-event-go"
                    aria-label={x.file ? `View ${x.title}` : `Open ${k.one.toLowerCase()} of ${shortDate(x.when)} in ${k.tabName || 'the calendar'}`}
                    onClick={() => (x.file ? onView(x.file) : x.kind === 'session' ? onOpenSession(x.id) : onOpenTab(k.tab))}
                  >
                    {x.file ? 'View' : 'Open'}
                  </Button>
                </li>
              );
            })}
          </ol>
        </>
      )}
    </Card>
  );
}
