import { useId, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button, Icon, Skeleton } from '../../ui';
import { waitingCount } from '../../utils/nowBoard';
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

/* The assistant's side of the conversation: the orb, then what it says. */
export function Msg({ children, thinking = false }) {
  return (
    <div className="as-msg">
      <span aria-hidden="true" className={`as-orb as-orb-sm${thinking ? ' is-thinking' : ''}`}>
        <Icon name="sparkles" size={15} />
      </span>
      <div className="as-msg-body">{children}</div>
    </div>
  );
}

const sentence = (text) => (/[.?!]$/.test(text) ? text : `${text}.`);

function leadSentence(lead) {
  // The requests row is already a sentence; a child's name is not.
  const join = lead.title.endsWith('?') ? ' ' : lead.key === 'assignments' ? '. ' : ': ';
  return `${lead.title}${join}${sentence(lead.detail)}`;
}

// `greetingOnly` is for an account with nothing of its own to act on (the ISA).
export function NowBoard({ name, board, ready, failed, onRetry, onNavigate, runCount = 0, onRun, greetingOnly }) {
  const { lead, rows, more } = board;
  const root = useRef(null);
  const listId = useId();
  const [listShown, setListShown] = useState(false);
  const items = ready && lead ? [lead, ...rows] : [];
  const n = ready ? waitingCount(board) : 0;
  const single = n === 1 && lead?.action;
  return (
    <div className="as-board" ref={root} tabIndex={-1}>
      <Msg>
        <div className="as-bubble">
          <h3 className="as-headline">{greeting()}{name ? `, ${name}` : ''}.</h3>
          {greetingOnly ? (
            <p>Ask me about the agency&apos;s numbers, the schedule or a child.</p>
          ) : (
            <>
              {!ready && !failed && <p>Checking what needs you…</p>}
              {ready && !lead && !failed && <p>Nothing is waiting on you right now.</p>}
              {ready && lead && (
                <p>
                  <strong>{n} {n === 1 ? 'thing needs' : 'things need'} you.</strong>{' '}
                  {n === 1 ? '' : 'First, '}{leadSentence(lead)}
                </p>
              )}
            </>
          )}
          {!greetingOnly && !ready && !failed && (
            <div aria-hidden="true" style={{ marginTop: 8 }}>
              <Skeleton height={12} style={{ marginBottom: 8 }} />
              <Skeleton height={12} width="60%" />
            </div>
          )}
        </div>
        {!greetingOnly && failed && (
          <Failed board={root} onRetry={onRetry} text={ready
            ? 'Could not check again. This is from earlier.'
            : 'Could not load what is waiting.'} />
        )}
        {!greetingOnly && ready && lead && (
          <div className="as-actions">
            {!failed && runCount >= 2 && (
              <button type="button" className="as-go" onClick={onRun}>
                Go through {runCount} children
                <Icon name="arrow-right" size={15} aria-hidden="true" />
              </button>
            )}
            {single ? (
              <Link className="as-go" to={lead.action.to} onClick={onNavigate}
                    aria-label={`${lead.action.label}: ${lead.title}`}>
                {lead.action.label}
              </Link>
            ) : (
              <button type="button" className="as-open" aria-expanded={listShown} aria-controls={listId}
                      onClick={() => setListShown((v) => !v)}>
                {listShown ? 'Hide the list' : 'Show the list'}
              </button>
            )}
          </div>
        )}
        {!greetingOnly && !single && (
          <div id={listId}>
            {listShown && items.length > 0 && (
              <>
                <ul className="as-rows">
                  {items.map((r) => (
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
                {more > 0 && (
                  <p className="as-note">
                    And {more} more. <Link to="/" onClick={onNavigate}>Open the Dashboard</Link>
                  </p>
                )}
              </>
            )}
          </div>
        )}
      </Msg>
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
      <Msg>
        <div className="as-bubble">
          <p>Here is this record at a glance.</p>
        </div>
        <div className="as-card">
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
            <Link className="as-go" to={`/report/child/${childId}?tab=overview`} onClick={onNavigate}>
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
                      <button type="button" className={i === 0 ? 'as-go' : 'as-open'}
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
      </Msg>
    </div>
  );
}
