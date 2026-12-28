import { createPortal } from 'react-dom';
import { useEffect, useRef, useState } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { QRCodeSVG } from 'qrcode.react';
import api from '../api/client';
import { ageFrom, caseRef } from '../utils/child';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import { useConfirm } from '../context/ConfirmContext';
import { useAssistant } from '../context/AssistantContext';
import {
  Alert, Avatar, Badge, Button, Card, ConfirmDialog, FormField, Icon, iconBtn, LiveStatus, Menu, Modal, Note, PAGE, Select, Tabs,
} from '../ui';
import { useLayout } from '../context/LayoutContext';
import { readChildList } from '../utils/childList';
import ChildTimeline from './childpage/ChildTimeline';
import { timelineItems } from './childpage/timeline';
import ChildPager from './childpage/ChildPager';
import { SPECIAL_NEEDS, caseDate, reportTypeLabel } from '../config/caseData';
import { EVERY_ROLE, KEEPS_RECORDS, SEES_EVERY_RECORD, SOCIAL_WORK } from '../config/roles';
import { loadAll } from '../utils/load';
import { useOpenFromLink } from '../utils/links';
import { clock, exactDate, shortDate } from '../utils/time';
import PreAssessmentTracker from '../components/PreAssessmentTracker';
import { paProgressLabel, paProgressTone, paProgressDetail } from '../utils/preAssessment';
import { polishRemark, sendFeedback, getLatestBrief, generateBrief, getBriefFacts, summarizeDocument, confirmSummary } from '../api/assistant';
import AssistantAccessLog from '../components/AssistantAccessLog';
import BriefFacts from '../components/BriefFacts';
import ReportCheckNote from '../components/ReportCheckNote';
import ReportSeenBy from '../components/ReportSeenBy';
import UploadDrawer from '../components/UploadDrawer';
import CaseReferralList from '../components/CaseReferralList';
import { referrerLine } from '../config/referral';
import PsychReportPrint from '../components/PsychReportPrint';
import ReportViewer from '../components/ReportViewer';
import { useSingleFlight } from '../utils/singleFlight';
import './childpage.css';

// "In her own words" reads better than a label, but gender is blank=True on
// the model and must never render as an empty string.
function ownWordsTitle(child) {
  const g = String(child?.gender || '').toLowerCase();
  if (g.startsWith('f')) return 'In her own words';
  if (g.startsWith('m')) return 'In his own words';
  return "In the child's own words";
}

// What the brief modal's status line says, from where the brief has got to. The
// facts and the written part arrive separately, so one sentence covers both.
function briefStatus(brief, regenerating) {
  const facts = brief.factsFailed ? 'The facts could not be loaded.'
    : brief.facts ? 'Facts loaded.' : 'Loading the facts…';
  let written = '';
  if (brief.prose === 'loading' || (brief.prose === 'ready' && regenerating)) written = 'Drafting the brief…';
  else if (brief.prose === 'ready') written = 'Brief ready.';
  else if (brief.prose === 'unavailable' || brief.prose === 'failed') {
    written = `The brief could not be drafted: ${brief.reason || 'the assistant did not answer.'}`;
  } else if (brief.prose === 'not_offered') written = 'A written brief is not available on this deployment.';
  return written ? `${facts} ${written}` : facts;
}

const td = { padding: '10px 14px', fontSize: 14, color: 'var(--text-body)', whiteSpace: 'nowrap' };
const textarea = { width: '100%', resize: 'vertical', padding: '11px 13px', borderRadius: 'var(--radius-md)', border: '1px solid var(--border-strong)', fontFamily: 'var(--font-sans)', fontSize: 14, lineHeight: 1.55 };

export default function ChildProgressReport() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const toast = useToast();
  const confirm = useConfirm();
  const phone = useLayout().width < 640;
  const consentAsked = useRef(false); // ?tab=consent: show the consent record once the data is here
  // One write at a time on this page (a survey link, a remark, a result, a plan):
  // a second press while the first is going added the row twice.
  const [once, writing] = useSingleFlight();
  // False on a hosted deployment, where the server refuses every drafting
  // feature (the chatbot is unaffected). Above the early returns below: a hook
  // under `if (!data) return` crashed this page once already.
  const { drafting, brief: briefKind, enabled: assistantOn, openAssistant, setRecord } = useAssistant();
  const isPsych = user?.role_name === 'Psychologist';
  // Which brief this person gets (owner, 8 Oct 2026): the psychologist's is the
  // facts and a written brief; everyone else's is the case facts alone - the
  // social worker's with what to do next, worked out by plain rules - and
  // never asks for a written one. (A written case brief for the social worker
  // was tried and taken away on 12 Oct 2026.) The server says which; until it
  // answers, the role does.
  const caseBrief = (briefKind || (isPsych ? 'clinical' : 'case')) === 'case';
  const [data, setData] = useState(null);
  // Which section of the chart is showing. Every panel stays mounted — see
  // .racco-tabpanel in index.css for why the report still prints whole.
  const [tab, setTab] = useState('overview');
  // `?tab=voice` opens the survey tab, for a link that points at it. (The
  // social worker's "survey waiting" care gap used to; it was removed because
  // a social worker cannot start a survey.) Above the early returns, with the
  // other hooks.
  useOpenFromLink('tab', 'voice', () => setTab('voice'));
  // The case brief's "read the survey answers" step: the flagged words and
  // "Mark as read" are on Overview, which this page may have been left off.
  useOpenFromLink('tab', 'overview', () => setTab('overview'));
  useOpenFromLink('tab', 'consent', () => { setTab('overview'); consentAsked.current = true; });
  const [ackBusy, setAckBusy] = useState(null);
  const [remarkText, setRemarkText] = useState('');
  const [result, setResult] = useState(null); // add-result drawer
  const [plan, setPlan] = useState(null); // treatment plan drawer
  const [instruments, setInstruments] = useState([]);
  const [qr, setQr] = useState(null); // { token, url }
  const [surveyTemplates, setSurveyTemplates] = useState([]);
  const [openInterviews, setOpenInterviews] = useState({}); // interview id -> expanded?
  // Advancing a case is a clinical state change other screens key off, and there
  // is no undo button for it — so it is asked for, not just clicked. Declared up
  // here with the other state: everything below the early returns runs
  // conditionally, and a hook that only sometimes runs breaks the render.
  const [polishing, setPolishing] = useState(false);
  const [polishJob, setPolishJob] = useState(null); // { id, draft }
  // What the screen says about the assistant, besides the toasts. `polishOff`
  // is the server's own sentence when it answered 503 (switched off, runtime
  // down): the button stays grey with that sentence as its reason, for the rest
  // of the visit. `polishFailed` is any other refusal, kept beside the button
  // until the next try. `aiNote` is the one polite announcement for all of the
  // page's long waits (polish, summaries), so each wait is said once.
  const remarkBox = useRef(null);
  const [polishOff, setPolishOff] = useState('');
  const [polishFailed, setPolishFailed] = useState('');
  const [aiNote, setAiNote] = useState('');
  // The remark text as it stood before "Polish writing" overwrote it, so the
  // psychologist has a way back to their own words if the draft is worse.
  // Cleared once the remark is saved or the draft is reverted.
  const [preRemarkText, setPreRemarkText] = useState(null);
  // { childId, facts, factsFailed, prose: 'loading'|'ready'|'unavailable'|'failed'|'not_offered'|'none', draft, generatedAt, jobId }
  // ('none' is the case brief: it has no written part, so nothing is waited for.)
  // childId is the child it was opened for: a reply for any other child is
  // dropped, so a slow request cannot fill another child's modal.
  const [brief, setBrief] = useState(null);
  const [briefBusy, setBriefBusy] = useState(false);
  const [sessions, setSessions] = useState(null); // this child's sessions for the Timeline; 'failed' when they did not load
  const [pageFacts, setPageFacts] = useState(null); // brief facts for the key-facts block
  const [showAll, setShowAll] = useState(false); // the folded details
  // The child this page is on, for replies to compare against when they land;
  // the request counter, so a finished request can tell it is no longer the
  // latest one; and the prose request still running, if any, so reopening the
  // modal mid-draft waits for it instead of asking the model a second time.
  const currentChild = useRef(id);
  const briefSeq = useRef(0);
  const loadSeq = useRef(0); // the report request that may still write `data`
  const briefFlight = useRef(null); // { childId, seq }
  // Another child's route re-uses this component. Everything about the last
  // child's brief goes, and any request still out for it is orphaned.
  useEffect(() => {
    currentChild.current = id;
    // The last child's report must not stay on screen under this child's id,
    // and a reply still out for it is orphaned.
    loadSeq.current += 1;
    setData(null);
    setSummaryOff('');
    briefSeq.current += 1;
    briefFlight.current = null;
    setBrief(null);
    setBriefBusy(false);
    setPageFacts(null);
    setSessions(null);
    setShowAll(false);
    // A summary still being drafted for the last child must not open on this one.
    summaryAbort.current?.abort();
    summaryAbort.current = null;
    setSummaryRun(null);
    setSummaryProblem(null);
    setSummary(null);
    // Stepping to the next child must not carry the last one's words along.
    setRemarkText('');
    setPreRemarkText(null);
    setPolishJob(null);
    setPolishFailed('');
    setAiNote('');
    setResult(null);
    setPlan(null);
    setQr(null);
    setOpenInterviews({});
    setUpload(null);
    setViewing(null);
    setResolving(null);
    setReplacingReferral(null);
    setConfirmResummarize(null);
  }, [id]);
  useEffect(() => () => summaryAbort.current?.abort(), []);
  // `original` is the draft as the model wrote it: the modal is "edited" once
  // the text differs from it.
  const [summary, setSummary] = useState(null); // { kind, id, filename, text, original, confirmed, coverage }
  // The summary request that is out, and the controller that can end the wait.
  const [summaryRun, setSummaryRun] = useState(null); // { kind, id, filename }
  const summaryAbort = useRef(null);
  const summaryBusy = !!summaryRun;
  const [summaryProblem, setSummaryProblem] = useState(null); // { kind, id, text }
  const [summaryOff, setSummaryOff] = useState(''); // the server's sentence on a 503
  // Re-summarising an already-confirmed document destroys the psychologist's
  // own clinical text with no undo, so that path is asked for, not clicked.
  const [confirmResummarize, setConfirmResummarize] = useState(null); // { kind, id, filename }
  // Resolving a problem is one unlabelled tick in a row of them, and there is
  // no unresolve anywhere in this app - the watchlist entry simply goes quiet.
  // Cheap to ask, expensive to get wrong on the wrong row.
  const [resolving, setResolving] = useState(null); // the problem awaiting confirmation
  const [resolveBusy, setResolveBusy] = useState(false);
  // Filing a report or a referral from the record itself, rather than sending
  // the psychologist off to Results & Reports and leaving them there.
  const [upload, setUpload] = useState(null); // 'report' | 'case_referral'
  const [replacingReferral, setReplacingReferral] = useState(null); // the referral being swapped out
  const downloadReferral = async (f) => {
    try {
      const res = await api.get(`/case-referrals/${f.id}/download/`, { responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a'); a.href = url; a.download = f.original_filename || 'case-referral'; a.click();
      URL.revokeObjectURL(url);
    } catch { toast.error('Could not download the file.'); }
  };
  const [viewing, setViewing] = useState(null); // the report being read on screen
  const isStaffOrAdmin = KEEPS_RECORDS.includes(user?.role_name);
  // The ISA's log of who had the assistant read this record; nobody else sees it.
  const isAdmin = user?.role_name === 'Administrator';
  // Whoever may start a survey asks the invite endpoint which forms it may use.
  const canStartSurvey = EVERY_ROLE.includes(user?.role_name);

  // A reply lands only if it is the newest request and the page is still on the
  // child it was asked for. A call from a closure of an earlier child (a write
  // that finished after the route changed) does nothing, so it cannot orphan
  // the newer child's own load either.
  // The key facts the report payload cannot carry (next session, who was
  // asked or declined): the same scoped, model-free endpoint the brief reads.
  // Re-read with every report load so the next step and the facts agree with it.
  const loadFacts = (forId) => getBriefFacts(forId)
    .then((f) => { if (currentChild.current === forId && forId === id) setPageFacts(f); })
    .catch(() => {}); // the page is whole without it

  // The calendar's own rows for this child: the server decides which this
  // account may read (a psychologist's own sessions only).
  const loadSessions = (forId, current) => api.get(`/appointments/?child=${forId}`)
    .then((r) => { if (current()) setSessions(r.data || []); })
    .catch(() => { if (current()) setSessions('failed'); });

  const load = () => {
    const forId = id;
    if (currentChild.current !== forId) return Promise.resolve();
    const seq = ++loadSeq.current;
    const current = () => seq === loadSeq.current && currentChild.current === forId;
    loadFacts(forId);
    loadSessions(forId, current);
    return api.get(`/reports/child/${forId}/`)
      .then((r) => { if (current()) setData(r.data); })
      .catch(() => { if (current()) setData('error'); });
  };

  // The assistant panel shows this record; the API sends it no name. `data` is
  // still the last child's until the new one arrives (this component is re-used
  // between routes).
  const dataIsThisChild = !!data && data !== 'error' && String(data.child?.id) === String(id);
  useEffect(() => {
    if (dataIsThisChild) setRecord({ id: data.child.id, name: data.child.fullname });
  }, [dataIsThisChild, data, setRecord]);


  const resolveProblem = async () => {
    setResolveBusy(true);
    try {
      await api.patch(`/problems/${resolving.id}/`, { resolved: true });
      setResolving(null);
      load();
    } catch { toast.error('Could not update.'); }
    finally { setResolveBusy(false); }
  };

  const acknowledgeFlag = async (flagId) => {
    // It leaves the list of flags waiting for someone, so it is asked.
    if (!(await confirm({
      description: 'This marks the flag as read by you. It stays on the record, but no longer waits for anyone.',
      confirmLabel: 'Yes, mark it read',
    }))) return;
    setAckBusy(flagId);
    try {
      await api.post(`/self-report-flags/${flagId}/acknowledge/`, {});
      await load();
    } catch {
      toast.error('Could not mark that as read.');
    }
    setAckBusy(null);
  };
  useEffect(() => {
    setPageFacts(null); // another child's facts are not this child's
    load();
    /* eslint-disable-next-line */
  }, [id]);
  // The report's own load above renders a real error state. These two are
  // additive - they fill the instrument picker and the opinionnaire list -
  // and a failure leaves those controls looking empty rather than broken.
  useEffect(() => {
    setSurveyTemplates([]); // another child's forms are not this child's
    loadAll(toast, [
      isPsych && (() => api.get('/instruments/').then((r) => setInstruments(r.data))),
      // Not /form-templates/, which a social worker may not read: the invite
      // endpoint answers with the forms this child's survey may use.
      canStartSurvey && (() => api.get(`/opinionnaire-invites/templates/?child=${id}`)
        .then((r) => setSurveyTemplates(r.data))),
    ], 'Some options on this page could not load. Refresh to try again.');
  }, [isPsych, canStartSurvey, id, toast]);

  useEffect(() => {
    if (!consentAsked.current || !dataIsThisChild) return;
    consentAsked.current = false;
    const el = document.getElementById('child-consent');
    el?.scrollIntoView({ block: 'center' });
    el?.focus({ preventScroll: true });
  }, [dataIsThisChild, tab]);

  // A tab opened from inside the page brings the strip into view, and the
  // keyboard to it: the button pressed may be gone with its own tab.
  const tabStrip = useRef(null);
  const showTab = (key) => {
    setTab(key);
    requestAnimationFrame(() => {
      tabStrip.current?.scrollIntoView({ block: 'start' });
      tabStrip.current?.querySelector('[aria-current]')?.focus({ preventScroll: true });
    });
  };
  // On a narrow screen the strip scrolls sideways; the open tab stays in sight.
  useEffect(() => {
    const strip = tabStrip.current;
    const on = strip?.querySelector('[aria-current]');
    if (!on) return;
    const s = strip.getBoundingClientRect();
    const r = on.getBoundingClientRect();
    if (r.left < s.left) strip.scrollLeft += r.left - s.left - 14;
    else if (r.right > s.right) strip.scrollLeft += r.right - s.right + 14;
  }, [tab, dataIsThisChild]);

  const bar = (onGo, settled) => (
    <div className="racco-no-print racco-cp-bar">
      <button type="button" className="racco-btn racco-cp-back" onClick={() => navigate('/children')}>
        <Icon name="arrow-left" size={16} />All records
      </button>
      <ChildPager ids={readChildList()} id={Number(id)} onGo={onGo} settled={settled} />
    </div>
  );
  const goTo = (nextId) => navigate(`/report/child/${nextId}`);
  // The last child's report is still held for one render after the address changes.
  if (!dataIsThisChild) {
    const failed = data === 'error';
    return (
      <div style={PAGE}>
        <div className="racco-glass racco-cp-hero racco-cp-hero-box">
          {bar(goTo, failed)}
          <h1 className="racco-sr-only">Child record</h1>
          <div className="racco-cp-wait" role={failed ? 'alert' : 'status'}>
            {failed ? (
              <>
                <Icon name="alert-triangle" size={20} style={{ color: 'var(--red-700)' }} />
                <span style={{ flex: 1, minWidth: 180 }}>This report is unavailable. The record may have moved to someone else, or the connection dropped.</span>
                <Button variant="secondary" size="sm" onClick={() => { setData(null); load(); }}>Try again</Button>
              </>
            ) : 'Loading report…'}
          </div>
        </div>
      </div>
    );
  }

  const { child } = data;
  const canWrite = isPsych && String(child.psychologist) === String(user?.id);
  const canAdvance = canWrite || user?.role_name === 'Administrator';
  // A summary is written onto the document, so it follows the document's own
  // write rule (assistant/views.py _DOC_KINDS): a report is its psychologist's
  // or an administrator's, a referral a social worker's or an administrator's.
  // Offered to anyone else, "Re-summarise" replaced another person's confirmed
  // summary for good. And only where this deployment drafts at all.
  const canSummariseReport = canAdvance && drafting;
  const canSummariseReferral = isStaffOrAdmin && drafting;
  const activePlan = (data.treatment_plans || []).find((p) => p.status === 'active') || (data.treatment_plans || [])[0];

  // Sessions cannot be booked without the social worker's referral on file —
  // enforced in the booking endpoint, so the button must not pretend otherwise.
  const hasReferral = (data.case_referrals || []).length > 0;

  const age = ageFrom(child.birth_date);
  const unreviewedFlags = (data.self_report_flags || []).filter((f) => !f.is_reviewed).length;
  const subLine = [age != null ? `${age} years` : null, child.case_type].filter(Boolean).join(' · ');
  const showsSW = SEES_EVERY_RECORD.includes(user?.role_name);
  const psy = pageFacts?.psychologist;
  const nextSession = pageFacts?.next_session;
  const nextStep = (pageFacts?.next_steps || [])[0] || null;
  const latestReferral = (data.case_referrals || [])[0];

  /* The counts are the point of the tab strip: it says how much is behind
   * each section before you spend a click finding out. */
  const timeline = timelineItems(data, Array.isArray(sessions) ? sessions : []);
  const chartTabs = [
    { id: 'overview', label: 'Overview' },
    { id: 'timeline', label: 'Timeline', count: timeline.length || undefined },
    { id: 'interviews', label: 'Interviews', count: (data.interviews || []).length || undefined },
    { id: 'instruments', label: 'Results & reports', count: ((data.result_entries || []).length + (data.reports || []).length) || undefined },
    { id: 'remarks', label: 'Remarks', count: (data.remarks || []).length || undefined },
    { id: 'voice', label: "Child's voice", count: (data.opinionnaires || []).length || undefined },
    { id: 'casework', label: 'Casework', count: (data.case_referrals || []).length || undefined },
    ...(isAdmin ? [{ id: 'assistant', label: 'Assistant log' }] : []),
  ];

  const row = (k, v) => ({ k, v });
  const detailGroups = [
    ['Identity', [
      row('Case reference', caseRef(child.id)),
      row('Age / date of birth or given date of birth', [age != null ? `${age} years` : null, shortDate(child.birth_date)].filter(Boolean).join(' · ')),
      ...(child.alias ? [row('Alias', child.alias)] : []),
      row('Gender', child.gender),
      row('Case type', child.case_type),
      row('Category', child.case_category),
      row('Legal status', child.legal_status),
      ...(child.legal_status && child.legal_status_date ? [row('Date issued', shortDate(child.legal_status_date))] : []),
    ]],
    ['Care', [
      row('Health condition', child.health_condition === SPECIAL_NEEDS && child.special_needs ? `${child.health_condition}: ${child.special_needs}` : child.health_condition),
      row('Current whereabouts', child.current_placement),
      row('Educational placement', child.education_level),
    ]],
    ['People', [row('Assigned psychologist', child.psychologist_name)]],
    ['Address & dates', [
      row('Address', [[child.house_number, child.street].filter(Boolean).join(' '), child.barangay, child.municipality, child.province].filter(Boolean).join(', ')),
      row(caseDate(child)[0], shortDate(caseDate(child)[1])),
    ]],
  ].map(([h, rows]) => [h, [...rows.filter((r) => r.v), ...rows.filter((r) => !r.v)]]);
  // Medical notes and Recommendation left the record form on 21 Dec 2026. What
  // a record already holds stays readable here, and is never edited.
  const oldFormRows = [row('Medical notes', child.medical_notes), row('Recommendation', child.recommendation)].filter((r) => r.v);
  if (oldFormRows.length) detailGroups.push(['From the old form', oldFormRows]);

  /* The forms come from /opinionnaire-invites/templates/ (shared ones, the
   * child's psychologist's, and the viewer's own), so a social worker, who
   * cannot read /form-templates/, can start a survey too. An empty list
   * names who can fix it by role.
   */
  const createInvite = () => once(async () => {
    const tpl = surveyTemplates[0];
    if (!tpl) {
      toast.error(SOCIAL_WORK.includes(user?.role_name)
        ? 'No self-report template is set up yet. Ask the ISA to add one under Pre-Assessment Instruments.'
        : 'Create a Self-Report (Government Form) template under Pre-Assessment Instruments first.');
      return;
    }
    if (!(await confirm({
      description: `This creates a QR survey link for ${child.fullname}. Anyone holding the link can answer it until it is used.`,
      confirmLabel: 'Yes, create the link',
      details: [['Form', tpl.title]],
    }))) return;
    try {
      const { data: inv } = await api.post('/opinionnaire-invites/', { child: Number(id), template: tpl.id });
      if (currentChild.current !== id) return; // never one child's link on another's page
      setQr({ token: inv.token, url: `${window.location.origin}/survey/${inv.token}`, title: tpl.title });
      load();
    } catch (err) { toast.error(JSON.stringify(err.response?.data || 'Could not create the survey link.')); }
  });

  // Puts the cursor in the remark box once the draft is in it, unless the person
  // has gone elsewhere: on another tab the box is not on screen, and under a
  // dialog it is not theirs to take focus from.
  const focusRemarkBox = () => {
    const box = remarkBox.current;
    if (!box || box.offsetParent === null || document.querySelector('[aria-modal="true"]')) return;
    box.focus();
    box.setSelectionRange(box.value.length, box.value.length);
  };

  const polish = async () => {
    const raw = remarkText.trim();
    // A second press while the first is out would send the same words twice.
    if (!raw || polishing) return;
    setPolishing(true);
    setPolishFailed('');
    setAiNote('Polishing your remark… this can take up to a minute.');
    const forId = id;
    try {
      const { draft, job_id } = await polishRemark(raw);
      if (currentChild.current !== forId) return;
      setPreRemarkText(remarkText);
      setRemarkText(draft);
      setPolishJob({ id: job_id, draft });
      setAiNote("Polished draft in place. 'Revert to my text' restores what you wrote.");
      requestAnimationFrame(focusRemarkBox);
    } catch (err) {
      if (currentChild.current !== forId) return;
      // 503 means the assistant is off or the runtime is down. That is a normal
      // state, not an error the psychologist caused: the server's sentence is
      // kept beside the button, which stays grey, and no alert is raised. A 422
      // means the draft came back in the wrong language and was rejected rather
      // than shown - the server explains why, so its message is shown rather
      // than a generic one, beside the button and in an alert.
      const detail = err.response?.data?.detail;
      if (err.response?.status === 503) {
        const sentence = typeof detail === 'string' && detail ? detail : 'The writing assistant is unavailable right now.';
        setPolishOff(sentence);
        setAiNote(sentence);
      } else {
        const sentence = typeof detail === 'string' && detail ? detail : 'Could not polish the remark.';
        setPolishFailed(sentence);
        setAiNote('');
        toast.error(sentence);
      }
      // The button was the last thing pressed; put the keyboard back on it.
      requestAnimationFrame(() => {
        const btn = document.getElementById('polish-remark-btn');
        if (btn && (document.activeElement === document.body || document.activeElement === btn)) btn.focus();
      });
    } finally {
      setPolishing(false);
    }
  };

  const revertPolish = () => {
    if (preRemarkText !== null) setRemarkText(preRemarkText);
    if (polishJob) sendFeedback(polishJob.id, 'discarded').catch(() => {});
    setPolishJob(null);
    setPreRemarkText(null);
    setAiNote('Your own text is back.');
    // The button that was pressed leaves with the draft; the keyboard goes to the text.
    requestAnimationFrame(focusRemarkBox);
  };

  // The facts are queries, and a failed one can be asked again from the modal.
  const loadBriefFacts = (childId) => {
    const mine = (b) => (b && b.childId === childId ? b : null);
    return getBriefFacts(childId)
      .then((facts) => setBrief((b) => (mine(b) ? { ...b, facts, factsFailed: false } : b)))
      .catch(() => setBrief((b) => (mine(b) ? { ...b, factsFailed: !b.facts } : b)));
  };
  const retryBriefFacts = () => {
    setBrief((b) => (b ? { ...b, factsFailed: false } : b));
    loadBriefFacts(id);
  };

  // "Their words are on the Overview tab" is a button: it closes the brief and
  // shows that tab, with the keyboard on the child's words.
  const openOverviewWords = () => {
    setBrief(null);
    setTab('overview');
    setTimeout(() => document.getElementById('child-own-words')?.focus(), 0);
  };

  const openBrief = async ({ regenerate = false } = {}) => {
    const childId = id;
    // Replies below belong to this child only.
    const mine = (b) => (b && b.childId === childId ? b : null);
    const stale = () => currentChild.current !== childId;
    const flying = briefFlight.current && briefFlight.current.childId === childId;
    // Opens at once with the facts: they are queries and arrive in well under
    // a second, while the prose can take a minute or not come at all (the
    // assistant off, or a hosted deployment, where drafting is refused).
    if (!regenerate) {
      setBrief((b) => ({
        childId,
        facts: mine(b)?.facts ?? null,
        factsFailed: false,
        // A draft still being written for this child fills the modal when it
        // lands; nothing else is asked of the model.
        prose: caseBrief ? 'none' : drafting ? 'loading' : 'not_offered',
      }));
    }
    loadBriefFacts(childId);
    // Where the deployment does not draft, or the reader is not the child's
    // psychologist, the facts are all there is: the prose is not requested at
    // all, so nothing is refused and nothing is audited as a failed job.
    if (caseBrief || !drafting) return;
    if (!regenerate && flying) return;
    const seq = briefSeq.current + 1;
    briefSeq.current = seq;
    briefFlight.current = { childId, seq };
    // Whatever was said about the last attempt is not about this one.
    if (regenerate) setBrief((b) => (mine(b) ? { ...b, regenReason: '', regenOff: false } : b));
    setBriefBusy(true);
    try {
      const data = regenerate
        ? await generateBrief(childId)
        : await getLatestBrief(childId).catch((err) => {
            // 404 just means nothing was drafted today — fall back to the slow path.
            if (err.response?.status === 404) return generateBrief(childId);
            throw err;
          });
      // `mine` throughout: closed while the prose was drafting stays closed,
      // and a draft for another child is never shown.
      setBrief((b) => (mine(b) ? { ...b, prose: 'ready', draft: data.draft, generatedAt: data.generated_at, jobId: data.job_id, regenReason: '', regenOff: false } : b));
    } catch (err) {
      if (stale()) return;
      const unavailable = err.response?.status === 503;
      // The server's own sentence, kept in the modal for as long as it is open.
      const detail = err.response?.data?.detail;
      const reason = typeof detail === 'string' ? detail : '';
      if (regenerate) {
        // The draft already on screen stays, as it always did; why the new one
        // did not come is said beside Regenerate. A 503 is a normal state and
        // raises no alert - the sentence and the grey button are the answer.
        if (!unavailable) toast.error(reason || 'Could not prepare the brief.');
        // Unless the modal was closed and reopened meanwhile: it is waiting on
        // this very request, and must not be left saying "drafting".
        setBrief((b) => (mine(b) && b.prose === 'loading'
          ? { ...b, prose: unavailable ? 'unavailable' : 'failed', reason }
          : mine(b) ? { ...b, regenReason: reason || 'Could not prepare the brief.', regenOff: unavailable } : b));
      } else {
        setBrief((b) => (mine(b) ? { ...b, prose: unavailable ? 'unavailable' : 'failed', reason } : b));
      }
    } finally {
      // Only the latest request may clear these: an old one finishing must
      // not unlock the button, or forget a newer draft, for a newer request.
      if (briefSeq.current === seq) {
        briefFlight.current = null;
        setBriefBusy(false);
      }
    }
  };

  const draftSummary = async (kind, docId, filename) => {
    if (summaryAbort.current) return;
    const name = filename || 'this document';
    const controller = new AbortController();
    summaryAbort.current = controller;
    setSummaryRun({ kind, id: docId, filename: name });
    setSummaryProblem(null);
    setAiNote(`Summarising ${name}… this can take up to a minute.`);
    try {
      // Cancel ends the wait on this screen, nothing more: the server has the
      // document and finishes the summary, and writes its job to the log, whether
      // or not anybody is still listening. Nothing here can take a call back
      // from the model once it has been sent.
      const { draft, coverage } = await summarizeDocument(kind, docId, { signal: controller.signal });
      setSummary({ kind, id: docId, filename: name, text: draft, original: draft, confirmed: false, coverage });
      setAiNote(`Summary draft of ${name} is ready to review.`);
    } catch (err) {
      if (controller.signal.aborted) {
        // 'cancel' is the Cancel button; leaving the page aborts with no reason given.
        if (controller.signal.reason === 'cancel') setAiNote(`Summary of ${name} cancelled.`);
        return;
      }
      const detail = err.response?.data?.detail;
      const sentence = typeof detail === 'string' && detail ? detail : '';
      // Somebody else changed the summary: show what is saved now.
      if (err.response?.status === 409) load();
      if (err.response?.status === 503) {
        // A normal state: the sentence stays beside the buttons, which stay grey.
        const off = sentence || 'The assistant is unavailable right now.';
        setSummaryOff(off);
        setAiNote(off);
      } else {
        const text = sentence || 'Could not summarise this document.';
        setSummaryProblem({ kind, id: docId, text });
        setAiNote('');
        toast.error(text);
      }
    } finally {
      if (summaryAbort.current === controller) {
        summaryAbort.current = null;
        setSummaryRun(null);
      }
    }
  };

  const cancelSummary = () => summaryAbort.current?.abort('cancel');
  const summaryEdited = !!summary && summary.text !== summary.original;

  // Closing the summary: an edited draft is not thrown away without asking. The
  // modal sends Escape, the backdrop, its close button and Cancel here.
  const closeSummary = async () => {
    if (summary && summary.text !== summary.original) {
      if (!(await confirm({
        title: 'Discard your edits?',
        description: `Your changes to the summary of "${summary.filename}" are not saved. Closing now throws them away.`,
        confirmLabel: 'Yes, discard my edits',
        cancelLabel: 'Keep editing',
        tone: 'danger',
      }))) return;
    }
    setSummary(null);
  };

  const saveSummary = async () => {
    if (!(await confirm({
      description: 'This saves the summary, as you have left it, beside the document for everyone who can read it.',
      confirmLabel: 'Yes, save the summary',
    }))) return;
    try {
      await confirmSummary(summary.kind, summary.id, summary.text);
      setSummary(null); load(); toast.success('Summary confirmed');
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not confirm the summary.');
    }
  };

  // One document's AI summary: its button, and the sentence under the file name
  // that says what is happening or why it cannot. The button names its file, so
  // a list of them is not a list of identical "AI summary"s. Only the one that
  // is running changes (it says what it is summarising, and gets a Cancel);
  // the others wait for it, because the model does one thing at a time, and
  // the sentence on the running row says so.
  const summaryRunning = (kind, f) => !!summaryRun && summaryRun.kind === kind && summaryRun.id === f.id;
  const summaryControls = (kind, f) => {
    const name = f.original_filename || 'this document';
    const running = summaryRunning(kind, f);
    return (
      <>
        <Button variant="ghost" size="sm" className="racco-no-print"
                // The running button keeps the keyboard (aria-disabled, not disabled).
                disabled={(summaryBusy && !running) || !!summaryOff}
                aria-disabled={running || undefined}
                aria-label={running ? `Summarising ${name}…` : f.ai_summary ? `Re-summarise ${name}` : `AI summary of ${name}`}
                aria-describedby={summaryOff || running ? `summary-note-${kind}-${f.id}` : undefined}
                style={running ? { maxWidth: 300, cursor: 'progress', opacity: 0.8 } : undefined}
                onClick={() => {
                  if (running) return;
                  if (f.ai_summary_confirmed) setConfirmResummarize({ kind, id: f.id, filename: f.original_filename });
                  else draftSummary(kind, f.id, f.original_filename);
                }}>
          {running
            ? <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>Summarising {name}…</span>
            : f.ai_summary ? 'Re-summarise' : 'AI summary'}
        </Button>
        {running && (
          <Button variant="secondary" size="sm" className="racco-no-print" onClick={cancelSummary}
                  aria-label={`Cancel the summary of ${name}`}>
            Cancel
          </Button>
        )}
      </>
    );
  };
  const summaryNote = (kind, f) => {
    const running = summaryRunning(kind, f);
    const problem = summaryProblem && summaryProblem.kind === kind && summaryProblem.id === f.id;
    if (!running && !problem && !summaryOff) return null;
    return (
      <div id={`summary-note-${kind}-${f.id}`} className="racco-no-print"
           style={{ marginTop: 6, fontSize: 12.5, lineHeight: 1.45, fontWeight: 600, color: problem && !running ? 'var(--red-700)' : 'var(--text-muted)' }}>
        {running ? 'This can take up to a minute. The other summary buttons wait for it.'
          : problem ? summaryProblem.text
            : `AI summary unavailable: ${summaryOff}`}
      </div>
    );
  };

  const addRemark = () => once(async () => {
    if (!remarkText.trim()) return;
    const saved = remarkText.trim();
    if (!(await confirm({
      description: `This adds the remark to ${child.fullname}'s record, under your name and today's date.`,
      confirmLabel: 'Yes, add the remark',
    }))) return;
    try {
      await api.post('/remarks/', { child: Number(id), text: saved });
      if (polishJob) {
        // Accepted if the saved text is the draft verbatim, else edited.
        const outcome = saved === polishJob.draft.trim() ? 'accepted' : 'edited';
        sendFeedback(polishJob.id, outcome).catch(() => {});
        setPolishJob(null);
      }
      toast.success('Remark added');
      if (currentChild.current !== id) return; // the next child's box may hold new words
      setPreRemarkText(null);
      setRemarkText(''); load();
    } catch (err) { toast.error(err.response?.data?.detail || 'Could not add the remark.'); }
  });

  const saveResult = () => once(async () => {
    if (!(await confirm({
      description: `This saves the result entry on ${child.fullname}'s record.`,
      confirmLabel: 'Yes, save the entry',
      details: [['Classification', result.classification]],
    }))) return;
    try {
      await api.post('/result-entries/', {
        child: Number(id), instrument: result.instrument || null,
        summary: result.summary, classification: result.classification,
        baseline_category: result.baseline_category || '',
      });
      toast.success('Result entry saved');
      if (currentChild.current !== id) return;
      setResult(null); load();
    } catch (err) { toast.error(JSON.stringify(err.response?.data || 'Could not save.')); }
  });

  const savePlan = () => once(async () => {
    if (!(await confirm({
      description: plan.id ? `This saves your changes to ${child.fullname}'s treatment plan.`
        : `This starts a treatment plan for ${child.fullname}.`,
      confirmLabel: 'Yes, save the plan',
      details: [['Review date', shortDate(plan.review_date)]],
    }))) return;
    try {
      if (plan.id) await api.patch(`/treatment-plans/${plan.id}/`, { objectives: plan.objectives, interventions: plan.interventions, status: plan.status, review_date: plan.review_date || null });
      else await api.post('/treatment-plans/', { child: Number(id), objectives: plan.objectives, interventions: plan.interventions, review_date: plan.review_date || null });
      toast.success('Treatment plan saved');
      if (currentChild.current !== id) return;
      setPlan(null); load();
    } catch (err) { toast.error(JSON.stringify(err.response?.data || 'Could not save.')); }
  });

  const printPage = () => window.print();

  const download = async (f) => {
    try {
      const res = await api.get(`/report-files/${f.id}/download/`, { responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a'); a.href = url; a.download = f.original_filename || 'report'; a.click();
      URL.revokeObjectURL(url);
    } catch { toast.error('Could not download the file.'); }
  };

  // On a phone one button stands out and the rest sit under More.
  const canBook = child.status === 'active';
  const bookIsMain = canBook && hasReferral && (isStaffOrAdmin || canWrite);
  const briefLabel = briefBusy ? 'Preparing…' : caseBrief ? 'Case brief' : 'Pre-session brief';
  const askAssistant = () => openAssistant({ child: { id: child.id, name: child.fullname } });
  const book = () => navigate(`/schedule?book=1&child=${child.id}`);
  const noReferralWhy = 'A case referral has to be on file before sessions can be booked.';
  const briefButton = (variant) => (
    // Stays where drafting is off: the facts need no model. A social worker's
    // and the ISA's is the case brief, facts only.
    <Button variant={variant} onClick={() => openBrief()} iconLeft={<Icon name="sparkles" size={17} />}>{briefLabel}</Button>
  );
  const bookButton = (variant) => (
    <Button variant={variant} disabled={!hasReferral} onClick={book}
      title={hasReferral ? 'Book a session for this child' : noReferralWhy}
      iconLeft={<Icon name="calendar-plus" size={17} />}>
      Book appointment
    </Button>
  );
  const actions = phone ? (
    <>
      {bookIsMain ? bookButton('primary') : briefButton('primary')}
      <Menu
        label="More actions" size={44}
        trigger={<Icon name="more-horizontal" size={20} />}
        items={[
          ...(bookIsMain ? [{ id: 'brief', label: briefLabel, icon: 'sparkles', onSelect: () => openBrief() }] : []),
          ...(assistantOn ? [{ id: 'ask', label: 'Ask about this child', icon: 'message-square', onSelect: askAssistant }] : []),
          { id: 'print', label: 'Print', icon: 'printer', onSelect: printPage },
          ...(!bookIsMain && canBook ? [{ id: 'book', label: 'Book appointment', icon: 'calendar-plus', disabled: !hasReferral, hint: hasReferral ? undefined : noReferralWhy, onSelect: book }] : []),
        ]}
      />
    </>
  ) : (
    <>
      {briefButton('secondary')}
      {/* Opens the assistant with chips for THIS child and nothing typed: the
          chips look the child up by number with no model, so the child's name
          never leaves the system. */}
      {assistantOn && (
        <Button variant="secondary" onClick={askAssistant} title="Ask the assistant about this child"
          iconLeft={<Icon name="message-square" size={17} />}>
          Ask about this child
        </Button>
      )}
      <Button variant="secondary" onClick={printPage} title="Print this child's psychological report"
        iconLeft={<Icon name="printer" size={17} />}>
        Print
      </Button>
      {/* The link carries the child, so the booking form opens knowing who. */}
      {canBook && bookButton('secondary')}
    </>
  );

  const stepTo = async (nextId) => {
    if (remarkText.trim() && !(await confirm({
      title: 'Leave the remark unsaved?',
      description: 'The remark you typed for this child has not been added. It will be lost.',
      confirmLabel: 'Yes, leave it', cancelLabel: 'Keep editing', tone: 'warning',
    }))) return;
    goTo(nextId);
  };

  return (
    <div style={PAGE} className="racco-print-area racco-psych-print-root">
      {/* The page's one polite announcement for the assistant's long waits:
          polishing, summarising, and how each ended. Always mounted. */}
      <LiveStatus text={aiNote} />
      {/* What Print puts on paper: the psychological report, not this screen
          (index.css hides the page's other children when printing). */}
      <PsychReportPrint data={data} />
      {/* One card: who this child is, the four facts, the next step, then the
          tabs, so the tabs sit directly on what they switch. */}
      <div className="racco-glass racco-cp-hero racco-cp-hero-box">
        {bar(stepTo, true)}

        <div className="racco-cp-head">
          <Avatar name={child.fullname} size={phone ? 48 : 62} style={{ alignSelf: 'flex-start' }} />
          <div style={{ flex: 1, minWidth: phone ? 0 : 240 }}>
            <h1 className="racco-cp-name">{child.fullname}</h1>
            <div className="racco-cp-sub">
              <span className="racco-mono">{caseRef(child.id)}</span>{subLine ? ` · ${subLine}` : ''}
            </div>
            {showsSW && (
              <div className="racco-cp-sw">Social worker: {child.social_worker_name || 'none yet'}</div>
            )}
            <div className="racco-cp-chips">
              <Badge tone={child.status === 'active' ? 'success' : 'neutral'} size="md" dot>
                {child.status === 'active' ? 'Active' : 'Archived (Terminated)'}
              </Badge>
              {unreviewedFlags > 0 && (
                <Badge tone="danger" size="md">
                  {unreviewedFlags} self-report answer{unreviewedFlags === 1 ? '' : 's'} to read
                </Badge>
              )}
              {!child.psychologist_name && child.status === 'active' && (
                <Badge tone="warning" size="md">No assigned psychologist</Badge>
              )}
              {/* A status, not a button: where the psychologist is in the
                  pre-assessment wizard. Its own line, so it is never cut. */}
              <span role="status" className="racco-cp-pa">
                <Badge tone={paProgressTone(child.pre_assessment_progress)} size="md" dot style={{ whiteSpace: 'normal', textAlign: 'left', height: 'auto', lineHeight: 1.3 }}>
                  Pre-assessment: {paProgressLabel(child.pre_assessment_progress)}
                </Badge>
                {paProgressDetail(child.pre_assessment_progress) && (
                  <span className="racco-cp-pa-step">{paProgressDetail(child.pre_assessment_progress)}</span>
                )}
              </span>
            </div>
          </div>
          <div className="racco-cp-actions racco-no-print">{actions}</div>
        </div>

      <div className="racco-cp-facts racco-no-print" role="group" aria-label="Key facts">
        <div className="racco-cp-fact">
          <span className="racco-cp-flabel">Psychologist</span>
          <span className="racco-cp-fmain">
            {child.psychologist_name
              || (psy?.state === 'asked' ? `Waiting for ${psy.name} to accept`
                : psy?.state === 'declined' ? `${psy.name} declined`
                : 'None yet')}
          </span>
          {!child.psychologist_name && psy?.state === 'asked' && (
            <span className="racco-cp-fsub">Asked {psy.days_ago === 0 ? 'today' : `${psy.days_ago} day${psy.days_ago === 1 ? '' : 's'} ago`}</span>
          )}
          {!child.psychologist_name && psy?.state === 'declined' && psy.reason && (
            <span className="racco-cp-fsub">&ldquo;{psy.reason}&rdquo;</span>
          )}
        </div>
        <div className="racco-cp-fact">
          <span className="racco-cp-flabel">Next session</span>
          <span className={`racco-cp-fmain${pageFacts ? '' : ' racco-cp-empty'}`}>
            {nextSession ? exactDate(nextSession.start) : pageFacts ? 'None booked' : 'See the calendar'}
          </span>
          {nextSession?.purpose && <span className="racco-cp-fsub">{nextSession.purpose}</span>}
          <Button variant="ghost" size="sm" onClick={() => navigate('/schedule')}>Open the calendar</Button>
        </div>
        <div className="racco-cp-fact">
          <span className="racco-cp-flabel">Case referral</span>
          <span className="racco-cp-fmain">{hasReferral ? 'On file' : 'Not on file yet'}</span>
          {latestReferral && (
            <span className="racco-cp-fsub racco-cp-fsub-file">
              {(latestReferral.kind === 'typed'
                ? [`Referred by ${referrerLine(latestReferral)}`, latestReferral.referred_on ? shortDate(latestReferral.referred_on) : '', latestReferral.uploaded_by_name]
                : [latestReferral.original_filename || latestReferral.filename, latestReferral.uploaded_by_name, shortDate(latestReferral.created_at)]
              ).filter(Boolean).join(' · ')}
            </span>
          )}
          {child.referral_source && <span className="racco-cp-fsub">Referral Source: {child.referral_source}</span>}
          {!hasReferral && isStaffOrAdmin && child.status === 'active' && (
            <Button variant="secondary" size="sm" onClick={() => setUpload('case_referral')}>Add case referral</Button>
          )}
          <Button variant="ghost" size="sm" onClick={() => showTab('casework')}>Open in Casework</Button>
        </div>
        <div className="racco-cp-fact">
          <span className="racco-cp-flabel">Social worker</span>
          <span className="racco-cp-fmain">{child.social_worker_name || 'No social worker yet'}</span>
        </div>
      </div>

      {nextStep && (
        <section className="racco-cp-next racco-no-print" aria-labelledby="cp-next-h">
          <Icon name="info" size={20} style={{ color: 'var(--blue-600)', flex: 'none' }} />
          <div style={{ flex: 1, minWidth: 180 }}>
            <h2 id="cp-next-h" className="racco-cp-next-h">What to do next</h2>
            <div className="racco-cp-next-text">{nextStep.text}</div>
          </div>
          {nextStep.link && <Button variant="primary" size="sm" onClick={() => navigate(nextStep.link)}>Go there</Button>}
        </section>
      )}

        <div ref={tabStrip} className="racco-no-print racco-cp-tabs">
          <Tabs tabs={chartTabs} active={tab} onChange={setTab} style={{ borderBottom: 'none' }} />
        </div>
      </div>

      <div className="racco-stack racco-tabpanel" hidden={tab !== 'overview'}>
        <Card title="Details" padding="0">
          <div style={{ padding: '6px 15px' }}>
            <button
              type="button" className="racco-btn racco-cp-toggle"
              aria-expanded={showAll} aria-controls="cp-details"
              onClick={() => setShowAll((v) => !v)}
            >
              <Icon name="chevron-down" size={16} style={{ transform: showAll ? 'rotate(180deg)' : 'none', transition: 'transform var(--dur-base) var(--ease-out)' }} />
              {showAll ? 'Hide details' : 'Show all details'}
            </button>
            {showAll && (
              <div id="cp-details">
                {detailGroups.map(([h, rows], gi) => (
                  <div key={h} role="group" aria-labelledby={`cp-g${gi}`} style={{ marginTop: 10 }}>
                    <h3 id={`cp-g${gi}`} className="racco-cp-h">{h}</h3>
                    {rows.map((f) => (
                      <div key={f.k} className="racco-cp-row">
                        <span className="racco-cp-label">{f.k}</span>
                        <span className={`racco-cp-value${f.v ? '' : ' racco-cp-empty'}`} style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{f.v || '—'}</span>
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            )}
          </div>
          {(child.instruments_used || []).length > 0 && (
            <div style={{ padding: '11px 15px', background: 'var(--ink-50)', display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
              <span className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)', marginRight: 4 }}>Instruments used</span>
              {child.instruments_used.map((t) => <Badge key={t} tone="brand" size="sm">{t}</Badge>)}
            </div>
          )}
        </Card>

      {/* The child's own words, flagged as worth reading.

          Shown EXPANDED and immediately above the remarks. The words were
          never missing before this — they were rendered further down, folded
          behind an "Answers (3)" toggle, one click from anyone who thought to
          look. Nobody did. Folding them again would rebuild the failure. */}
      {(data.self_report_flags || []).filter((f) => !f.is_reviewed).length > 0 && (
        // The id and tabIndex are where "Read their words" in the brief lands.
        <div id="child-own-words" tabIndex={-1}>
        <Card
          eyebrow="Self-report"
          title={ownWordsTitle(data.child)}
          padding="20px"
          accent="var(--danger-500)"
        >
          <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginBottom: 14 }}>
            Read these alongside the remarks below. Flagging says only that the
            child said something worth reading — it is not a judgement about the
            case or about anyone&apos;s notes.
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            {(data.self_report_flags || []).filter((f) => !f.is_reviewed).map((f) => (
              <div key={f.id} style={{ borderLeft: '3px solid var(--danger-500)', paddingLeft: 14 }}>
                <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>{f.question}</div>
                <div style={{ fontSize: 15.5, lineHeight: 1.5, color: 'var(--text-strong)', margin: '4px 0 6px' }}>
                  &ldquo;{f.answer}&rdquo;
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
                  <span style={{ fontSize: 11.5, color: 'var(--text-faint)' }}>
                    {shortDate(f.created_at)}
                    {' · '}
                    {f.source === 'model' ? 'local model' : 'phrase'}: {f.matched}
                  </span>
                  <Button size="sm" variant="secondary" onClick={() => acknowledgeFlag(f.id)}
                          disabled={ackBusy === f.id} className="racco-no-print">
                    {ackBusy === f.id ? 'Marking…' : 'Mark as read'}
                  </Button>
                </div>
              </div>
            ))}
          </div>
        </Card>
        </div>
      )}

      {/* Treatment plan + problems, side by side */}
      <div className="racco-cp-pair">
        <Card eyebrow="Care" title="Treatment plan" padding="20px">
          {activePlan ? (
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 8 }}>
                <Badge tone={activePlan.status === 'active' ? 'success' : 'neutral'} size="sm" dot>{activePlan.status}</Badge>
                {activePlan.review_date && <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Review {shortDate(activePlan.review_date)}</span>}
              </div>
              <div style={{ fontSize: 11, fontWeight: 800, letterSpacing: '0.05em', textTransform: 'uppercase', color: 'var(--text-muted)' }}>Objectives</div>
              <p style={{ fontSize: 14.5, color: 'var(--text-strong)', margin: '4px 0 10px', lineHeight: 1.55 }}>{activePlan.objectives}</p>
              {activePlan.interventions && (<>
                <div style={{ fontSize: 11, fontWeight: 800, letterSpacing: '0.05em', textTransform: 'uppercase', color: 'var(--text-muted)' }}>Interventions</div>
                <p style={{ fontSize: 14.5, color: 'var(--text-body)', margin: '4px 0 0', lineHeight: 1.55 }}>{activePlan.interventions}</p>
              </>)}
              {canWrite && <div style={{ marginTop: 12 }} className="racco-no-print"><Button variant="secondary" onClick={() => setPlan({ ...activePlan })} iconLeft={<Icon name="pencil" size={15} />}>Edit plan</Button></div>}
            </div>
          ) : (
            <div>
              <div style={{ fontSize: 14, color: 'var(--text-muted)', marginBottom: 12 }}>No treatment plan yet.</div>
              {canWrite && <Button variant="primary" onClick={() => setPlan({ objectives: '', interventions: '', status: 'active', review_date: '' })} iconLeft={<Icon name="plus" size={15} />} className="racco-no-print">Create plan</Button>}
            </div>
          )}
        </Card>

        <Card eyebrow="Watchlist" title="Problems encountered" padding="20px">
          {data.problems.length === 0 ? (
            <div style={{ fontSize: 14, color: 'var(--text-muted)' }}>No problems logged.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
              {data.problems.map((p) => (
                <div key={p.id} style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 12px', borderRadius: 'var(--radius-md)', background: p.resolved ? 'var(--success-50)' : 'var(--ink-50)', border: '1px solid var(--border)' }}>
                  <Icon name={p.resolved ? 'check-circle-2' : 'alert-triangle'} size={15} style={{ color: p.resolved ? 'var(--success-600)' : 'var(--amber-500)' }} />
                  <span style={{ flex: 1, fontSize: 14, color: 'var(--text-strong)', textDecoration: p.resolved ? 'line-through' : 'none', opacity: p.resolved ? 0.7 : 1 }}>{p.description}</span>
                  {p.category && <Badge tone="neutral" size="sm">{p.category}</Badge>}
                  {canWrite && !p.resolved && (
                    <button title="Mark resolved" aria-label={`Mark "${p.description}" resolved`}
                      className="racco-no-print" style={iconBtn('var(--success-600)')}
                      onClick={() => setResolving(p)}>
                      <Icon name="check" size={14} />
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      {/* The consent record lives here: the tracker's Consent step and the log. */}
      <div id="child-consent" tabIndex={-1}>
        <PreAssessmentTracker progress={child.pre_assessment_progress} needsConsent={!!child.needs_consent && child.status === 'active'} isPsych={isPsych} />
      </div>

      {/* Pre-assessment log */}
      <Card eyebrow="Clinical workflow" title="Pre-assessment log" padding="0">
        {data.pre_assessments.length === 0 ? (
          <div style={{ padding: 18, fontSize: 14, color: 'var(--text-muted)' }}>No pre-assessments yet.</div>
        ) : (
          <div className="racco-scroll" tabIndex={0} role="region" aria-label="Pre-assessment log" style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', minWidth: 640, borderCollapse: 'collapse' }}>
              <thead><tr style={{ background: 'var(--ink-50)', borderBottom: '1px solid var(--border)' }}>
                {['Date', 'Status', 'Consent', 'Interview', 'Instrument Titles', 'Psychologist'].map((h) => (
                  <th key={h} style={{ textAlign: 'left', padding: '10px 14px', fontSize: 11, fontWeight: 800, letterSpacing: '0.05em', textTransform: 'uppercase', color: 'var(--text-muted)' }}>{h}</th>
                ))}
              </tr></thead>
              <tbody>
                {data.pre_assessments.map((p) => (
                  <tr key={p.id} style={{ borderBottom: '1px solid var(--divider-row)' }}>
                    <td style={td}>{shortDate(p.date)}</td>
                    <td style={td}><Badge tone={p.status === 'completed' ? 'success' : 'amber'} size="sm" dot>{p.status.replace('_', ' ')}</Badge></td>
                    <td style={td}>{p.consent ? (p.consent_status || 'linked') : '—'}</td>
                    <td style={td}>{p.interview ? (p.interview_respondent || 'recorded') : '—'}</td>
                    <td style={{ ...td, whiteSpace: 'normal' }}>{(p.instrument_titles || []).join(', ') || '—'}</td>
                    <td style={td}>{p.psychologist_name || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      </div>

      <div className="racco-stack racco-tabpanel racco-no-print" hidden={tab !== 'timeline'}>
        <ChildTimeline key={id} items={timeline} sessionsFailed={sessions === 'failed'} onOpenTab={showTab} onView={setViewing} onOpenSession={(sid) => navigate(`/schedule?appointment=${sid}`)} />
      </div>

      <div className="racco-stack racco-tabpanel" hidden={tab !== 'interviews'}>

      {/* Clinical interviews — every respondent, incl. secondary "Save & interview another" records */}
      <Card eyebrow="Clinical workflow" title="Clinical interviews" padding="0">
        {(data.interviews || []).length === 0 ? (
          <div style={{ padding: 18, fontSize: 13, color: 'var(--text-muted)' }}>
            No clinical interviews recorded yet — they are conducted in the pre-assessment wizard.
          </div>
        ) : (
          <div style={{ padding: 16, display: 'flex', flexDirection: 'column', gap: 8 }}>
            {data.interviews.map((iv) => {
              const entries = Object.entries(iv.answers || {}).filter(([, a]) => String(a ?? '').trim() !== '');
              const open = !!openInterviews[iv.id];
              return (
                <div key={iv.id} style={{ border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: 14, background: 'var(--ink-50)' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                    <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                      <Badge tone="brand" size="sm">{iv.respondent || 'Respondent not recorded'}</Badge>
                      <span style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)' }}>{iv.template_title || 'Free-form interview'}</span>
                    </div>
                    <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                      <span style={{ fontSize: 11.5, color: 'var(--text-faint)' }}>{shortDate(iv.date)} · {iv.interviewer_name || '—'}</span>
                      {entries.length > 0 && (
                        <Button variant="ghost" className="racco-no-print"
                          onClick={() => setOpenInterviews((s) => ({ ...s, [iv.id]: !s[iv.id] }))}
                          iconLeft={<Icon name={open ? 'chevron-up' : 'chevron-down'} size={14} />}>
                          {open ? 'Hide answers' : `Answers (${entries.length})`}
                        </Button>
                      )}
                    </div>
                  </div>
                  {entries.length === 0 && (
                    <div style={{ fontSize: 12, color: 'var(--text-faint)', marginTop: 6 }}>No written answers recorded.</div>
                  )}
                  {open && entries.length > 0 && (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 10 }}>
                      {entries.map(([q, a]) => (
                        <div key={q} style={{ fontSize: 13, lineHeight: 1.5 }}>
                          <span style={{ color: 'var(--text-muted)', fontWeight: 600 }}>{q}</span>{' '}
                          <span style={{ color: 'var(--text-strong)' }}>— {a}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>

      </div>

      <div className="racco-stack racco-tabpanel" hidden={tab !== 'instruments'}>

      {/* Result entries */}
      <Card eyebrow="Findings" title="Result entries (manual)" padding="0">
        <div style={{ padding: '12px 16px', display: 'flex', justifyContent: 'flex-end' }} className="racco-no-print">
          {canWrite && <Button variant="primary" onClick={() => setResult({ instrument: '', summary: '', classification: '', baseline_category: '' })} iconLeft={<Icon name="plus" size={15} />}>Add Result Entry</Button>}
        </div>
        {data.result_entries.length === 0 ? (
          <div style={{ padding: '0 18px 18px', fontSize: 13, color: 'var(--text-muted)' }}>No result entries yet — the psychologist records findings here after paper administration.</div>
        ) : (
          <div style={{ padding: '0 16px 16px', display: 'flex', flexDirection: 'column', gap: 10 }}>
            {data.result_entries.map((r) => (
              <div key={r.id} style={{ border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: 14, background: 'var(--ink-50)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', marginBottom: 6 }}>
                  <div style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)' }}>{r.instrument_title || 'General findings'}</div>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    {r.baseline_category && <Badge tone={r.baseline_category === 'Needs Counseling' ? 'amber' : 'success'} size="sm" dot>{r.baseline_category}</Badge>}
                    {r.classification && <Badge tone="brand" size="sm">{r.classification}</Badge>}
                    <span style={{ fontSize: 11.5, color: 'var(--text-faint)' }}>{shortDate(r.date)}</span>
                  </div>
                </div>
                <p style={{ fontSize: 13.5, color: 'var(--text-body)', margin: 0, lineHeight: 1.6 }}>{r.summary}</p>
                <div style={{ fontSize: 11.5, color: 'var(--text-faint)', marginTop: 6 }}>Entered by {r.entered_by_name || '—'}</div>
              </div>
            ))}
          </div>
        )}
      </Card>

      {/* Uploaded reports */}
      <Card eyebrow="Documents" title="Psychological reports" padding="0">
        {canWrite && (
          <div style={{ padding: '12px 16px', display: 'flex', justifyContent: 'flex-end' }} className="racco-no-print">
            <Button variant="primary" onClick={() => setUpload('report')} iconLeft={<Icon name="upload" size={15} />}>Upload report</Button>
          </div>
        )}
        {data.reports.length === 0 ? (
          <div style={{ padding: canWrite ? '0 18px 18px' : 18, fontSize: 13, color: 'var(--text-muted)' }}>
            No reports uploaded yet{canWrite ? ' — your own report, in your own format, PDF or Word.' : '.'}
          </div>
        ) : (
          <div style={{ padding: canWrite ? '0 16px 16px' : 16, display: 'flex', flexDirection: 'column', gap: 8 }}>
            {data.reports.map((f) => (
              <div key={f.id} style={{ display: 'flex', alignItems: 'center', gap: '8px 12px', flexWrap: 'wrap', padding: '10px 14px', borderRadius: 'var(--radius-lg)', border: '1px solid var(--border)', background: 'var(--ink-50)' }}>
                <Icon name="file-text" size={18} style={{ color: 'var(--blue-600)' }} />
                <div style={{ flex: '1 1 220px', minWidth: 0 }}>
                  <div style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{f.original_filename}</div>
                  <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{reportTypeLabel(f.report_type)}{f.coverage ? ` · ${f.coverage}` : ''} · {f.author_name || '—'} · {shortDate(f.created_at)}</div>
                  {f.ai_summary && f.ai_summary_confirmed && (
                    <div style={{ marginTop: 6, padding: '8px 10px', borderRadius: 'var(--radius-md)', background: 'var(--blue-50)', border: '1px solid var(--blue-100)' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                        <Icon name="file-text" size={12} style={{ color: 'var(--blue-600)' }} />
                        <span style={{ fontSize: 10.5, fontWeight: 800, letterSpacing: '0.05em', textTransform: 'uppercase', color: 'var(--blue-700)' }}>
                          Summary
                        </span>
                      </div>
                      <p style={{ fontSize: 12.5, color: 'var(--text-body)', margin: 0, lineHeight: 1.5, whiteSpace: 'pre-wrap' }}>{f.ai_summary}</p>
                    </div>
                  )}
                  <ReportSeenBy report={f} />
                  <ReportCheckNote report={f} canReview={canAdvance} onReviewed={load} />
                  {canSummariseReport && summaryNote('report', f)}
                </div>
                {canSummariseReport && summaryControls('report', f)}
                {f.ai_summary && (
                  <Badge tone={f.ai_summary_confirmed ? 'success' : 'amber'} size="sm">
                    {f.ai_summary_confirmed ? 'Confirmed' : 'Draft (unconfirmed)'}
                  </Badge>
                )}
                <Button variant="ghost" onClick={() => setViewing(f)} iconLeft={<Icon name="eye" size={15} />} className="racco-no-print">View</Button>
                <Button variant="ghost" onClick={() => download(f)} iconLeft={<Icon name="download" size={15} />} className="racco-no-print">Download</Button>
              </div>
            ))}
          </div>
        )}
      </Card>

      </div>

      <div className="racco-stack racco-tabpanel" hidden={tab !== 'remarks'}>

      {/* Remarks log */}
      <Card eyebrow="Progress log" title="Psychological remark notes" padding="20px">
        {canWrite && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginBottom: data.remarks.length ? 18 : 0 }} className="racco-no-print">
            {/* Read-only, not disabled, while the assistant works: what is typed
                stays where it is and is read out as the person's, and the draft
                that arrives is the only thing that can replace it. */}
            <FormField label="New remark">
              <textarea ref={remarkBox} value={remarkText} onChange={(e) => setRemarkText(e.target.value)} rows={3}
                        placeholder="Add a dated remark for this child…" style={textarea}
                        readOnly={polishing} aria-busy={polishing || undefined}
                        aria-describedby={polishOff || polishFailed ? 'polish-reason' : undefined} />
            </FormField>
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', alignItems: 'center', flexWrap: 'wrap' }}>
              {drafting && (polishOff || polishFailed) && (
                // Why the button is grey, or why the last try did not work, in
                // the server's words, where the button is and for as long as it holds.
                <span id="polish-reason" style={{ flex: '1 1 220px', textAlign: 'right', fontSize: 12.5, lineHeight: 1.4, fontWeight: 600, color: polishOff ? 'var(--text-muted)' : 'var(--red-700)' }}>
                  {polishOff ? `Polish unavailable: ${polishOff}` : polishFailed}
                </span>
              )}
              {drafting && (
                <Button id="polish-remark-btn" variant="ghost" onClick={polish}
                        disabled={!remarkText.trim() || !!polishOff}
                        // Not `disabled` while it works: that would drop the keyboard
                        // off the button that was just pressed.
                        aria-disabled={polishing || undefined}
                        aria-describedby={polishOff || polishFailed ? 'polish-reason' : undefined}
                        style={polishing ? { opacity: 0.6, cursor: 'progress' } : undefined}
                        iconLeft={<Icon name="sparkles" size={16} />}>
                  {polishing ? 'Polishing…' : 'Polish writing'}
                </Button>
              )}
              <Button variant="primary" onClick={addRemark} iconLeft={<Icon name="plus" size={16} />} disabled={!remarkText.trim() || writing}>Add remark</Button>
            </div>
            {polishJob && (
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 4 }}>
                <Alert tone="info" disclaimer style={{ flex: 1, marginTop: 0 }}>
                  AI-drafted decision support, not a diagnosis. Review and edit before saving.
                </Alert>
                <Button variant="ghost" size="sm" onClick={revertPolish}>Revert to my text</Button>
              </div>
            )}
          </div>
        )}
        {data.remarks.length === 0 ? (
          <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No remarks yet.</div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {data.remarks.map((n) => (
              <div key={n.id} style={{ borderLeft: '3px solid var(--blue-200)', paddingLeft: 12 }}>
                <div style={{ fontSize: 12, color: 'var(--text-muted)', fontWeight: 700 }}>{shortDate(n.date)} · {n.author_name || '—'}</div>
                <p style={{ fontSize: 13.5, lineHeight: 1.6, color: 'var(--text-strong)', margin: '4px 0 0' }}>{n.text}</p>
              </div>
            ))}
          </div>
        )}
      </Card>

      </div>

      <div className="racco-stack racco-tabpanel" hidden={tab !== 'voice'}>

      {/* Child opinionnaire (QR survey) */}
      <Card eyebrow="Child's voice" title="Opinionnaire (QR survey)" padding="20px">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: (data.opinionnaires || []).length ? 14 : 0 }}>
          <p style={{ fontSize: 13, color: 'var(--text-muted)', margin: 0, maxWidth: 520 }}>
            The child answers the agency&apos;s self-report opinionnaire on a secondary device via QR code.
            Agency/government forms only — never published instruments.
            {' '}Self-reports are always shown — the child&apos;s own words are not part of carried
            history, so they stay visible even when session history was not carried to a new
            psychologist.
          </p>
          {(isStaffOrAdmin || canWrite) && child.status === 'active' && (
            <Button variant="primary" onClick={createInvite} disabled={writing} iconLeft={<Icon name="qr-code" size={16} />} className="racco-no-print">New QR Survey</Button>
          )}
        </div>
        {(data.opinionnaires || []).length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {data.opinionnaires.map((o) => (
              <div key={o.id} style={{ border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: 14, background: 'var(--ink-50)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', marginBottom: o.status === 'submitted' ? 8 : 0 }}>
                  <div style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)' }}>{o.template_title}</div>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <Badge tone={o.status === 'submitted' ? 'success' : o.is_open ? 'amber' : 'neutral'} size="sm" dot>
                      {o.status === 'submitted' ? `Answered ${shortDate(o.submitted_at)}` : o.is_open ? 'Waiting for answers' : 'Expired'}
                    </Badge>
                    {o.is_open && (isStaffOrAdmin || canWrite) && (
                      <Button variant="ghost" onClick={() => setQr({ token: o.token, url: `${window.location.origin}/survey/${o.token}`, title: o.template_title })} iconLeft={<Icon name="qr-code" size={14} />} className="racco-no-print">Show QR</Button>
                    )}
                  </div>
                </div>
                {o.status === 'submitted' && (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                    {Object.entries(o.answers || {}).map(([q, a]) => (
                      <div key={q} style={{ fontSize: 13, lineHeight: 1.5 }}>
                        <span style={{ color: 'var(--text-muted)', fontWeight: 600 }}>{q}</span>{' '}
                        <span style={{ color: 'var(--text-strong)' }}>— {a}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Card>

      </div>

      <div className="racco-stack racco-tabpanel" hidden={tab !== 'casework'}>

      {/* Case referrals (social worker's side of the split view) */}
      <Card eyebrow="Casework" title="Case referral (social worker)" padding="0">
        {(data.case_referrals || []).length === 0 ? (
          <div style={{ padding: 18, fontSize: 13, color: 'var(--text-muted)' }}>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10, alignItems: 'flex-start' }}>
              <div>
                No case referral on file yet &mdash; sessions cannot be booked for
                {' '}{child.fullname} until one is on file.
              </div>
              {isStaffOrAdmin && (
                <Button
                  variant="primary" size="sm"
                  onClick={() => setUpload('case_referral')}
                  iconLeft={<Icon name="upload" size={15} />}
                >
                  Add case referral
                </Button>
              )}
            </div>
          </div>
        ) : (
          <div style={{ padding: 16 }}>
            {/* The current referral in full, older ones folded away (the list
                every screen shares). A summary belongs to a FILE: a typed
                referral has nothing to summarise. */}
            <CaseReferralList
              referrals={data.case_referrals}
              onOpen={downloadReferral}
              onReplace={isStaffOrAdmin && child.status === 'active' ? (row) => setReplacingReferral(row) : undefined}
              renderExtra={(f) => (f.kind === 'typed' ? null : (
                <>
                  {f.ai_summary && f.ai_summary_confirmed && (
                    <div style={{ marginTop: 6, padding: '8px 10px', borderRadius: 'var(--radius-md)', background: 'var(--blue-50)', border: '1px solid var(--blue-100)' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                        <Icon name="file-text" size={12} style={{ color: 'var(--blue-600)' }} />
                        <span style={{ fontSize: 10.5, fontWeight: 800, letterSpacing: '0.05em', textTransform: 'uppercase', color: 'var(--blue-700)' }}>
                          Summary
                        </span>
                      </div>
                      <p style={{ fontSize: 12.5, color: 'var(--text-body)', margin: 0, lineHeight: 1.5, whiteSpace: 'pre-wrap' }}>{f.ai_summary}</p>
                    </div>
                  )}
                  {canSummariseReferral && summaryNote('case-referral', f)}
                  <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginTop: 6 }}>
                    {canSummariseReferral && summaryControls('case-referral', f)}
                    {f.ai_summary && (
                      <Badge tone={f.ai_summary_confirmed ? 'success' : 'amber'} size="sm">
                        {f.ai_summary_confirmed ? 'Confirmed' : 'Draft (unconfirmed)'}
                      </Badge>
                    )}
                    <Button variant="ghost" size="sm" onClick={() => downloadReferral(f)} iconLeft={<Icon name="download" size={15} />} className="racco-no-print">Download</Button>
                  </div>
                </>
              ))}
            />
          </div>
        )}
      </Card>

      </div>

      {isAdmin && (
        <div className="racco-stack racco-tabpanel" hidden={tab !== 'assistant'}>
          <AssistantAccessLog childId={child.id} active={tab === 'assistant'} />
        </div>
      )}

      <Alert disclaimer title="Note.">All clinical findings are the licensed psychologist&apos;s own professional judgment.</Alert>

      {/* Add-result drawer */}
      {result && createPortal((
        <div onClick={() => setResult(null)} style={{ position: 'fixed', inset: 0, background: 'rgba(14,19,29,0.32)', display: 'flex', justifyContent: 'flex-end', zIndex: 70 }}>
          <div onClick={(e) => e.stopPropagation()} style={{ width: 440, maxWidth: '92%', height: '100%', background: 'var(--surface)', boxShadow: 'var(--shadow-xl)', padding: 20, display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 17, color: 'var(--text-strong)' }}>Add result entry</div>
            <FormField label="Instrument (title)">
              <Select value={result.instrument} onChange={(e) => setResult({ ...result, instrument: e.target.value })}>
                <option value="">— General / none —</option>
                {instruments.map((i) => <option key={i.id} value={i.id}>{i.title}</option>)}
              </Select>
            </FormField>
            <FormField label="Baseline category" hint="Simple post-session verdict for the case tracker.">
              <Select value={result.baseline_category || ''} onChange={(e) => setResult({ ...result, baseline_category: e.target.value })}>
                <option value="">— Not set —</option>
                <option>Needs Counseling</option>
                <option>Good Assessment</option>
              </Select>
            </FormField>
            <FormField label="Findings summary" required>
              <textarea value={result.summary} onChange={(e) => setResult({ ...result, summary: e.target.value })} rows={7} style={textarea} placeholder="Findings in your own words…" />
            </FormField>
            <FormField label="Classification (your own words)">
              <textarea value={result.classification} onChange={(e) => setResult({ ...result, classification: e.target.value })} rows={2} style={textarea} />
            </FormField>
            <Button variant="primary" onClick={saveResult} disabled={!result.summary.trim() || writing} iconLeft={<Icon name="save" size={16} />}>Save entry</Button>
            <div style={{ fontSize: 11.5, color: 'var(--text-faint)' }}>Manual input only — the system never computes scores.</div>
          </div>
        </div>
      ), document.body)}

      {/* QR modal */}
      {qr && createPortal((
        <div onClick={() => setQr(null)} style={{ position: 'fixed', inset: 0, background: 'rgba(14,19,29,0.4)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 90 }}>
          <div onClick={(e) => e.stopPropagation()} style={{ width: 380, maxWidth: '92%', background: 'var(--surface)', borderRadius: 'var(--radius-xl)', boxShadow: 'var(--shadow-xl)', padding: 24, textAlign: 'center' }}>
            <div style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 17, color: 'var(--text-strong)', marginBottom: 4 }}>Scan to answer</div>
            <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginBottom: 16 }}>{qr.title} — hand the second device to the child.</div>
            <div style={{ display: 'inline-block', padding: 14, background: '#fff', borderRadius: 'var(--radius-lg)', border: '1px solid var(--border)' }}>
              <QRCodeSVG value={qr.url} size={200} />
            </div>
            <div className="racco-mono" style={{ fontSize: 11, color: 'var(--text-muted)', margin: '12px 0 16px', wordBreak: 'break-all' }}>{qr.url}</div>
            <div style={{ display: 'flex', gap: 10 }}>
              <Button variant="secondary" fullWidth onClick={() => { navigator.clipboard?.writeText(qr.url); toast.success('Link copied'); }}>Copy link</Button>
              <Button variant="primary" fullWidth onClick={() => setQr(null)}>Done</Button>
            </div>
          </div>
        </div>
      ), document.body)}


      {/* Treatment plan drawer */}
      {plan && createPortal((
        <div onClick={() => setPlan(null)} style={{ position: 'fixed', inset: 0, background: 'rgba(14,19,29,0.32)', display: 'flex', justifyContent: 'flex-end', zIndex: 70 }}>
          <div onClick={(e) => e.stopPropagation()} style={{ width: 440, maxWidth: '92%', height: '100%', background: 'var(--surface)', boxShadow: 'var(--shadow-xl)', padding: 20, display: 'flex', flexDirection: 'column', gap: 14 }}>
            <div style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 17, color: 'var(--text-strong)' }}>{plan.id ? 'Edit treatment plan' : 'New treatment plan'}</div>
            <FormField label="Objectives" required>
              <textarea value={plan.objectives} onChange={(e) => setPlan({ ...plan, objectives: e.target.value })} rows={5} style={textarea} />
            </FormField>
            <FormField label="Interventions">
              <textarea value={plan.interventions} onChange={(e) => setPlan({ ...plan, interventions: e.target.value })} rows={5} style={textarea} />
            </FormField>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              {plan.id && (
                <FormField label="Status">
                  <Select value={plan.status} onChange={(e) => setPlan({ ...plan, status: e.target.value })}>
                    <option value="active">Active</option><option value="completed">Completed</option><option value="revised">Revised</option>
                  </Select>
                </FormField>
              )}
              <FormField label="Review date">
                <input type="date" value={plan.review_date || ''} onChange={(e) => setPlan({ ...plan, review_date: e.target.value })}
                  style={{ width: '100%', padding: '9px 12px', borderRadius: 'var(--radius-md)', border: '1px solid var(--border-strong)', fontFamily: 'var(--font-sans)', fontSize: 14 }} />
              </FormField>
            </div>
            <Button variant="primary" onClick={savePlan} disabled={!plan.objectives.trim() || writing} iconLeft={<Icon name="save" size={16} />}>Save plan</Button>
          </div>
        </div>
      ), document.body)}
      {resolving && (
        <ConfirmDialog
          onClose={() => setResolving(null)}
          onConfirm={resolveProblem}
          busy={resolveBusy}
          tone="brand" icon={<Icon name="check" size={19} />}
          title="Mark this problem resolved?"
          description="It stays on the watchlist, struck through, as part of the case history."
          confirmLabel="Mark resolved" cancelLabel="Not yet"
        >
          <div style={{ padding: '10px 12px', borderRadius: 'var(--radius-md)', background: 'var(--ink-50)', border: '1px solid var(--border)' }}>
            <div style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)' }}>{resolving.description}</div>
            {resolving.category && <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginTop: 2 }}>{resolving.category}</div>}
          </div>
          {/* Said plainly because the screen offers no way back: there is no
              unresolve button, here or anywhere else. */}
          <Alert tone="warning" icon={<Icon name="alert-triangle" size={18} />}>
            No screen can mark it unresolved again.
          </Alert>
        </ConfirmDialog>
      )}
      {confirmResummarize && (
        <ConfirmDialog
          onClose={() => setConfirmResummarize(null)}
          onConfirm={() => {
            const { kind, id, filename } = confirmResummarize;
            setConfirmResummarize(null);
            draftSummary(kind, id, filename);
          }}
          tone="danger" icon={<Icon name="alert-triangle" size={19} />}
          title="Replace the confirmed summary?"
          description={`The current summary of "${confirmResummarize.filename || 'this document'}" is the psychologist's own confirmed clinical text, not a draft. Re-summarising replaces it with a new AI draft, and the confirmed text cannot be recovered.`}
          confirmLabel="Replace with new draft" cancelLabel="Cancel"
        />
      )}

      {/* Pre-session brief modal. The case brief is the facts panel and a Close
          button, for the social worker and the ISA alike, and never reaches the
          endpoints that draft the psychologist's brief. */}
      {brief && (
        <Modal open onClose={() => setBrief(null)} title={caseBrief ? 'Case brief' : 'Pre-session brief'}
               subtitle={brief.prose === 'ready' ? `Drafted ${clock(brief.generatedAt)}` : null}
               width={560}>
          {/* The modal's one status line. It stays in the tree from the moment the
              modal opens and only its words change, so each stage is said once:
              the facts arriving, the written brief being drafted, and how that
              ended. (It used to be a status that unmounted as the result landed.) */}
          <LiveStatus text={briefStatus(brief, briefBusy)} />
          <BriefFacts facts={brief.facts} failed={brief.factsFailed}
                      onGo={(to) => { setBrief(null); navigate(to); }}
                      onRetry={retryBriefFacts} onOpenOverview={openOverviewWords} />
          <>
            {brief.prose !== 'none' && (
              <div style={{ borderTop: '1px solid var(--border)', margin: '16px 0 12px' }} />
            )}
            {brief.prose === 'loading' && (
              <p style={{ fontSize: 13, color: 'var(--text-muted)' }}>
                Drafting the written brief… this can take up to a minute.
              </p>
            )}
            {brief.prose === 'not_offered' && (
              <Note icon="info">A written brief is not available on this deployment.</Note>
            )}
            {brief.prose === 'unavailable' && (
              <Note icon="info">
                {brief.reason ? `${brief.reason} ` : ''}The written brief is unavailable right now. The facts above come straight from the record.
              </Note>
            )}
            {brief.prose === 'failed' && (
              <Note tone="warning" icon="alert-triangle">
                Could not prepare the written brief.{brief.reason ? ` ${brief.reason}` : ''}
              </Note>
            )}
            {brief.prose === 'ready' && (
              <>
                <Alert tone="info" disclaimer style={{ marginBottom: 12 }}>
                  AI-drafted decision support, not a diagnosis. The licensed psychologist
                  reviews, edits, and approves all content.
                </Alert>
                <div style={{ whiteSpace: 'pre-wrap', fontSize: 14, lineHeight: 1.6 }}>{brief.draft}</div>
              </>
            )}
            <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', alignItems: 'center', flexWrap: 'wrap', marginTop: 16 }}>
              {brief.prose === 'ready' ? (
                <>
                  {brief.regenReason && (
                    // Why there is no new draft, where the button is; a 503 also greys it.
                    <span id="brief-regen-reason" style={{ flex: '1 1 200px', textAlign: 'right', fontSize: 12.5, lineHeight: 1.4, fontWeight: 600, color: brief.regenOff ? 'var(--text-muted)' : 'var(--red-700)' }}>
                      {brief.regenOff ? `Regenerate unavailable: ${brief.regenReason}` : brief.regenReason}
                    </span>
                  )}
                  <Button variant="ghost" onClick={() => { sendFeedback(brief.jobId, 'discarded').catch(() => {}); setBrief(null); }}>
                    Not useful
                  </Button>
                  <Button variant="ghost" onClick={() => openBrief({ regenerate: true })}
                          disabled={briefBusy || !!brief.regenOff}
                          aria-describedby={brief.regenReason ? 'brief-regen-reason' : undefined}>
                    {briefBusy ? 'Drafting…' : 'Regenerate (slow)'}
                  </Button>
                  <Button variant="primary" onClick={() => { sendFeedback(brief.jobId, 'accepted').catch(() => {}); setBrief(null); }}>
                    Useful
                  </Button>
                </>
              ) : (
                <>
                  {brief.prose === 'failed' && (
                    <Button variant="ghost" onClick={() => openBrief()} disabled={briefBusy}>Try again</Button>
                  )}
                  <Button variant="primary" onClick={() => setBrief(null)}>Close</Button>
                </>
              )}
            </div>
          </>
        </Modal>
      )}

      {replacingReferral && (
        <UploadDrawer kind="case_referral" child={child} replacing={replacingReferral}
          onClose={() => setReplacingReferral(null)} onUploaded={() => { setReplacingReferral(null); load(); }} />
      )}
      {upload && (
        <UploadDrawer kind={upload} child={child} onClose={() => setUpload(null)} onUploaded={load} />
      )}
      {viewing && <ReportViewer report={viewing} onClose={() => setViewing(null)} onDownload={download} />}

      {/* Document summary modal. Once the draft is edited it is not closed by the
          backdrop or Escape on a stray press: every way of closing it asks
          "Discard your edits?" first (closeSummary), and the buttons name the file. */}
      {summary && (
        <Modal open onClose={closeSummary} onDismissBlocked={closeSummary} dismissible={!summaryEdited}
               title="Document summary" subtitle={summary.filename} width={620}>
          <Alert tone="info" disclaimer style={{ marginBottom: 12 }}>
            AI-drafted decision support, not a diagnosis. Edit freely — confirming
            makes this your own clinical text.
          </Alert>
          {/* A long report is read in part. Saying which part is what lets the
              person confirming this know what the draft could not have seen. */}
          {summary.coverage && (
            <Alert tone="warning" title="Read in part." style={{ marginBottom: 12 }}>
              {summary.coverage}
            </Alert>
          )}
          <textarea rows={14} style={textarea} value={summary.text} aria-label={`Summary draft of ${summary.filename}`}
                    onChange={(e) => setSummary({ ...summary, text: e.target.value })} />
          <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end', marginTop: 14 }}>
            <Button variant="ghost" onClick={closeSummary} aria-label={`Cancel the summary of ${summary.filename}`}>Cancel</Button>
            <Button variant="primary" onClick={saveSummary} disabled={!summary.text.trim()}
                    aria-label={`Confirm summary of ${summary.filename}`}>
              Confirm summary
            </Button>
          </div>
        </Modal>
      )}

    </div>
  );
}
