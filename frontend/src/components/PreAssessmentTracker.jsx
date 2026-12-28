import { useState } from 'react';
import { Card, Badge, Icon } from '../ui';
import { paProgressLabel, paProgressTone, paProgressDetail, formatStepMoment, formatDuration } from '../utils/preAssessment';

/* The pre-assessment tracker on the child's page: the six steps of the wizard
 * ("Step N of 6", the header's count) in one row. The times sit in a line under
 * the row for the step pointed at or focused, and in full under "Times". The
 * data is Child.pre_assessment_progress from the server, already scoped to what
 * this reader may see. */
const SHORT = { child: 'Child', consent: 'Consent', interview: 'Interview', instruments: 'Instruments', problems: 'Problems', review: 'Review' };
const WORD = { done: 'Done', current: 'Current step', idle: 'Not reached' };

function times(s) {
  return [
    s.started_at && ['Started', formatStepMoment(s.started_at)],
    s.last_edited_at && ['Last edited', formatStepMoment(s.last_edited_at)],
    s.done_at && ['Done', formatStepMoment(s.done_at)],
    s.done_at && s.seconds != null && ['Time spent', formatDuration(s.seconds)],
  ].filter(Boolean);
}
const timesText = (s) => times(s).map(([k, v]) => `${k} ${v}`).join(' · ') || 'No time recorded';

export default function PreAssessmentTracker({ progress, needsConsent = false, isPsych = false }) {
  const state = progress?.state || 'not_started';
  const detail = paProgressDetail(progress);
  const [open, setOpen] = useState(false);
  const [pointed, setPointed] = useState(null);

  const steps = [{ step: 'child', label: 'Child chosen' }, ...(progress?.steps || [])].map((s, i) => {
    const number = i + 1;
    const current = progress?.step_number || 0;
    const kind = state === 'completed' || number < current ? 'done'
      : number === current ? 'current' : 'idle';
    return { ...s, number, kind };
  });
  const shown = steps.find((s) => s.step === pointed)
    || steps.find((s) => s.kind === 'current') || null;
  // Choosing the child has no time of its own.
  const readout = (s) => (s.kind === 'idle' ? 'Not reached' : s.step === 'child' ? 'Done' : timesText(s));

  return (
    <Card eyebrow="Tracker" title="Pre-assessment tracker" padding="0">
      <div className="racco-cp-track-head">
        <Badge tone={paProgressTone(progress)} size="sm" dot style={{ whiteSpace: 'normal', height: 'auto', lineHeight: 1.3 }}>{paProgressLabel(progress)}</Badge>
        {detail && <span className="racco-cp-track-detail">{detail}</span>}
        {state === 'completed' && progress.reassessment && <span className="racco-cp-track-detail">re-assessment</span>}
      </div>
      {needsConsent && (
        <p className="racco-cp-track-note">
          <Icon name="alert-triangle" size={15} />
          {isPsych ? 'No signed consent on file. Record it in the pre-assessment.' : 'No signed consent on file. Ask the psychologist to record it.'}
        </p>
      )}
      {state === 'not_started' ? (
        <div style={{ padding: '14px 15px', fontSize: 14, color: 'var(--text-muted)' }}>No pre-assessment started yet.</div>
      ) : (
        <div style={{ padding: '12px 10px 10px' }}>
          <ol className="racco-cp-steps">
            {steps.map((s) => (
              <li key={s.step} data-kind={s.kind}>
                <button
                  type="button" className="racco-btn racco-cp-step"
                  aria-current={s.kind === 'current' ? 'step' : undefined}
                  // Starts with what the button shows, for voice control.
                  aria-label={`${s.kind === 'done' ? '' : `${s.number} `}${SHORT[s.step]}, step ${s.number} of 6: ${WORD[s.kind]}${s.kind === 'idle' || s.step === 'child' ? '' : `. ${timesText(s)}`}`}
                  onMouseEnter={() => setPointed(s.step)} onMouseLeave={() => setPointed(null)}
                  onFocus={() => setPointed(s.step)} onBlur={() => setPointed(null)}
                >
                  <span className="racco-cp-dot" aria-hidden="true">{s.kind === 'done' ? <Icon name="check" size={13} /> : s.number}</span>
                  <span className="racco-cp-steplabel" aria-hidden="true">{SHORT[s.step]}</span>
                </button>
              </li>
            ))}
          </ol>
          {shown && (
            <div className="racco-cp-readout" aria-hidden="true">
              <strong>{shown.label}</strong> · {readout(shown)}
            </div>
          )}
          <button type="button" className="racco-btn racco-cp-toggle" aria-expanded={open} aria-controls="cp-pa-times" onClick={() => setOpen((v) => !v)}>
            <Icon name="chevron-down" size={16} style={{ transform: open ? 'rotate(180deg)' : 'none' }} />
            Times
          </button>
          {open && (
            <dl id="cp-pa-times" className="racco-cp-times">
              {steps.slice(1).map((s) => (
                <div key={s.step} className="racco-cp-row">
                  <dt className="racco-cp-label">{s.number}. {s.label}</dt>
                  <dd className="racco-cp-value" style={{ margin: 0 }}>{readout(s)}</dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      )}
    </Card>
  );
}
