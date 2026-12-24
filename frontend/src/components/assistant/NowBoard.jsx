import { useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button, Skeleton } from '../../ui';
import { agencyParts, clock, exactDate } from '../../utils/time';

/* What the panel opens on: what is waiting on this person, or the record that
 * is open. Plain figures and links - no model, so it works when the assistant
 * is switched off. */

function greeting() {
  const h = agencyParts(new Date()).hour;
  if (h < 12) return 'Good morning';
  if (h < 18) return 'Good afternoon';
  return 'Good evening';
}

/* The button may leave the screen when the answer lands, so focus moves to the
 * board first. */
function Failed({ text, onRetry, board }) {
  const [checking, setChecking] = useState(false);
  const retry = () => {
    if (checking) return;
    board.current?.focus();
    setChecking(true);
    Promise.resolve(onRetry()).finally(() => setChecking(false));
  };
  return (
    <div className="as-error" role="alert">
      <span>{checking ? 'Checking…' : text}</span>
      <Button size="sm" variant="secondary" onClick={retry} aria-disabled={checking || undefined}>
        Try again
      </Button>
    </div>
  );
}

// `greetingOnly` is for an account with nothing of its own to act on (the ISA).
export function NowBoard({ name, board, ready, failed, onRetry, onNavigate, runCount = 0, onRun, greetingOnly }) {
  const { lead, rows, more } = board;
  const root = useRef(null);
  return (
    <div className="as-board" ref={root} tabIndex={-1}>
      <h3 className="as-headline">{greeting()}{name ? `, ${name}` : ''}</h3>
      {!greetingOnly && failed && (
        <Failed board={root} onRetry={onRetry} text={ready
          ? 'Could not check again. This is from earlier.'
          : 'Could not load what is waiting.'} />
      )}
      {!greetingOnly && !ready && !failed && (
        <div className="as-card" aria-hidden="true">
          <Skeleton height={16} width="60%" style={{ marginBottom: 10 }} />
          <Skeleton height={12} style={{ marginBottom: 8 }} />
          <Skeleton height={34} />
        </div>
      )}
      {!greetingOnly && ready && !lead && !failed && (
        <div className="as-lead"><p className="as-lead-title">Nothing waiting on you right now.</p></div>
      )}
      {ready && lead && (
        <div className="as-lead">
          <p className="as-lead-title">{lead.title}</p>
          <p className="as-lead-detail">{lead.detail}</p>
          {lead.action && (
            <Link className="as-amber" to={lead.action.to} onClick={onNavigate}
                  aria-label={`${lead.action.label}: ${lead.title}`}>
              {lead.action.label}
            </Link>
          )}
        </div>
      )}
      {ready && rows.length > 0 && (
        <ul className="as-rows">
          {rows.map((r) => (
            <li key={r.key} className="as-row" data-tone={r.tone}>
              <div className="as-row-text">
                <strong>{r.title}</strong>
                <span>{r.detail}</span>
              </div>
              {r.action && (
                <Link className="as-open" to={r.action.to} onClick={onNavigate}
                      aria-label={`${r.action.label}: ${r.title}`}>
                  {r.action.label}
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}
      {ready && more > 0 && (
        <p className="as-note">
          And {more} more. <Link to="/" onClick={onNavigate}>Open the Dashboard</Link>
        </p>
      )}
      {ready && !failed && runCount >= 2 && (
        <button type="button" className="as-open as-run-start" onClick={onRun}>
          Go through {runCount} children one at a time
        </button>
      )}
    </div>
  );
}

const Fact = ({ label, children }) => (
  <div className="as-fact"><dt>{label}</dt><dd>{children}</dd></div>
);

// A social worker's next step, said by where it goes.
const stepButton = (link) => {
  if (link.startsWith('/report/child/')) return 'Open record';
  if (link.includes('upload=1')) return 'Upload referral';
  if (link.includes('book=1')) return 'Book';
  return link.includes('edit=') ? 'Edit record' : 'Open';
};

// The record that is open. `facts` is GET /assistant/brief/child/:id/facts/.
export function RecordBoard({ name, facts, failed, onRetry, onGo, onNavigate, childId }) {
  const next = facts?.next_session;
  const last = facts?.last_session;
  const waiting = facts?.unreviewed_self_reports || 0;
  const gaps = (facts?.care_gaps || []).slice(0, 3);
  const steps = facts?.next_steps;
  const root = useRef(null);
  return (
    <div className="as-board" ref={root} tabIndex={-1}>
      <div className="as-lead">
        <h3 className="as-lead-title">{name}</h3>
        {facts && (
          <dl className="as-facts">
            <Fact label="Next session">
              {next ? `${exactDate(next.start)} · ${next.purpose}` : 'None booked'}
            </Fact>
            <Fact label="Last session">
              {last
                ? `${last.days_ago === 0 ? 'Today' : last.days_ago === 1 ? '1 day ago' : `${last.days_ago} days ago`}, ${clock(last.start)} · ${last.purpose}`
                : 'None held yet'}
            </Fact>
            <Fact label="Self-reports to read">{waiting > 0 ? waiting : 'None'}</Fact>
          </dl>
        )}
        {waiting > 0 && !steps && (
          <Link className="as-amber" to={`/report/child/${childId}?tab=overview`} onClick={onNavigate}>
            Read the {waiting === 1 ? 'answer' : `${waiting} answers`}
          </Link>
        )}
      </div>
      {failed && <Failed board={root} onRetry={onRetry} text="The facts could not be loaded." />}
      {!facts && !failed && (
        <div className="as-card" aria-hidden="true">
          <Skeleton height={12} style={{ marginBottom: 8 }} />
          <Skeleton height={12} style={{ marginBottom: 8 }} />
          <Skeleton height={12} width="70%" />
        </div>
      )}
      {gaps.length > 0 && (
        <div className="as-card">
          <h4 className="as-card-title">To sort out</h4>
          <ul className="as-plain">
            {gaps.map((g) => <li key={g.type}>{g.message}</li>)}
          </ul>
        </div>
      )}
      {steps && (
        <div className="as-card">
          <h4 className="as-card-title">What to do next</h4>
          {steps.length === 0 ? (
            <p>Nothing waiting on you for this child.</p>
          ) : (
            <ol className="as-steps">
              {steps.map((s, i) => (
                <li key={s.key}>
                  <span>{s.text}</span>
                  {s.link && (
                    <button type="button" className={i === 0 ? 'as-amber' : 'as-open'}
                            aria-label={`${stepButton(s.link)}: ${s.text}`} onClick={() => onGo(s.link)}>
                      {stepButton(s.link)}
                    </button>
                  )}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}
