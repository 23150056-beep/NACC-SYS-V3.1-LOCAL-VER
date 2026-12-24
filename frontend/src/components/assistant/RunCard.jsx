import { useState } from 'react';
import { Link } from 'react-router-dom';
import { gapButton, gapMeta, gapTarget } from '../../config/careGaps';
import { Icon, Skeleton } from '../../ui';

/* One child at a time: that child's tasks, with links to where each is done.
 * A task is ticked only because the latest figures no longer list it, and who
 * did it is not claimed. */

function Task({ task, name, role, onNavigate }) {
  const meta = gapMeta(task.type, task.gap?.severity, role);
  if (task.done) {
    return (
      <li className="as-task" data-done="true">
        <span><Icon name="check" size={14} aria-hidden="true" /> {meta.chip}</span>
        <span className="as-sub">No longer waiting</span>
      </li>
    );
  }
  const label = gapButton(meta, task.type, role);
  return (
    <li className="as-task">
      <span>{task.gap.message}</span>
      {task.waiting
        ? <span className="as-sub">Waiting on the psychologist</span>
        : (
          <Link className="as-open" to={gapTarget(task.gap, role)} onClick={onNavigate}
                aria-label={`${label}: ${name}`}>
            {label}
          </Link>
        )}
    </li>
  );
}

export function RunCard({ run, headingRef, failed, onCheck, onMove, onEnd, onNavigate }) {
  const [checking, setChecking] = useState(false);
  const check = () => {
    if (checking) return;
    setChecking(true);
    Promise.resolve(onCheck()).finally(() => setChecking(false));
  };
  const checkButton = (
    <button type="button" className="as-open" onClick={check} aria-disabled={checking || undefined}>
      {checking ? 'Checking…' : 'Check again'}
    </button>
  );
  const name = run.name || 'This child';
  const cleared = run.passed ? ` · ${run.passed} cleared already` : '';
  const s = run.summary;

  return (
    <section className="as-run" aria-label="One child at a time">
      {failed && (
        <p className="as-problem" role="alert">
          {run.loaded ? 'Could not check again. This is from earlier.' : 'Could not load what is waiting.'}
        </p>
      )}
      {run.atEnd ? (
        <div className="as-card">
          <h3 ref={headingRef} tabIndex={-1} className="as-run-name">That was the last one</h3>
          {s ? (
            <p>
              {s.clear} of {s.total} {s.clear === 1 ? 'has' : 'have'} nothing left for you.
              {s.skipped > 0 && ` You skipped ${s.skipped}.`}
              {s.waiting > 0 && ` ${s.waiting} still ${s.waiting === 1 ? 'has' : 'have'} something waiting.`}
              {cleared && ` ${run.passed} ${run.passed === 1 ? 'was' : 'were'} cleared already.`}
            </p>
          ) : <Skeleton height={12} />}
          <div className="as-run-buttons">
            {s?.waiting > 0 && (
              <button type="button" className="as-amber" onClick={() => onMove('again')}>Go through the rest</button>
            )}
            <button type="button" className="as-open" onClick={onEnd}>Done</button>
            {checkButton}
          </div>
        </div>
      ) : (
        <div className="as-card">
          <p className="as-run-count">{run.position} of {run.total}{cleared}</p>
          <h3 ref={headingRef} tabIndex={-1} className="as-run-name">
            {run.name
              ? <Link to={`/report/child/${run.id}`} onClick={onNavigate}>{run.name}</Link>
              : name}
          </h3>
          {!run.loaded && (
            <div aria-hidden="true">
              <Skeleton height={12} style={{ marginBottom: 8 }} />
              <Skeleton height={12} width="70%" />
            </div>
          )}
          <ul>
            {run.tasks.map((t) => (
              <Task key={t.type} task={t} name={name} role={run.role} onNavigate={onNavigate} />
            ))}
          </ul>
          {run.loaded && run.open === 0 && <p className="as-run-clear">Nothing waiting for {run.name || 'this child'} now.</p>}
          <div className="as-run-buttons">
            <button type="button" className={run.loaded && run.open === 0 ? 'as-amber' : 'as-open'}
                    onClick={() => onMove('next')}>
              {run.loaded && run.open === 0 ? 'Next child' : 'Skip'}
            </button>
            {run.canBack && (
              <button type="button" className="as-open" onClick={() => onMove('previous')}>Back</button>
            )}
            {checkButton}
            <button type="button" className="as-open" onClick={onEnd}>End</button>
          </div>
        </div>
      )}
    </section>
  );
}
