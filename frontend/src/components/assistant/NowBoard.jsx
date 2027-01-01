import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Button, Icon, Skeleton } from '../../ui';
import { gapButton, gapMeta, gapTarget } from '../../config/careGaps';
import { waitsOnOther } from '../../utils/childRun';
import { needWords, waitingCount } from '../../utils/nowBoard';
import { agencyParts, clock, exactDate } from '../../utils/time';

/* What the panel shows before anything is asked: the opening, the list behind
 * its one button, the record that is open and the how-to topics. Plain figures
 * and links - no model, so all of it works when the assistant is switched
 * off. */

const CAP = 5;

function greeting() {
  const h = agencyParts(new Date()).hour;
  if (h < 12) return 'Good morning';
  if (h < 18) return 'Good afternoon';
  return 'Good evening';
}

/* The button may leave the screen when the answer lands, so focus moves to the
 * view first. */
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

const failedText = (ready) => (ready ? 'Could not check again. This is from earlier.' : 'Could not load what is waiting.');

export function Home({
  name, board, ready, failed, more, onRetry, onList, listButton, onNavigate, children,
}) {
  const root = useRef(null);
  const n = ready ? waitingCount(board) : 0;
  let main = null;
  if (!ready && !failed) {
    main = <div className="as-big-wait"><Skeleton height={60} /><span className="racco-sr-only">Checking what needs you</span></div>;
  } else if (ready && n > 0) {
    main = (
      <button ref={listButton} type="button" className="as-big" onClick={onList}>
        <span>{needWords(board)}</span>
        <Icon name="arrow-right" size={18} aria-hidden="true" />
      </button>
    );
  } else if (ready && !failed) {
    main = more ? (
      <button ref={listButton} type="button" className="as-quiet as-quiet-btn" onClick={onList}>
        Nothing is waiting on you
      </button>
    ) : <p className="as-quiet">Nothing is waiting on you</p>;
  }
  return (
    <div className="as-home" ref={root} tabIndex={-1}>
      <span aria-hidden="true" className="as-orb"><Icon name="sparkles" size={28} /></span>
      <h3>{greeting()}{name ? `, ${name}` : ''}</h3>
      {failed && <Failed board={root} onRetry={onRetry} text={failedText(ready)} />}
      {main}
      {ready && board.next && (
        <p className="as-next">
          <Link to={board.next.to} onClick={onNavigate}>Next: {board.next.title}</Link>
        </p>
      )}
      {children}
    </div>
  );
}

function Action({ action, title, onNavigate, onRun }) {
  const label = `${action.label}: ${title}`;
  if (action.run) {
    return <button type="button" className="as-open" aria-label={label} onClick={onRun}>{action.label}</button>;
  }
  return <Link className="as-open" to={action.to} onClick={onNavigate} aria-label={label}>{action.label}</Link>;
}

function Rows({ rows, cap = CAP, onNavigate, onRun }) {
  const [all, setAll] = useState(false);
  const list = useRef(null);
  useEffect(() => {
    // The pressed button is gone; focus goes to the first row it revealed.
    if (all) list.current?.children[cap]?.querySelector('a, button')?.focus();
  }, [all, cap]);
  const shown = all ? rows : rows.slice(0, cap);
  return (
    <>
      <ul className="as-rows" ref={list}>
        {shown.map((r) => (
          <li key={r.key} className="as-row" data-tone={r.tone}>
            <div className="as-row-text">
              <strong>{r.title}</strong>
              <span>{r.detail}</span>
            </div>
            <div className="as-actions">
              {r.actions.map((a) => (
                <Action key={a.label} action={a} title={r.title} onNavigate={onNavigate} onRun={onRun} />
              ))}
            </div>
          </li>
        ))}
      </ul>
      {rows.length > shown.length && (
        <button type="button" className="as-more-rows" onClick={() => setAll(true)}>
          Show {rows.length - shown.length} more
        </button>
      )}
    </>
  );
}

function Folded({ title, children }) {
  const [shown, setShown] = useState(false);
  return (
    <section>
      <button type="button" className="as-fold" aria-expanded={shown} onClick={() => setShown((v) => !v)}>
        <Icon name={shown ? 'chevron-up' : 'chevron-down'} size={16} aria-hidden="true" />
        {title}
      </button>
      {shown && children}
    </section>
  );
}

function Back({ onClick, label = 'Back' }) {
  return (
    <button type="button" className="as-back" onClick={onClick}>
      <Icon name="chevron-left" size={16} aria-hidden="true" />
      {label}
    </button>
  );
}

function Workload({ rows, onNavigate }) {
  return (
    <>
      <ul className="as-rows">
        {rows.map((r) => (
          <li key={r.id} className="as-row">
            <div className="as-row-text"><strong>{r.name}</strong></div>
            <span className="as-num">{r.active}</span>
          </li>
        ))}
      </ul>
      <div className="as-actions">
        <Link className="as-open" to="/?do=transfer" onClick={onNavigate}>Transfer records</Link>
        <Link className="as-open" to="/?do=caseload" onClick={onNavigate}>Move a psychologist&apos;s children</Link>
      </div>
    </>
  );
}

export function ListView({
  board, ready, failed, onRetry, onBack, onNavigate, onRun, runCount, headingRef, workload, capped,
}) {
  const root = useRef(null);
  const n = waitingCount(board);
  const infoCount = board.info.length;
  return (
    <div className="as-view" ref={root} tabIndex={-1}>
      <Back onClick={onBack} />
      <h3 ref={headingRef} tabIndex={-1} className="as-title">
        {!ready ? 'What needs you' : n ? needWords(board) : 'Nothing is waiting on you'}
      </h3>
      {failed && <Failed board={root} onRetry={onRetry} text={failedText(ready)} />}
      {ready && (
        <>
          {!failed && runCount >= 2 && (
            <button type="button" className="as-go" onClick={onRun}>
              {runCount === n ? 'Go one by one' : `Go through ${runCount} one by one`}
              <Icon name="arrow-right" size={15} aria-hidden="true" />
            </button>
          )}
          <Rows rows={board.items} cap={capped ? CAP : Infinity} onNavigate={onNavigate} onRun={onRun} />
          {board.later.map((g) => (g.heading.startsWith('Waiting') ? (
            <Folded key={g.heading} title={`${g.heading} (${g.rows.length})`}>
              <Rows rows={g.rows} onNavigate={onNavigate} onRun={onRun} />
            </Folded>
          ) : (
            <section key={g.heading} className="as-group">
              <h4>{g.heading}</h4>
              <Rows rows={g.rows} onNavigate={onNavigate} onRun={onRun} />
            </section>
          )))}
          {infoCount > 0 && (
            <Folded title={`Good to know (${infoCount})`}>
              <Rows rows={board.info} cap={Infinity} onNavigate={onNavigate} onRun={onRun} />
            </Folded>
          )}
          {workload?.length > 0 && (
            <Folded title="Active records per social worker">
              <Workload rows={workload} onNavigate={onNavigate} />
            </Folded>
          )}
        </>
      )}
    </div>
  );
}

export function HowtoList({ groups, onPick, onBack, headingRef }) {
  return (
    <div className="as-view">
      <Back onClick={onBack} />
      <h3 ref={headingRef} tabIndex={-1} className="as-title">How do I…?</h3>
      {groups.map((g) => (
        <section key={g.group} className="as-group">
          <h4>{g.group}</h4>
          <ul className="as-topics">
            {g.topics.map((t) => (
              <li key={t.id}><button type="button" onClick={() => onPick(t)}>{t.title}</button></li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

// A social worker's next step, said by where it goes.
const stepButton = (link) => {
  if (link.startsWith('/report/child/')) return 'Open record';
  if (link.includes('upload=1')) return 'Upload referral';
  if (link.includes('book=1')) return 'Book';
  return link.includes('edit=') ? 'Edit record' : 'Open';
};

// What is left for the open record: the server's next steps first, then the
// care gaps a step does not already say.
function stepsOf(facts, childId, role) {
  const waiting = facts.unreviewed_self_reports || 0;
  const steps = (facts.next_steps || []).map((s) => ({
    key: s.key, text: s.text, link: s.link, label: s.link && stepButton(s.link),
    waits: s.key === 'consent' && waitsOnOther('no_signed_consent', role),
  }));
  const gaps = (facts.care_gaps || []).map((g) => {
    const gap = { ...g, child_id: childId };
    return {
      key: g.type, text: g.message, link: gapTarget(gap, role),
      label: gapButton(gapMeta(g.type, g.severity, role), g.type, role),
      waits: waitsOnOther(g.type, role),
    };
  });
  const words = waiting && !facts.next_steps && !(facts.care_gaps || []).some((g) => g.type === 'self_report_concern')
    ? [{
      key: 'words', text: `${waiting} self-report ${waiting === 1 ? 'answer' : 'answers'} to read`,
      link: `/report/child/${childId}?tab=overview`, label: 'Read',
    }] : [];
  return [...steps, ...words, ...gaps];
}

const ago = (days) => (days === 0 ? 'today' : days === 1 ? '1 day ago' : `${days} days ago`);

// The record that is open. `facts` is GET /assistant/brief/child/:id/facts/.
export function RecordView({ name, facts, failed, onRetry, onGo, onBack, childId, role, children }) {
  const next = facts?.next_session;
  const last = facts?.last_session;
  const waiting = facts?.unreviewed_self_reports || 0;
  const every = facts ? stepsOf(facts, childId, role) : [];
  // What only the psychologist can do goes last and is never the blue button.
  const steps = every.filter((s) => !s.waits);
  const theirs = every.filter((s) => s.waits);
  const [all, setAll] = useState(false);
  const list = useRef(null);
  useEffect(() => { setAll(false); }, [childId]);
  useEffect(() => { if (all) list.current?.children[1]?.querySelector('button')?.focus(); }, [all]);
  const root = useRef(null);
  return (
    <div className="as-view" ref={root} tabIndex={-1}>
      <Back onClick={onBack} label="Back to my day" />
      <h3 className="as-title">{name}</h3>
      {facts && (
        <ul className="as-facts">
          <li>Next session: {next ? `${exactDate(next.start)}, ${next.purpose}` : 'none booked'}</li>
          <li>Last session: {last ? `${ago(last.days_ago)}, ${clock(last.start)}, ${last.purpose}` : 'none held yet'}</li>
          <li>Self-reports to read: {waiting || 'none'}</li>
        </ul>
      )}
      {failed && <Failed board={root} onRetry={onRetry} text="The facts could not be loaded." />}
      {!facts && !failed && (
        <div aria-hidden="true">
          <Skeleton height={12} style={{ marginBottom: 8 }} />
          <Skeleton height={12} width="70%" />
        </div>
      )}
      {facts && steps.length === 0 && <p className="as-quiet">Nothing waiting on you for this child.</p>}
      {steps.length > 0 && (
        <ol className="as-steps" ref={list}>
          {(all ? steps : steps.slice(0, 1)).map((s, i) => (
            <li key={s.key} data-first={i === 0 || undefined}>
              <span>{s.text}</span>
              {s.link && (
                <button type="button" className={i === 0 ? 'as-go' : 'as-open'}
                        aria-label={`${s.label}: ${s.text}`} onClick={() => onGo(s.link)}>
                  {s.label}
                </button>
              )}
            </li>
          ))}
        </ol>
      )}
      {!all && steps.length > 1 && (
        <button type="button" className="as-more-rows" onClick={() => setAll(true)}>
          Show {steps.length - 1} more
        </button>
      )}
      {theirs.length > 0 && (
        <section className="as-group">
          <h4>Waiting on the psychologist</h4>
          <ul className="as-steps">
            {theirs.map((s) => (
              <li key={s.key}>
                <span>{s.text}</span>
                {s.link && (
                  <button type="button" className="as-open" aria-label={`${s.label}: ${s.text}`}
                          onClick={() => onGo(s.link)}>
                    {s.label}
                  </button>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {children}
    </div>
  );
}
