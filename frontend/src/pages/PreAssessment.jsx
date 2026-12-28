import { createPortal } from 'react-dom';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../api/client';
import { useToast } from '../context/ToastContext';
import { useConfirm, useNotice } from '../context/ConfirmContext';
import { useAuth } from '../context/AuthContext';
import { caseRef } from '../utils/child';
import { Card, Button, Badge, Input, Select, FormField, FileUpload, Alert, EmptyState, Avatar, Icon, iconBtn, hoverLift, PAGE } from '../ui';
import { PA_STATUSES, PA_STATUS_TONES, PA_ROW_COMPLETED, PA_STATUS_IN_PROGRESS, PA_STATUS_COMPLETED } from '../config/caseData';
import { loadAll } from '../utils/load';
import { useChildren } from '../context/ChildrenContext';
import { printBlankForm } from '../utils/printForm';
import InstrumentFormDrawer, { EMPTY_INSTRUMENT } from '../components/InstrumentFormDrawer';
import PdfFrame from '../components/PdfFrame';
import TemplateUpload from '../components/TemplateUpload';
import UploadDrawer from '../components/UploadDrawer';
import { shortDate } from '../utils/time';
import { pdfObjectUrl } from '../utils/pdf';
import { useSingleFlight } from '../utils/singleFlight';
import { useTerminateCase } from '../components/TerminateCase';
import './preassessment.css';
import { stepKeyFor, stepIndexFor, paIsOpen, paNotFinished, PA_DONE_INDEX, PA_STEPS, stepSummary, stepRailLine, stepEntry, formatDuration, shortMoment, formatStepMoment } from '../utils/preAssessment';

const STEPS = ['Child', 'Consent', 'Interview', 'Instruments', 'Problems', 'Review'];

const textarea = { width: '100%', resize: 'vertical', padding: '11px 13px', borderRadius: 'var(--radius-md)', border: '1px solid var(--border-strong)', fontFamily: 'var(--font-sans)', fontSize: 14, lineHeight: 1.55 };

function FormBody({ body }) {
  if (!body) return null;
  return (
    <div className="racco-scroll" style={{ maxHeight: 260, overflowY: 'auto', border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: '14px 16px', background: 'var(--ink-50)', marginBottom: 14 }}>
      {body.split('\n').map((line, i) => {
        const s = line.trim();
        if (!s) return null;
        if (s.startsWith('## ')) return <div key={i} style={{ fontWeight: 800, fontSize: 12.5, color: 'var(--text-strong)', margin: '12px 0 4px', letterSpacing: '0.02em' }}>{s.slice(3)}</div>;
        return <p key={i} style={{ fontSize: 12.5, color: 'var(--text-muted)', margin: '0 0 8px', lineHeight: 1.6 }}>{s}</p>;
      })}
    </div>
  );
}

// A step already behind the person whose times were never recorded (older
// records) says so, rather than "Not started" under a green tick.
const NO_TIME = 'Done, no time recorded';
const hasTime = (e) => !!(e && (e.done_at || e.last_edited_at || e.started_at));

// Time-on-step line for the Review timeline: stepSummary without "Today, ".
const timelineLine = (e, passed = false) => {
  if (!hasTime(e)) return passed ? NO_TIME : 'Not started';
  const m = (iso) => formatStepMoment(iso).replace(/^Today, /, '');
  if (e.done_at) return `Done ${m(e.done_at)}${e.seconds != null ? ` · ${formatDuration(e.seconds)}` : ''}`;
  if (e.last_edited_at) return `Edited ${m(e.last_edited_at)}`;
  if (e.started_at) return `Started ${m(e.started_at)}`;
  return 'Not started';
};

export default function PreAssessment() {
  const toast = useToast();
  const confirm = useConfirm();
  const notice = useNotice();
  const [once, savingInstrument] = useSingleFlight();
  const [onceFinish, finishing] = useSingleFlight(); // Mark as completed / save and quit
  const navigate = useNavigate();
  const { user } = useAuth();
  const [step, setStep] = useState(0);
  const [maxStep, setMaxStep] = useState(0);
  const { children: allChildren, revalidate: revalidateChildren, refresh: refreshChildren } = useChildren();
  const children = useMemo(() => allChildren.filter((c) => c.status === 'active'), [allChildren]);
  const [statusFilter, setStatusFilter] = useState('all'); // pipeline-status chip
  const [child, setChild] = useState(null);
  const [pa, setPaState] = useState(null); // the in-progress PreAssessment
  // The latest pa, readable in the same tick as setPa (advanceTo runs right
  // after a patch, before a re-render would hand it the new id).
  const paRef = useRef(null);
  const setPa = (data) => { paRef.current = data; setPaState(data); };
  const [consents, setConsents] = useState([]);
  const [consentTemplates, setConsentTemplates] = useState([]);
  const [interviewTemplates, setInterviewTemplates] = useState([]);
  const [instruments, setInstruments] = useState([]);
  const [selectedInstruments, setSelectedInstruments] = useState([]);
  const [problems, setProblems] = useState([]);
  const [notes, setNotes] = useState('');
  const [error, setError] = useState('');
  const [instForm, setInstForm] = useState(null); // instrument add/edit drawer
  const [instError, setInstError] = useState('');

  useEffect(() => {
    loadAll(toast, [
      () => revalidateChildren(),
      // One request, split here: the rows already carry form_type, so asking
      // the server twice for the same table was a round trip spent on a
      // filter the payload answers.
      () => api.get('/form-templates/').then((r) => {
        setConsentTemplates(r.data.filter((t) => t.form_type === 'consent'));
        setInterviewTemplates(r.data.filter((t) => t.form_type === 'clinical_interview'));
      }),
      () => api.get('/instruments/').then((r) => setInstruments(r.data)),
    ], 'Could not load the pre-assessment workspace. Check your connection and refresh.');
  }, [toast, revalidateChildren]);

  // Remember where the psychologist is, so the child's page and Monitoring
  // can say so. Navigation never waits on it. Only current_step and
  // updated_at are merged back: the reply must not overwrite fields the
  // wizard has edited since, and a completed pa takes no step change.
  //
  // Saves are serialized: one PATCH in flight at a time, and when it lands
  // another goes out only if the step the psychologist now WANTS (not merely
  // the one the server last confirmed) differs from what the server holds. Two
  // PATCHes in flight can be applied out of order and leave an old step.
  // Re-read the stored pre-assessment and merge only the tracker's fields
  // (same guards as the step save: same id, not completed). Silent.
  const refreshTracker = async (id) => {
    try {
      const r = await api.get(`/pre-assessments/${id}/`);
      const latest = paRef.current;
      if (latest && latest.id === r.data.id && latest.status !== PA_ROW_COMPLETED) {
        setPa({ ...latest, current_step: r.data.current_step, updated_at: r.data.updated_at, step_times: r.data.step_times });
      }
      return r.data;
    } catch { return null; }
  };
  const wantedStep = useRef(null); // { id, key } - the latest step asked for
  const savedStep = useRef(null);  // { id, key } - what the server last confirmed
  const stepFlight = useRef(null); // the promise of the running save loop
  const pumpSteps = () => {
    if (stepFlight.current) return stepFlight.current;
    const run = async () => {
      for (;;) {
        const current = paRef.current;
        const want = wantedStep.current;
        if (!current || !want || want.id !== current.id || current.status === PA_ROW_COMPLETED) return;
        const held = savedStep.current && savedStep.current.id === current.id
          ? savedStep.current.key : current.current_step;
        if (want.key === held) return;
        try {
          const r = await api.patch(`/pre-assessments/${current.id}/`, { current_step: want.key });
          savedStep.current = { id: r.data.id, key: r.data.current_step };
          const latest = paRef.current;
          if (latest && latest.id === r.data.id && latest.status !== PA_ROW_COMPLETED) {
            setPa({ ...latest, current_step: r.data.current_step, updated_at: r.data.updated_at, step_times: r.data.step_times });
          }
        } catch (err) {
          if (err.response?.status === 409) {
            // Another tab moved it on: say so once, adopt the stored step and
            // stop (the wanted step was based on a stale read).
            toast.error(err.response.data?.detail || 'This pre-assessment was moved to another step in another tab. Reload to continue.');
            const fresh = await refreshTracker(current.id);
            if (fresh) savedStep.current = { id: fresh.id, key: fresh.current_step };
            wantedStep.current = null;
          } else {
            toast.error('Could not save where you are in the pre-assessment.');
          }
          return;
        }
      }
    };
    stepFlight.current = run().finally(() => { stepFlight.current = null; });
    return stepFlight.current;
  };
  const saveStep = (i) => {
    const current = paRef.current;
    const key = stepKeyFor(i);
    if (!current || !key || current.status === PA_ROW_COMPLETED) return;
    wantedStep.current = { id: current.id, key };
    pumpSteps();
  };
  // Anything that writes the pre-assessment after a step save waits for it.
  const settleSteps = async () => { while (stepFlight.current) await stepFlight.current; };

  const goToStep = async (i) => {
    if (i === 0) { // the picker: starting over
      if (step === 0) return;
      if (notes.trim() !== (pa?.notes || '').trim() && !(await confirm({
        description: 'Starting over throws away the session notes you have typed and not saved.',
        confirmLabel: 'Yes, start over',
      }))) return;
      reset();
      return;
    }
    if (i > maxStep) return;
    setStep(i);
    saveStep(i);
  };

  const advanceTo = (i) => {
    setMaxStep((m) => Math.max(m, i));
    setStep(i);
    saveStep(i);
  };

  // Where the data says the psychologist has got to.
  const derivedStepFor = (data) => {
    if (!data.consent) return 1; // consent is required
    if (!data.interview) return 2;
    if ((data.instruments || []).length === 0) return 3;
    return 4;
  };

  // Land on the stored step (no consent linked -> step 1), but let the rail
  // go forward to any step already reached.
  const resumeStepFor = (data) => {
    if (!data.consent) return 1;
    return stepIndexFor(data.current_step) || derivedStepFor(data);
  };

  const starting = useRef(false);
  const start = async (c) => {
    if (starting.current) return;
    starting.current = true;
    try { await openFor(c); } finally { starting.current = false; }
  };
  const openFor = async (c) => {
    setError('');
    // Resuming a pre-assessment already under way asks nothing; anything else
    // creates one (a re-assessment, for a child who has answered before), so
    // that is asked. Read from the progress, not the pipeline label: a
    // re-assessment under way also reads Completed there.
    const progress = c.pre_assessment_progress;
    const resuming = paIsOpen(progress);
    if (!resuming && !(await confirm({
      description: progress?.state === 'completed'
        ? `This starts a new pre-assessment for ${c.fullname}. The earlier one is kept on the record.`
        : `This starts a pre-assessment for ${c.fullname}.`,
      confirmLabel: 'Yes, start it',
    }))) return;
    try {
      const { data } = await api.post('/pre-assessments/', { child: c.id });
      // Everything is read before anything is shown, so a failure leaves the
      // picker as it was instead of a header naming a child with no data.
      const [existing, onFile] = await Promise.all([
        api.get(`/consents/?child=${c.id}`),
        api.get(`/problems/?child=${c.id}`),
      ]);
      setChild(c); setPa(data);
      setSelectedInstruments(data.instruments || []);
      setNotes(data.notes || '');
      setConsents(existing.data);
      setProblems(onFile.data);
      const landing = resumeStepFor(data);
      setMaxStep(Math.max(landing, derivedStepFor(data)));
      setStep(landing);
      saveStep(landing);
    } catch (err) {
      setError(err.response?.data?.detail || 'Could not start the pre-assessment.');
    }
  };

  const patchPa = async (patch) => {
    const { data } = await api.patch(`/pre-assessments/${pa.id}/`, patch);
    savedStep.current = { id: data.id, key: data.current_step };
    setPa(data);
    return data;
  };

  const linkConsent = async (consentId) => {
    setError('');
    if (!(await confirm({
      description: `This attaches the signed consent to ${child.fullname}'s pre-assessment and moves on to the interview.`,
      confirmLabel: 'Yes, use this consent',
    }))) return;
    try { await patchPa({ consent: consentId }); advanceTo(2); }
    catch (err) { setError(JSON.stringify(err.response?.data || 'Could not link consent.')); }
  };

  const saveInstruments = async () => {
    setError('');
    if (selectedInstruments.length === 0) { setError('Select at least one instrument title.'); return; }
    if (!(await confirm({
      description: `This records ${selectedInstruments.length} instrument${selectedInstruments.length === 1 ? '' : 's'} as used in ${child.fullname}'s pre-assessment.`,
      confirmLabel: 'Yes, save them',
    }))) return;
    try { await patchPa({ instruments: selectedInstruments }); advanceTo(4); }
    catch (err) { setError(JSON.stringify(err.response?.data || 'Could not save instruments.')); }
  };

  // Instrument catalog module embedded in step 4 — add/edit titles inline
  // without leaving the wizard.
  // Silent on purpose: this runs after saving an instrument, and the save
  // itself already reports. A second message about the refresh would be
  // two messages for one action.
  const reloadInstruments = () => api.get('/instruments/').then((r) => setInstruments(r.data)).catch(() => {});
  const saveInstrument = () => once(async () => {
    setInstError('');
    if (!instForm.title.trim()) { setInstError('Title is required.'); return; }
    if (!(await confirm({
      description: instForm.id ? `This saves your changes to "${instForm.title.trim()}" in the instrument catalogue.`
        : `This adds "${instForm.title.trim()}" to the instrument catalogue.`,
      confirmLabel: 'Yes, save it',
    }))) return;
    const payload = { ...instForm };
    delete payload.owner; delete payload.owner_name; delete payload.updated_at;
    try {
      if (instForm.id) await api.put(`/instruments/${instForm.id}/`, payload);
      else await api.post('/instruments/', payload);
      toast.success(instForm.id ? 'Instrument updated' : 'Instrument added');
      setInstForm(null); reloadInstruments();
    } catch (err) { setInstError(JSON.stringify(err.response?.data || 'Save failed')); }
  });

  const reset = () => {
    setStep(0); setMaxStep(0); setPa(null); setChild(null); setConsents([]); setSelectedInstruments([]);
    setProblems([]); setNotes(''); setError('');
    refreshChildren().catch(() => toast.error('Could not reload the children.'));
  };

  // "Not yet": keep what is on the tracker, leave it In progress at Review.
  const saveAndQuit = async () => {
    setError('');
    if (!(await confirm({
      description: `This saves ${child.fullname}'s pre-assessment as it is and keeps it in progress. You can come back to finish it.`,
      confirmLabel: 'Yes, save and quit',
    }))) return;
    try {
      await settleSteps();
      await patchPa({ notes: notes.trim(), current_step: 'review' });
    } catch (err) {
      setError(JSON.stringify(err.response?.data || 'Could not save the pre-assessment.'));
      return;
    }
    const name = child.fullname;
    reset();
    await notice({
      title: 'Saved for now',
      description: `${name}'s pre-assessment is saved and stays In progress at Review. Open it again from this list to finish it.`,
    });
  };

  const followUpLink = (childId, paId) => `/schedule?book=1&child=${childId}&purpose=follow_up&pre_assessment=${paId}`;

  const terminator = useTerminateCase({
    onDone: async () => {
      setChild((c) => (c ? { ...c, status: 'inactive' } : c));
      try {
        const { data } = await api.get(`/pre-assessments/${paRef.current.id}/`);
        setPa(data);
      } catch { /* the card still says the case is closed */ }
    },
  });

  const complete = async (then = null) => {
    setError('');
    if (!(await confirm({
      description: `This completes ${child.fullname}'s pre-assessment. Its answers are then part of the record.`,
      confirmLabel: 'Yes, complete it',
    }))) return;
    try {
      await settleSteps();
      if (notes.trim()) await patchPa({ notes: notes.trim() });
      const { data } = await api.post(`/pre-assessments/${pa.id}/complete/`);
      setPa(data);
      toast.success('Pre-assessment completed');
      advanceTo(PA_DONE_INDEX);
      if (then === 'follow_up') navigate(followUpLink(child.id, data.id));
    } catch (err) {
      setError(JSON.stringify(err.response?.data || 'Could not complete.'));
    }
  };

  return (
    <div style={{ ...PAGE, maxWidth: 880, paddingBottom: 96 }}>
      {/* Who this is, and how far through. A wizard's worst failure is the
          person losing track of which child they are recording — so the name
          sits above the stepper on every step, not only the first. */}
      <div className="racco-glass" style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: 13 }}>
        {child ? (
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <Avatar name={child.fullname} tone="brand" size={38} />
            <div style={{ flex: 1, minWidth: 160 }}>
              <h1 style={{ display: 'block', fontFamily: 'inherit', lineHeight: 'inherit', fontWeight: 800, fontSize: 15.5, color: 'var(--text-strong)' }}>{child.fullname}</h1>
              <span style={{ display: 'block', fontWeight: 600, fontSize: 12, color: 'var(--text-muted)' }}>
                {caseRef(child.id)} · {child.case_type || 'No case type'} · {child.psychologist_name || 'unassigned'}
              </span>
            </div>
            <Badge tone={step >= PA_DONE_INDEX ? 'success' : 'warning'} size="md">
              {step >= PA_DONE_INDEX ? 'Complete' : `In progress · step ${Math.min(step + 1, STEPS.length)} of ${STEPS.length}`}
            </Badge>
          </div>
        ) : (
          <div>
            <h1 style={{ fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: 17, lineHeight: 1.2, letterSpacing: '-0.01em', color: 'var(--text-strong)' }}>Pre-Assessment</h1>
            <p style={{ fontSize: 12.5, color: 'var(--text-muted)', marginTop: 2 }}>Six steps: consent, interview, instrument titles, presenting problems, then close the flow.</p>
          </div>
        )}

        {/* Step rail — click any visited step to look back at it. Every cell has
            the same three rows (a fixed-height circle row, the label, the note),
            top-aligned, so the connector is one straight line whatever text sits
            under a step. Review is rail position 5; 6 means everything is done. */}
        <div className="racco-pa-rail-scroll">
        <ol className="racco-pa-rail" style={{ display: 'flex', alignItems: 'flex-start', listStyle: 'none', margin: 0, padding: 0 }}>
          {STEPS.map((s, i) => {
            const railPos = step; // Review is 5; 6 means everything is done
            const done = i < railPos;
            const now = i === railPos;
            const reachable = i <= maxStep && step < PA_DONE_INDEX && !now;
            const barBefore = i === 0 ? 'transparent' : i <= railPos ? 'var(--blue-600)' : 'var(--divider)';
            const barAfter = i === STEPS.length - 1 ? 'transparent' : i < railPos ? 'var(--blue-600)' : 'var(--divider)';
            // Rail positions 1-5 are the tracker's five steps (Review is the last).
            const trackKey = i >= 1 ? PA_STEPS[i - 1].key : null;
            const entry = trackKey && pa ? stepEntry(pa.step_times, trackKey) : null;
            const full = trackKey && pa ? (done && !hasTime(entry) ? NO_TIME : stepSummary(entry)) : '';
            let note = '';
            if (i === 0) note = child ? (child.fullname.split(' ')[0] || 'Chosen') : 'Pick a child';
            else if (trackKey && pa && done && !hasTime(entry)) note = NO_TIME;
            else if (trackKey && pa && now && !hasTime(entry)) note = 'In progress';
            else if (trackKey && pa) note = entry && entry.done_at ? `${shortMoment(entry.done_at)}${entry.seconds != null ? ` · ${formatDuration(entry.seconds)}` : ''}` : stepRailLine(entry);
            return (
              <li key={s} className="racco-pa-rail-cell" style={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 5 }}>
                <div className="racco-pa-rail-line" style={{ display: 'flex', alignItems: 'center', width: '100%', height: 28 }}>
                  <span style={{ flex: 1, height: 3, background: barBefore }} />
                  <button
                    className="racco-pa-rail-dot"
                    type="button" onClick={() => reachable && goToStep(i)} aria-disabled={!reachable && !now}
                    tabIndex={reachable || now ? 0 : -1}
                    title={now ? `${s} — current step` : reachable ? `Go to ${s}` : `${s} — not reached yet`}
                    aria-current={now ? 'step' : undefined} aria-label={`${i + 1} ${s}${done ? ', done' : now ? ', current step' : reachable ? '' : ', not reached yet'}`}
                    style={{
                      width: 28, height: 28, flex: 'none', borderRadius: '50%', boxSizing: 'border-box',
                      display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
                      background: done ? 'var(--fill-success, var(--success-500))' : now ? 'var(--fill-brand, var(--blue-600))' : 'var(--surface)',
                      color: done || now ? '#fff' : 'var(--text-faint)',
                      border: `2px solid ${done ? 'var(--success-500)' : now ? 'var(--blue-600)' : 'var(--border-strong)'}`,
                      fontFamily: 'var(--font-mono)', fontWeight: 800, fontSize: 11.5, lineHeight: 1,
                      cursor: reachable ? 'pointer' : 'default', padding: 0,
                    }}
                  >
                    {done ? <Icon name="check" size={15} /> : i + 1}
                  </button>
                  <span style={{ flex: 1, height: 3, background: barAfter }} />
                </div>
                <span className="racco-pa-rail-label" style={{ fontWeight: now ? 800 : 600, fontSize: 11.5, lineHeight: '15px', color: now ? 'var(--text-strong)' : 'var(--text-muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', maxWidth: '100%' }}>{s}</span>
                <span className="racco-pa-rail-note" title={full ? `${s}: ${full}` : undefined}
                  style={{ fontWeight: 500, fontSize: 10.5, lineHeight: '14px', minHeight: 28, color: 'var(--text-muted)', textAlign: 'center', overflow: 'hidden', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical', overflowWrap: 'anywhere', maxWidth: '100%', boxSizing: 'border-box', padding: '0 4px', marginTop: -2 }}>{note}</span>
              </li>
            );
          })}
        </ol>
        </div>
      </div>

      {error && <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert>}

      {step === 0 && (() => {
        // Categorized picker: chip filter + pipeline-order sort (earliest
        // stage first — the children with the most work left float to the top).
        // A child with a live re-assessment reads Completed in the pipeline but
        // is not finished, so it is grouped and badged with In Progress.
        const groupOf = (c) => (c.pre_assessment_status === PA_STATUS_COMPLETED && paNotFinished(c)
          ? PA_STATUS_IN_PROGRESS : c.pre_assessment_status);
        const counts = children.reduce((acc, c) => {
          acc[groupOf(c)] = (acc[groupOf(c)] || 0) + 1;
          return acc;
        }, {});
        const visible = children
          .filter((c) => statusFilter === 'all' || groupOf(c) === statusFilter)
          .sort((a, b) => PA_STATUSES.indexOf(groupOf(a)) - PA_STATUSES.indexOf(groupOf(b))
            || a.fullname.localeCompare(b.fullname, undefined, { sensitivity: 'base' }));
        const chips = [{ key: 'all', label: 'All', count: children.length },
          ...PA_STATUSES.map((s) => ({ key: s, label: s, count: counts[s] || 0 }))];
        // The open one touched most recently.
        const editedAt = (c) => c.pre_assessment_progress?.step_edited_at || c.pre_assessment_progress?.updated_at || '';
        const last = children.filter((c) => paIsOpen(c.pre_assessment_progress))
          .sort((a, b) => editedAt(b).localeCompare(editedAt(a)))[0];
        return (
          <>
          {last && (
            <section className="racco-pa-resume racco-glass" aria-labelledby="racco-pa-resume-h">
              <Avatar name={last.fullname} tone="brand" size={44} />
              <div style={{ flex: '1 1 170px', minWidth: 0 }}>
                <h2 id="racco-pa-resume-h" className="racco-eyebrow" style={{ margin: 0 }}>Pick up where you left off</h2>
                <div style={{ fontWeight: 800, fontSize: 16, color: 'var(--text-strong)', overflowWrap: 'anywhere' }}>{last.fullname}</div>
                <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                  Step {last.pre_assessment_progress.step_number} of {STEPS.length} · {last.pre_assessment_progress.step_label}
                  {editedAt(last) ? ` · ${formatStepMoment(editedAt(last))}` : ''}
                </div>
                <div className="racco-pa-bar" aria-hidden="true">
                  <span style={{ width: `${((last.pre_assessment_progress.step_number - 1) / STEPS.length) * 100}%` }} />
                </div>
              </div>
              <Button variant="primary" onClick={() => start(last)} iconLeft={<Icon name="arrow-right" size={16} />}>Resume</Button>
            </section>
          )}
          <Card eyebrow="Step 1" title="Select a child" padding="16px">
            <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: '0 0 14px' }}>
              Start a guided pre-assessment for one of your assigned children.
            </p>
            {children.length === 0 ? (
              <EmptyState icon={<Icon name="users" size={24} />} title="No assigned children" description="Ask the administrator or staff to assign children to you." />
            ) : (
              <>
                <div role="group" aria-label="Show children by status" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 14 }}>
                  {chips.map((f) => (
                    <button key={f.key} type="button" className="racco-btn" aria-pressed={statusFilter === f.key} onClick={() => setStatusFilter(f.key)}
                      style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '5px 12px', borderRadius: 'var(--radius-pill)', fontSize: 12, fontWeight: 700, cursor: 'pointer', fontFamily: 'var(--font-sans)', background: statusFilter === f.key ? 'var(--fill-brand, var(--blue-600))' : 'var(--ink-50)', color: statusFilter === f.key ? '#fff' : 'var(--text-muted)', border: `1px solid ${statusFilter === f.key ? 'var(--blue-600)' : 'var(--border)'}` }}>
                      {f.label}
                      <span className="racco-mono" style={{ fontSize: 11, opacity: 0.85 }}>{f.count}</span>
                    </button>
                  ))}
                </div>
                {visible.length === 0 ? (
                  <div style={{ fontSize: 13, color: 'var(--text-muted)', padding: '10px 2px' }}>
                    No children in “{statusFilter}”.
                  </div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    {visible.map((c) => (
                      <button key={c.id} type="button" className="racco-btn racco-pa-row" onClick={() => start(c)} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '12px 14px', borderRadius: 'var(--radius-lg)', border: '1px solid var(--border)', background: 'var(--surface)', cursor: 'pointer', textAlign: 'left', fontFamily: 'var(--font-sans)', transition: 'var(--transition-base)' }}>
                        <Avatar name={c.fullname} tone="brand" size="sm" />
                        <span style={{ flex: 1, minWidth: 0 }}>
                          <span style={{ display: 'block', fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)', overflowWrap: 'anywhere' }}>{c.fullname}</span>
                          <span style={{ display: 'block', fontSize: 11.5, color: 'var(--text-muted)' }}>
                            {c.case_type || 'No case type'}
                            {paIsOpen(c.pre_assessment_progress) ? ` · ${c.pre_assessment_progress.step_label}${c.pre_assessment_progress.reassessment ? ' (re-assessment)' : ''}` : ''}
                          </span>
                        </span>
                        <span className="racco-pa-row-badge"><Badge tone={PA_STATUS_TONES[groupOf(c)] || 'neutral'} size="sm" dot>{groupOf(c)}</Badge></span>
                        <Icon name="chevron-right" size={16} style={{ color: 'var(--text-faint)' }} />
                      </button>
                    ))}
                  </div>
                )}
              </>
            )}
          </Card>
          </>
        );
      })()}

      {step === 1 && (
        <ConsentStep child={child} consents={consents} templates={consentTemplates}
          onLinked={linkConsent} onRefresh={async () => {
            const r = await api.get(`/consents/?child=${child.id}`); setConsents(r.data);
          }} setError={setError} />
      )}

      {step === 2 && (
        <InterviewStep child={child} templates={interviewTemplates} setError={setError}
          onTemplateAdded={(t) => setInterviewTemplates((list) => [...list, t])}
          onDone={async (interviewId) => {
            try {
              if (interviewId) await patchPa({ interview: interviewId });
              advanceTo(3);
            } catch (err) { setError(JSON.stringify(err.response?.data || 'Could not link interview.')); }
          }} />
      )}

      {step === 3 && (
        <Card eyebrow="Step 4" title="Select instrument titles" padding="16px">
          <Alert disclaimer style={{ marginBottom: 14 }} title="Paper administration.">
            Instruments are administered offline using the psychologist&apos;s own printed materials. The system records titles only.
          </Alert>

          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, marginBottom: 14 }}>
            <div className="racco-eyebrow" style={{ fontSize: 11 }}>Instrument catalog</div>
            <Button variant="secondary" onClick={() => { setInstError(''); setInstForm({ ...EMPTY_INSTRUMENT }); }} iconLeft={<Icon name="plus" size={15} />}>Add instrument title</Button>
          </div>

          {instruments.length === 0 ? (
            <EmptyState icon={<Icon name="clipboard-pen" size={24} />} title="Your catalog is empty" description="Add the instrument titles you administer, right here." />
          ) : (
            <div style={{ marginBottom: 16 }}>
              {[
                ['For children', instruments.filter((i) => i.audience !== 'adoptive_parent')],
                ['For prospective adoptive parents', instruments.filter((i) => i.audience === 'adoptive_parent' || i.audience === 'both')],
              ].map(([label, list]) => (
                <div key={label} style={{ marginBottom: 16 }}>
                  <div className="racco-eyebrow" style={{ fontSize: 10.5, marginBottom: 8 }}>{label}</div>
                  {list.length === 0 ? (
                    <div style={{ fontSize: 12.5, color: 'var(--text-faint)', padding: '4px 2px 8px' }}>None yet.</div>
                  ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      {list.map((i) => {
                        const on = selectedInstruments.includes(i.id);
                        const owned = String(i.owner) === String(user?.id);
                        return (
                          <div key={i.id} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                            <label style={{ flex: 1, display: 'flex', alignItems: 'center', gap: 11, padding: '11px 14px', borderRadius: 'var(--radius-lg)', border: `1px solid ${on ? 'var(--blue-400)' : 'var(--border)'}`, background: on ? 'var(--blue-50)' : 'var(--surface)', cursor: 'pointer' }}>
                              <input type="checkbox" checked={on} style={{ accentColor: 'var(--blue-600)' }}
                                onChange={() => setSelectedInstruments((s) => on ? s.filter((x) => x !== i.id) : [...s, i.id])} />
                              <div style={{ flex: 1 }}>
                                <div style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)' }}>{i.title}</div>
                                <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{[i.publisher, i.age_range && `ages ${i.age_range}`].filter(Boolean).join(' · ') || '—'}</div>
                              </div>
                              <Badge tone="neutral" size="sm">{i.category}</Badge>
                            </label>
                            {owned && (
                              <button title="Edit" onClick={() => { setInstError(''); setInstForm({ ...i, owner: i.owner || '' }); }} {...hoverLift({ lift: -1, shadow: 'var(--shadow-md)' })} style={iconBtn('var(--blue-600)')}><Icon name="pencil" size={15} /></button>
                            )}
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
          <div className="racco-pa-footer" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12, paddingTop: 14, borderTop: '1px solid var(--divider-row)' }}>
            <span style={{ flex: '1 1 200px', fontSize: 12.5, color: 'var(--text-muted)' }}>{selectedInstruments.length === 0 ? 'Tick at least one instrument to continue.' : `${selectedInstruments.length} selected.`}</span>
            <span className="racco-pa-actions" style={{ display: 'flex', justifyContent: 'flex-end' }}>
            <Button variant="primary" onClick={saveInstruments} disabled={selectedInstruments.length === 0} iconLeft={<Icon name="check" size={16} />}>Save & continue</Button>
            </span>
          </div>
        </Card>
      )}

      {step === 4 && (
        <ProblemsStep child={child} problems={problems} setProblems={setProblems} setError={setError} onNext={() => advanceTo(5)} onChanged={() => pa && refreshTracker(pa.id)} />
      )}
      {step === 5 && (() => {
        const rows = [['Child', child?.fullname],
          ['Consent', pa?.consent ? `Linked (${pa.consent_status || 'signed'})` : 'Missing'],
          ['Clinical interview', pa?.interview ? 'Recorded' : 'Skipped'],
          ['Instruments', (pa?.instrument_titles || []).join(', ') || `${selectedInstruments.length} selected`],
          ['Problems logged', String(problems.length)]];
        const entries = PA_STEPS.map((ps) => ({ ps, e: stepEntry(pa?.step_times, ps.key) }));
        const known = entries.filter(({ e }) => e && e.seconds != null);
        const totalSeconds = known.reduce((n, { e }) => n + Number(e.seconds), 0);
        const missingStart = entries.some(({ e }) => e && e.done_at && e.seconds == null);
        return (
        <Card eyebrow="Step 6" title="Review & complete" padding="16px">
          <dl className="racco-pa-summary" style={{ display: 'grid', margin: '0 0 18px', border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', overflow: 'hidden' }}>
            {rows.map(([k, v], idx) => {
              const line = idx < rows.length - 1 ? '1px solid var(--divider-row)' : 'none';
              return (
                <div key={k} style={{ display: 'contents' }}>
                  <dt style={{ margin: 0, padding: '10px 14px', fontSize: 12.5, fontWeight: 600, color: 'var(--text-muted)', background: 'var(--ink-50)', borderBottom: line }}>{k}</dt>
                  <dd style={{ margin: 0, padding: '10px 14px', fontSize: 13.5, fontWeight: 700, lineHeight: 1.45, color: 'var(--text-strong)', overflowWrap: 'anywhere', borderBottom: line }}>{v}</dd>
                </div>
              );
            })}
          </dl>
          {pa?.step_times && (
            <div style={{ marginBottom: 18 }}>
              <div className="racco-eyebrow" style={{ marginBottom: 8 }}>Time on each step</div>
              <ol style={{ listStyle: 'none', margin: 0, padding: 0 }}>
                {entries.map(({ ps, e }, idx) => {
                  const isNow = ps.key === 'review';
                  const isDone = !!e?.done_at || (!isNow && !hasTime(e));
                  return (
                    <li key={ps.key} style={{ display: 'flex', alignItems: 'flex-start', gap: 10, padding: '6px 0', position: 'relative' }}>
                      {idx < entries.length - 1 && <span aria-hidden="true" style={{ position: 'absolute', left: 5, top: 20, bottom: -6, width: 2, background: isDone && entries[idx + 1].e?.done_at ? 'var(--success-500)' : 'var(--divider)' }} />}
                      <span aria-hidden="true" style={{ width: 12, height: 12, flex: 'none', marginTop: 3, boxSizing: 'border-box', borderRadius: '50%', position: 'relative', background: isDone ? 'var(--success-500)' : isNow ? 'var(--blue-600)' : 'var(--surface)', border: `2px solid ${isDone ? 'var(--success-500)' : isNow ? 'var(--blue-600)' : 'var(--border-strong)'}` }} />
                      <span className="racco-pa-tl-row" style={{ flex: 1, minWidth: 0 }}>
                        <span style={{ fontSize: 13, fontWeight: 700, color: 'var(--text-strong)' }}>{ps.label}</span>
                        <span style={{ fontSize: 12.5, fontWeight: 500, color: 'var(--text-muted)' }}>{isNow && !hasTime(e) ? 'In progress' : timelineLine(e, !isNow)}</span>
                      </span>
                    </li>
                  );
                })}
              </ol>
              <div style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: '2px 12px', marginTop: 8, paddingTop: 10, borderTop: '1px solid var(--divider-row)', fontSize: 13, fontWeight: 700, color: 'var(--text-strong)' }}>
                <span>Total so far: {known.length ? formatDuration(totalSeconds) : '—'}</span>
                {missingStart && <span style={{ fontSize: 12, fontWeight: 500, color: 'var(--text-muted)' }}>(some steps have no start time)</span>}
              </div>
            </div>
          )}
          <PsychReportSection child={child} />
          <FormField label="Session notes (optional)">
            <textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={4} style={textarea} placeholder="Observations during the session…" />
          </FormField>
          <div className="racco-pa-footer" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12, marginTop: 16, paddingTop: 14, borderTop: '1px solid var(--divider-row)' }}>
            <span style={{ flex: '1 1 200px', fontSize: 12.5, color: 'var(--text-muted)' }}>You can come back to finish later.</span>
            <span className="racco-pa-actions" style={{ display: 'flex', gap: 10, flexWrap: 'wrap', justifyContent: 'flex-end' }}>
              <Button variant="secondary" onClick={() => onceFinish(saveAndQuit)} disabled={finishing} iconLeft={<Icon name="save" size={16} />}>Not yet — save and quit for now</Button>
              <Button variant="secondary" onClick={() => onceFinish(() => complete('follow_up'))} disabled={finishing} iconLeft={<Icon name="calendar-plus" size={16} />}>Complete &amp; schedule follow-up</Button>
              <Button variant="primary" onClick={() => onceFinish(() => complete())} disabled={finishing} iconLeft={<Icon name="check-circle-2" size={16} />}>Mark as completed</Button>
            </span>
          </div>
        </Card>
        );
      })()}

      {step === PA_DONE_INDEX && (
        <Card padding="28px">
          <div style={{ textAlign: 'center', padding: '16px 0' }}>
            <span style={{ display: 'inline-flex', width: 56, height: 56, borderRadius: '50%', background: 'var(--success-50)', color: 'var(--success-600)', alignItems: 'center', justifyContent: 'center', marginBottom: 14 }}><Icon name="check-circle-2" size={28} /></span>
            <div style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 20, color: 'var(--text-strong)' }}>Pre-assessment completed</div>
            <p style={{ fontSize: 13.5, color: 'var(--text-muted)', margin: '8px 0 20px' }}>
              {child?.fullname}&apos;s page now shows Pre-Assessment: Completed
              {(pa?.instrument_titles || []).length > 0 ? `, with ${pa.instrument_titles.join(', ')} as the instruments used` : ''}.
            </p>
            {pa?.outcome_label && pa.outcome && (
              <p style={{ margin: '0 0 16px' }}>
                <Badge tone={pa.outcome === 'closed' ? 'neutral' : 'success'} size="md">{pa.outcome_label}</Badge>
                {pa.outcome_by_name ? <span style={{ fontSize: 12.5, color: 'var(--text-muted)', marginLeft: 8 }}>by {pa.outcome_by_name}</span> : null}
              </p>
            )}
            {pa?.outcome !== 'closed' && child?.status !== 'inactive' && (
              <div role="group" aria-label={`What next for ${(child?.fullname || '').split(' ')[0]}`} style={{ border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: '14px 16px', margin: '0 auto 20px', maxWidth: 520, textAlign: 'left' }}>
                <div style={{ fontWeight: 800, fontSize: 14.5, color: 'var(--text-strong)', marginBottom: 10 }}>What next for {(child?.fullname || '').split(' ')[0]}?</div>
                <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                  <Button variant="primary" onClick={() => navigate(followUpLink(child.id, pa.id))} iconLeft={<Icon name="calendar-plus" size={16} />}>Schedule a follow-up</Button>
                  <Button variant="secondary" onClick={() => terminator.start(child)} iconLeft={<Icon name="archive" size={16} />}>Close the case</Button>
                </div>
                <p style={{ fontSize: 12.5, color: 'var(--text-muted)', margin: '10px 0 0' }}>Not sure yet? You can leave it - the case stays open.</p>
              </div>
            )}
            <div style={{ display: 'flex', justifyContent: 'center', gap: 10 }}>
              <Button variant="secondary" onClick={reset}>Start another</Button>
              <Button variant="primary" onClick={() => navigate(`/report/child/${child.id}`)}>Open child report</Button>
            </div>
          </div>
        </Card>
      )}

      {terminator.modal}
      {instForm && (
        <InstrumentFormDrawer form={instForm} setForm={setInstForm} error={instError} saving={savingInstrument} onSave={saveInstrument} onClose={() => setInstForm(null)} />
      )}
    </div>
  );
}

function ConsentStep({ child, consents, templates, onLinked, onRefresh, setError }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [form, setForm] = useState({ template: '', signer_name: '', signer_relationship: '', fileObj: null });
  const [preview, setPreview] = useState(null); // { url, type, title }
  const [busy, setBusy] = useState(false);
  const tpl = templates.find((t) => String(t.id) === String(form.template));

  // Status is derived, never picked: an attached scan of the signed paper is
  // what makes a consent "signed"; without it the record stays pending.
  const derivedStatus = form.fileObj ? 'signed' : 'pending';

  const recordNew = async () => {
    setError('');
    if (!form.signer_name.trim()) { setError('Enter who accomplished the consent form.'); return; }
    if (!(await confirm({
      description: form.fileObj
        ? `This records a signed consent for ${child.fullname}, with the scanned form attached.`
        : `This records the consent for ${child.fullname} as Pending — no signed scan is attached yet.`,
      confirmLabel: 'Yes, record it',
      details: [['Signed by', form.signer_name.trim()], ['Relationship', form.signer_relationship],
        ['Scan', form.fileObj?.name]],
    }))) return;
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('child', child.id);
      if (form.template) fd.append('template', form.template);
      fd.append('signer_name', form.signer_name);
      fd.append('signer_relationship', form.signer_relationship);
      fd.append('status', derivedStatus);
      if (form.fileObj) fd.append('scan', form.fileObj);
      const { data } = await api.post('/consents/', fd, { headers: { 'Content-Type': 'multipart/form-data' } });
      await onRefresh();
      if (data.status === 'signed') onLinked(data.id);
      else setError('Consent recorded as Pending — upload the scanned signed form to record a Signed consent and continue.');
    } catch (err) {
      setError(JSON.stringify(err.response?.data || 'Could not record consent.'));
    } finally { setBusy(false); }
  };

  const openPreview = async (c) => {
    try {
      const res = await api.get(`/consents/${c.id}/download/`, { responseType: 'blob' });
      // The server serves a scan as a PDF, an image, or - for a file from
      // before uploads were restricted - an attachment. Only the first two are
      // shown in the page; a PDF is re-typed here so the frame gets nothing
      // else (components/PdfFrame.jsx).
      const type = res.data.type || '';
      const url = type.startsWith('application/pdf') ? pdfObjectUrl(res.data)
        : type.startsWith('image/') ? URL.createObjectURL(res.data) : null;
      if (!url) {
        // Served as an attachment: save it, as the server intends.
        const saved = URL.createObjectURL(res.data);
        const a = document.createElement('a');
        a.href = saved; a.download = c.scan_filename || 'consent-scan'; a.click();
        URL.revokeObjectURL(saved);
        toast.info('This file cannot be previewed here, so it was downloaded instead.');
        return;
      }
      setPreview({ url, type, title: c.scan_filename || c.signer_name });
    } catch { toast.error('Could not load the file.'); }
  };
  const closePreview = () => { if (preview) URL.revokeObjectURL(preview.url); setPreview(null); };

  const th = { textAlign: 'left', padding: '9px 12px', fontSize: 10.5, fontWeight: 800, letterSpacing: '0.05em', textTransform: 'uppercase', color: 'var(--text-muted)', whiteSpace: 'nowrap' };
  const td = { padding: '9px 12px', fontSize: 12.5, color: 'var(--text-body)' };

  return (
    <Card eyebrow="Step 2" title={`Consent — ${child.fullname}`} padding="16px">
      <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: '0 0 14px' }}>
        The agency&apos;s consent document is embedded below — read it with the guardian, then upload the scanned signed paper. The consent is marked Signed automatically once the scan is attached.
      </p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <FormField label="Consent form template" hint="Your agency-authored consent form.">
          <Select value={form.template} onChange={(e) => setForm({ ...form, template: e.target.value })}>
            <option value="">— None / generic —</option>
            {templates.map((t) => <option key={t.id} value={t.id}>{t.title} (v{t.version})</option>)}
          </Select>
        </FormField>
        {tpl && (
          <div style={{ marginBottom: 4 }}>
            <FormBody body={tpl.body} />
            <Button variant="ghost" onClick={() => printBlankForm(tpl)} iconLeft={<Icon name="printer" size={15} />}>Print blank form</Button>
          </div>
        )}
        <div className="racco-pa-pair">
          <FormField label="Accomplished by" required><Input value={form.signer_name} onChange={(e) => setForm({ ...form, signer_name: e.target.value })} placeholder="Guardian’s full name" /></FormField>
          <FormField label="Relationship to child"><Input value={form.signer_relationship} onChange={(e) => setForm({ ...form, signer_relationship: e.target.value })} placeholder="e.g. Foster mother" /></FormField>
        </div>
        <div className="racco-pa-pair">
          <FormField label="Status" hint={derivedStatus === 'signed'
            ? 'Set automatically — the signed scan is attached.'
            : 'Set automatically once the scanned signed form is uploaded.'}>
            <div style={{ display: 'flex', alignItems: 'center', height: 'var(--field-h)' }}>
              {derivedStatus === 'signed'
                ? <Badge tone="success" dot>Signed</Badge>
                : <Badge tone="amber" dot>Pending — awaiting signed form</Badge>}
            </div>
          </FormField>
          <FormField label="Scanned signed form" hint="PDF or photo of the signed paper — uploading it marks the consent as Signed.">
            <FileUpload file={form.fileObj} accept=".pdf,.jpg,.jpeg,.png"
              onChange={(f) => setForm({ ...form, fileObj: f })} />
          </FormField>
        </div>
        <div className="racco-pa-foot">
          <Button variant="primary" onClick={recordNew} disabled={busy} iconLeft={<Icon name="save" size={16} />}>Record consent & continue</Button>
        </div>
      </div>

      {/* All consents on file — tabular, at the bottom */}
      <div style={{ marginTop: 20, paddingTop: 14, borderTop: '1px solid var(--border)' }}>
        <div className="racco-eyebrow" style={{ fontSize: 10, marginBottom: 8 }}>Consents on file ({consents.length})</div>
        {consents.length === 0 ? (
          <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No consents recorded for {child.fullname} yet.</div>
        ) : (
          <div className="racco-scroll racco-pa-consentwrap" style={{ overflowX: 'auto' }}>
            <table className="racco-pa-consents" style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead><tr style={{ background: 'var(--ink-50)', borderBottom: '1px solid var(--border)' }}>
                {['Accomplished by', 'Relationship', 'Template', 'Date', 'Status', 'File', <span key="actions" className="racco-sr-only">Actions</span>].map((h, i) => <th key={i} style={{ ...th, position: 'relative' }}>{h}</th>)}
              </tr></thead>
              <tbody>
                {consents.map((c) => (
                  <tr key={c.id} style={{ borderBottom: '1px solid var(--divider-row)' }}>
                    <td style={{ ...td, fontWeight: 700, color: 'var(--text-strong)' }}>{c.signer_name || '—'}</td>
                    <td data-label="Relationship" style={td}>{c.signer_relationship || '—'}</td>
                    <td data-label="Template" style={td}>{c.template_title || '—'}</td>
                    <td data-label="Date" style={td}>{shortDate(c.date) || '—'}</td>
                    <td data-label="Status" style={td}><Badge tone={c.status === 'signed' ? 'success' : c.status === 'declined' ? 'amber' : 'neutral'} size="sm" dot>{c.status}</Badge></td>
                    <td data-label="File" style={td}>
                      {c.has_scan
                        ? <Button variant="ghost" onClick={() => openPreview(c)} iconLeft={<Icon name="eye" size={14} />}>Preview</Button>
                        : <span style={{ color: 'var(--text-faint)' }}>—</span>}
                    </td>
                    <td style={{ ...td, textAlign: 'right' }}>
                      {c.status === 'signed' && (
                        <Button variant="secondary" onClick={() => onLinked(c.id)} iconLeft={<Icon name="check" size={14} />}>Use this consent</Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Scan preview modal */}
      {preview && createPortal((
        <div onClick={closePreview} style={{ position: 'fixed', inset: 0, background: 'rgba(14,19,29,0.5)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 90 }}>
          <div onClick={(e) => e.stopPropagation()} style={{ width: 720, maxWidth: '94%', height: '86vh', background: 'var(--surface)', borderRadius: 'var(--radius-xl)', boxShadow: 'var(--shadow-xl)', display: 'flex', flexDirection: 'column' }}>
            <div style={{ padding: '14px 18px', borderBottom: '1px solid var(--border)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 15, color: 'var(--text-strong)' }}>Consent scan — {preview.title}</span>
              <button onClick={closePreview} aria-label="Close preview" style={iconBtn('var(--text-muted)')}><Icon name="x" size={16} /></button>
            </div>
            <div style={{ flex: 1, minHeight: 0, background: 'var(--ink-50)' }}>
              {preview.type.startsWith('image/')
                ? <img src={preview.url} alt="Consent scan" style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
                /* The src is a blob: URL, and a blob inherits THIS page's
                   origin - so anything executable in it would run as the app.
                   The server refuses to serve a consent scan inline as
                   anything but a PDF or an image, and openPreview is the
                   second lock: only a blob it typed as a PDF reaches here.
                   Why this is not a sandboxed frame: components/PdfFrame.jsx. */
                : <PdfFrame url={preview.url} title="Consent scan" />}
            </div>
          </div>
        </div>
      ), document.body)}
    </Card>
  );
}

const RESPONDENT_OPTIONS = ['Custodian/PAP', 'Child', 'Guardian', 'Other…'];

function InterviewStep({ child, templates, onDone, setError, onTemplateAdded }) {
  const confirm = useConfirm();
  const [templateId, setTemplateId] = useState('');
  const [answers, setAnswers] = useState({});
  const [respondent, setRespondent] = useState('');
  const [respondentOther, setRespondentOther] = useState('');
  const [firstSavedId, setFirstSavedId] = useState(null);
  const [savedCount, setSavedCount] = useState(0);
  const [saving, setSaving] = useState(false);
  const tpl = templates.find((t) => String(t.id) === String(templateId));

  const respondentValue = respondent === 'Other…' ? respondentOther.trim() : respondent;

  const saveRecord = async () => {
    const { data } = await api.post('/interviews/', {
      child: child.id, template: templateId || null, answers,
      respondent: respondentValue,
    });
    if (firstSavedId === null) setFirstSavedId(data.id);
    setSavedCount((n) => n + 1);
    return data;
  };

  const resetForm = () => { setTemplateId(''); setAnswers({}); setRespondent(''); setRespondentOther(''); };

  const askToSave = () => confirm({
    description: `This saves the interview to ${child.fullname}'s record.`,
    confirmLabel: 'Yes, save the interview',
    details: [['Form', tpl?.title], ['Respondent', respondentValue]],
  });

  const saveAndAnother = async () => {
    setError('');
    if (!(await askToSave())) return;
    setSaving(true);
    try { await saveRecord(); resetForm(); }
    catch (err) { setError(JSON.stringify(err.response?.data || 'Could not save the interview.')); }
    finally { setSaving(false); }
  };

  const saveAndContinue = async () => {
    setError('');
    if (!(await askToSave())) return;
    setSaving(true);
    try {
      const data = await saveRecord();
      onDone(firstSavedId ?? data.id);
    } catch (err) {
      setError(JSON.stringify(err.response?.data || 'Could not save the interview.'));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card eyebrow="Step 3" title="Clinical interview" padding="16px">
      <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: '0 0 14px' }}>
        Record the answers to your own Clinical Interview form, or skip if not conducted today.
        {savedCount > 0 && <strong> {savedCount} interview{savedCount > 1 ? 's' : ''} saved this session.</strong>}
      </p>
      {/* The template, and the two ways to have one to hand without leaving
          the step: upload the agency's own form (components/TemplateUpload,
          owner's request 28 Sep 2026), or print the chosen one blank for an
          interview done on paper. */}
      <FormField label="Interview form template" htmlFor="interview-template"
        hint={templates.length === 0
          ? 'No interview form yet. Upload yours (Word or PDF) and its questions become a template here.'
          : 'Or upload another form - its sections and questions are read for you to check.'}>
        <div id="interview-template-row" style={{ display: 'flex', gap: 8, alignItems: 'flex-start', flexWrap: 'wrap' }}>
          <div style={{ flex: '1 1 260px', minWidth: 0 }}>
            <Select id="interview-template" value={templateId} onChange={(e) => { setTemplateId(e.target.value); setAnswers({}); }}>
              <option value="">— Select template —</option>
              {templates.map((t) => <option key={t.id} value={t.id}>{t.title} (v{t.version})</option>)}
            </Select>
          </div>
          {tpl && (
            <Button type="button" variant="ghost" onClick={() => printBlankForm(tpl)} iconLeft={<Icon name="printer" size={16} />}>
              Print blank
            </Button>
          )}
          <div style={{ flex: 'none' }}>
            <TemplateUpload onSaved={(t) => { onTemplateAdded?.(t); setTemplateId(String(t.id)); setAnswers({}); }} />
          </div>
        </div>
      </FormField>
      {tpl && (
        <>
          <FormBody body={tpl.body} />
          <FormField label="Respondent" hint="Who is answering this interview.">
            <Select value={respondent} onChange={(e) => setRespondent(e.target.value)}>
              <option value="">—</option>
              {RESPONDENT_OPTIONS.map((r) => <option key={r}>{r}</option>)}
            </Select>
          </FormField>
          {respondent === 'Other…' && (
            <FormField label="Respondent (other)">
              <Input value={respondentOther} onChange={(e) => setRespondentOther(e.target.value)} placeholder="e.g. Teacher" maxLength={100} />
            </FormField>
          )}
        </>
      )}
      {tpl && (tpl.fields || []).map((f, idx) => (
        f.field_type === 'section' ? (
          <div key={`${f.label}-${idx}`} style={{ fontWeight: 800, fontSize: 12.5, color: 'var(--text-strong)', margin: '18px 0 6px', letterSpacing: '0.03em', textTransform: 'uppercase' }}>{f.label}</div>
        ) : (
        <FormField key={`${f.label}-${idx}`} label={f.label}>
          {f.field_type === 'long_text' ? (
            <textarea value={answers[f.label] || ''} onChange={(e) => setAnswers({ ...answers, [f.label]: e.target.value })} rows={3} style={textarea} />
          ) : f.field_type === 'date' ? (
            <Input type="date" value={answers[f.label] || ''} onChange={(e) => setAnswers({ ...answers, [f.label]: e.target.value })} />
          ) : f.field_type === 'yes_no' ? (
            <Select value={answers[f.label] || ''} onChange={(e) => setAnswers({ ...answers, [f.label]: e.target.value })}>
              <option value="">—</option><option>Yes</option><option>No</option>
            </Select>
          ) : f.field_type === 'choice' ? (
            <Select value={answers[f.label] || ''} onChange={(e) => setAnswers({ ...answers, [f.label]: e.target.value })}>
              <option value="">—</option>
              {(f.options || []).map((o) => <option key={o}>{o}</option>)}
            </Select>
          ) : (
            <Input value={answers[f.label] || ''} onChange={(e) => setAnswers({ ...answers, [f.label]: e.target.value })} />
          )}
        </FormField>
        )
      ))}
      <div className="racco-pa-foot">
        <Button variant="ghost" onClick={() => onDone(firstSavedId)} disabled={saving}>
          {savedCount > 0 ? 'Continue' : 'Skip for now'}
        </Button>
        <Button variant="ghost" onClick={saveAndAnother} disabled={!templateId || saving}>
          Save & interview another respondent
        </Button>
        <Button variant="primary" onClick={saveAndContinue} disabled={!templateId || saving} iconLeft={<Icon name="save" size={16} />}>
          Save interview & continue
        </Button>
      </div>
    </Card>
  );
}

function ProblemsStep({ child, problems, setProblems, setError, onNext, onChanged }) {
  const confirm = useConfirm();
  const [once, adding] = useSingleFlight();
  const [desc, setDesc] = useState('');
  const [cat, setCat] = useState('');

  const add = () => once(async () => {
    if (!desc.trim()) return;
    setError('');
    if (!(await confirm({
      description: `This logs the problem on ${child.fullname}'s record.`,
      confirmLabel: 'Yes, log it',
      details: [['Problem', desc.trim()], ['Category', cat.trim()]],
    }))) return;
    try {
      const { data } = await api.post('/problems/', { child: child.id, description: desc.trim(), category: cat.trim() });
      setProblems([...problems, data]);
      setDesc(''); setCat('');
      if (onChanged) onChanged();
    } catch (err) {
      setError(JSON.stringify(err.response?.data || 'Could not log the problem.'));
    }
  });

  return (
    <Card eyebrow="Step 5" title="Problems encountered" padding="16px">
      <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: '0 0 14px' }}>
        Log the problems observed in {child.fullname} during this session (optional).
      </p>
      <div className="racco-pa-add">
        <Input value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="Problem description…" />
        <Input value={cat} onChange={(e) => setCat(e.target.value)} placeholder="Category (optional)" />
        <Button variant="secondary" onClick={add} disabled={!desc.trim() || adding} iconLeft={<Icon name="plus" size={16} />}>Add</Button>
      </div>
      {problems.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 8, marginBottom: 14 }}>
          {problems.map((p) => (
            <div key={p.id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '9px 12px', borderRadius: 'var(--radius-md)', background: 'var(--ink-50)', border: '1px solid var(--border)' }}>
              <Icon name="alert-triangle" size={15} style={{ color: 'var(--amber-500)' }} />
              <span style={{ flex: 1, fontSize: 13.5, color: 'var(--text-strong)' }}>{p.description}</span>
              {p.category && <Badge tone="neutral" size="sm">{p.category}</Badge>}
            </div>
          ))}
        </div>
      )}
      <div className="racco-pa-foot">
        <Button variant="primary" onClick={onNext} iconLeft={<Icon name="chevron-right" size={16} />}>Continue to review</Button>
      </div>
    </Card>
  );
}

/* The psychological report, on the Review step (owner, 21 Dec 2026). Optional
 * here - completing the pre-assessment never waits on it - but a psychologist
 * cannot close the case until one is on file (children/termination.py). The
 * upload is the shared UploadDrawer, so the check before filing is not copied.
 * The list is what the report endpoint lets this psychologist see. */
function PsychReportSection({ child }) {
  const [reports, setReports] = useState(null);
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const childId = child?.id;
  const load = () => {
    if (!childId) return Promise.resolve();
    return api.get('/report-files/', { params: { child: childId } })
      .then((r) => { setReports(Array.isArray(r.data) ? r.data : (r.data?.results || [])); setFailed(false); })
      .catch(() => setFailed(true));
  };
  useEffect(() => { setReports(null); load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [childId]);
  if (!childId) return null;
  return (
    <div style={{ marginBottom: 18 }}>
      <div className="racco-eyebrow" style={{ marginBottom: 8 }}>Psychological report</div>
      <p style={{ margin: '0 0 10px', fontSize: 12.5, color: 'var(--text-muted)' }}>
        Needed before the case can be closed. Optional for completing the pre-assessment.
      </p>
      {failed && <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>The reports could not be loaded.</Alert>}
      {reports && reports.length === 0 && (
        <p role="status" style={{ margin: '0 0 10px', fontSize: 13, color: 'var(--text-muted)' }}>No report uploaded yet.</p>
      )}
      {reports && reports.length > 0 && (
        <ul style={{ listStyle: 'none', margin: '0 0 10px', padding: 0, display: 'grid', gap: 6 }}>
          {reports.map((r) => (
            <li key={r.id} style={{ fontSize: 13, color: 'var(--text-strong)', display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <Icon name="file-text" size={15} />
              <span style={{ fontWeight: 700, overflowWrap: 'anywhere' }}>{r.original_filename || 'Report'}</span>
              <span style={{ color: 'var(--text-muted)', fontSize: 12.5 }}>{[r.author_name, shortDate(r.created_at)].filter(Boolean).join(' · ')}</span>
            </li>
          ))}
        </ul>
      )}
      <Button variant="secondary" onClick={() => setOpen(true)} iconLeft={<Icon name="upload" size={15} />}>Upload psychological report</Button>
      {open && <UploadDrawer kind="report" child={child} onClose={() => setOpen(false)} onUploaded={load} />}
    </div>
  );
}
