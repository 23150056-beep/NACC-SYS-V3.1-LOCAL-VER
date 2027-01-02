import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useLocation, useSearchParams, useNavigate } from 'react-router-dom';
import api from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useActivity } from '../context/ActivityContext';
import {
  Alert, Avatar, Badge, Button, ConfirmDialog, EmptyState, FilterPills, hoverLift, Icon, iconBtn,
  Input, Menu, PAGE, PageHeader, Segmented, Select, Skeleton, TD, TH, THEAD_ROW, TOOLBAR, TR,
} from '../ui';
import { useToast } from '../context/ToastContext';
import { useConfirm, useNotice } from '../context/ConfirmContext';
import { useLayout } from '../context/LayoutContext';
import { ALL_CLOSURE_REASONS, unaskedAnswers } from '../config/caseData';
import ReferralDocumentButtons from '../components/ReferralDocumentButtons';
import { referrerRoleLabel, typedAny, typedFromForm } from '../config/referral';
import { KEEPS_RECORDS, OVERSEES_CASEWORK, worksRecord } from '../config/roles';
import { loadAll } from '../utils/load';
import { useChildren } from '../context/ChildrenContext';
import { firstError } from '../utils/errors';
import ChildForm from './children/ChildForm';
import { EMPTY, NOT_AN_ANSWER, formFromRecord, newIntakeToken, previousPsychologistOf } from './children/recordForm';
import ChildDrawer from './children/ChildDrawer';
import { useTerminateCase } from '../components/TerminateCase';
import CaseloadCard from './children/CaseloadCard';
import Pager from './children/Pager';
import RemoveDuplicateDialog from './children/RemoveDuplicateDialog';
import ReopenAsk from './children/ReopenAsk';
import { addDays, agencyToday, dayAndTime, isUpcomingThisWeek } from '../utils/time';
import { saveChildList } from '../utils/childList';
import UploadDrawer from '../components/UploadDrawer';
import { ASSIGNMENT_ANSWER_MS, PA_HINT, fmtDay, fmtTime, needsAttention, fmtDate } from './children/shared';
import './children/records.css';
import { ageFrom, ageGroup, caseRef, termReasons } from '../utils/child';
import { paNotFinished, paRecordWord } from '../utils/preAssessment';
import { getBriefFacts } from '../api/assistant';
import AssignmentRequests from '../components/AssignmentRequests';
import RecordsSummary, { inTile, tilesFor } from './children/RecordsSummary';

// Live "who else has this record open" chip — polls the presence heartbeat endpoint.
function usePresence(childId) {
  const [others, setOthers] = useState([]);
  useEffect(() => {
    if (!childId) { setOthers([]); return; }
    let alive = true;
    // Silent on purpose, and emphatically so: this repeats every ten
    // seconds for as long as the drawer is open. A message per failed beat
    // would bury the screen during any blip, and nobody is waiting on it -
    // the worst case is not being told a colleague is also looking.
    const beat = () => api.post(`/children/${childId}/presence/`)
      .then((r) => alive && setOthers(r.data.others || [])).catch(() => {});
    beat();
    const t = setInterval(beat, 10000);
    return () => { alive = false; clearInterval(t); };
  }, [childId]);
  return others;
}

/* The pre-assessment pipeline, as a dot. The column is one of eight and can
 * only afford a word, so the colour carries the urgency and the word carries
 * the state. Mirrors PA_STATUS_TONES, which drives the badge form elsewhere. */
const PA_DOT = {
  'No Consent Yet': 'var(--red-500)',
  'Not Yet Pre-Assessed': 'var(--ink-300)',
  'In Progress': 'var(--amber-500)',
  Completed: 'var(--success-500)',
};

// The list's cells: one size up from the shared TD, for a table that reads at a glance.
const TD14 = { ...TD, fontSize: 14, padding: '6px 14px' };

// Rows a page, kept in this browser; anything else stored reads as 10.
const ROWS_KEY = 'nacc-records-rows';
const ROW_SIZES = ['10', '25', 'all'];
const readRows = () => {
  try {
    const v = localStorage.getItem(ROWS_KEY);
    return ROW_SIZES.includes(v) ? v : '10';
  } catch { return '10'; }
};
// A last page of 5 rows or fewer joins the page before it.
const pageCount = (count, perPage) => Math.max(1, Math.ceil((count - 5) / perPage));

function csvCell(v) {
  const s = v == null ? '' : String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/* Who the child is with, and who has been asked (children/assignment.py).
 * A psychologist picked on the record is ASKED, and the child joins their
 * records only when they accept - so between the pick and the answer the row
 * has to say so, or it reads as "nobody" and gets picked again. A decline
 * shows until someone else is asked, with the reason on hover. */
// ASSIGNMENT_ANSWER_MS (7 days, the care gap's line) is in children/shared.jsx,
// where needsAttention reads it too.

/* A small coloured pill for the list; the phone card and the Needs attention
 * column share it so a state looks the same in both. */
function Chip({ tone = 'neutral', title, children }) {
  return <span className="racco-rec-chip" data-tone={tone} title={title}>{children}</span>;
}

// The pre-assessment word with its dot, and what the word means on hover.
function PaState({ child }) {
  // A finished child with a live re-assessment reads as Monitoring does (paRecordWord)
  // and takes the in-progress dot and hint.
  const reassessing = child.pre_assessment_status === 'Completed' && paNotFinished(child);
  const status = reassessing ? 'In Progress' : child.pre_assessment_status;
  const word = paRecordWord(child);
  return (
    <span title={PA_HINT[status] || undefined} style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontWeight: 700, fontSize: 'inherit', color: 'inherit' }}>
      <span className="racco-rec-dot" style={{ background: PA_DOT[status] || 'var(--ink-300)' }} />
      {word || '—'}
    </span>
  );
}

/* The next session on one line: the day, then the time. Only the coming seven
 * days are loaded, so "none" is said as "none in the next 7 days", never as "none". */
function NextCell({ child: c, appts }) {
  if (c.status !== 'active') return <span style={{ color: 'var(--text-faint)' }}>—</span>;
  const next = (appts || [])[0];
  if (!next) return <span style={{ color: 'var(--text-muted)' }}>None in the next 7 days</span>;
  const isToday = next.start.slice(0, 10) === agencyToday();
  return (
    <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>
      <span style={{ fontWeight: 600, fontSize: 14, color: isToday ? 'var(--amber-700)' : 'var(--text-strong)' }}>{isToday ? 'Today' : fmtDay(next.start)}</span>
      {' · '}{fmtTime(next.start)}
    </span>
  );
}

/* One status for the row: what is most urgent for the people who work the
 * record, the pre-assessment word for a psychologist, "Closed" for an archived
 * row. The first item is named, the rest counted, so a row never grows tall. */
const ATTN_ICON = { danger: 'alert-circle', amber: 'alert-triangle', neutral: 'clock' };
const ATTN_COLOR = { danger: 'var(--red-700)', amber: 'var(--amber-700)', neutral: 'var(--text-muted)' };
function StatusCell({ child: c, canManage, onFix }) {
  if (c.status !== 'active') return <Badge tone="neutral" size="sm">Closed</Badge>;
  if (!canManage) return <span style={{ fontSize: 14, fontWeight: 600, color: 'var(--text-body)', whiteSpace: 'nowrap' }}><PaState child={c} /></span>;
  const items = needsAttention(c);
  if (items.length === 0) {
    return (
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 5, fontSize: 14, color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>
        <Icon name="check" size={14} /> All set
      </span>
    );
  }
  const [first, ...rest] = items;
  const word = shortStatus(first);
  const fix = onFix(first);
  return (
    <span className="racco-rec-status" style={{ fontSize: 14, color: ATTN_COLOR[first.tone] }} title={items.map((i) => i.label).join(', ')}>
      {fix ? (
        <button type="button" className="racco-rec-fix racco-btn" aria-label={`${word}: ${FIX_SAYS[first.key]} for ${c.fullname}`}
          onClick={(e) => { e.stopPropagation(); fix(); }}>
          <Icon name={ATTN_ICON[first.tone]} size={16} />{word}
          <Icon name="chevron-right" size={14} className="racco-rec-fix-go" />
        </button>
      ) : (
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}><Icon name={ATTN_ICON[first.tone]} size={16} />{word}</span>
      )}
      {rest.length > 0 && <span style={{ color: 'var(--text-muted)', fontSize: 13 }} title={rest.map((i) => i.label).join(', ')}>+{rest.length} more</span>}
    </span>
  );
}
// The list's cell is narrow: the psychologist is named in their own column.
const shortStatus = (item) => {
  if (item.key !== 'psych') return item.label;
  if (item.tone === 'neutral') return 'Awaiting answer';
  return item.label.startsWith('No answer') ? 'No answer yet' : item.label;
};
const FIX_SAYS = { referral: 'add the case referral', psych: 'ask a psychologist', consent: 'see the consent record' };
// A long name takes a second line rather than widening the column.
const WRAP = { whiteSpace: 'normal', height: 'auto', lineHeight: 1.3, maxWidth: 190, paddingTop: 3, paddingBottom: 3 };
function PsychologistCell({ child: c, canManage, onAssign }) {
  const pending = c.pending_assignment;
  const declined = !pending && !c.psychologist ? c.declined_assignment : null;
  const unanswered = Boolean(pending?.created_at)
    && Date.now() - new Date(pending.created_at).getTime() >= ASSIGNMENT_ANSWER_MS;
  // Also when the request has gone unanswered for a week: the care gap says to
  // ask someone else, and without a button here that is a dead end.
  const assign = canManage && c.status === 'active' && !c.psychologist && (!pending || unanswered);
  return (
    <span style={{ display: 'inline-flex', flexDirection: 'column', alignItems: 'flex-start', gap: 3, fontSize: 14 }}>
      {c.psychologist_name && <span>{c.psychologist_name}</span>}
      {pending && (
        <span title={`Asked ${pending.requested_by_name ? `by ${pending.requested_by_name} ` : ''}— the child joins their records once they accept`}>
          <Badge tone="amber" size="sm" dot style={WRAP}>Awaiting {pending.psychologist_name}</Badge>
        </span>
      )}
      {declined && (
        <span title={`${declined.psychologist_name} declined: ${declined.reason}`}>
          <Badge tone="danger" size="sm" dot style={WRAP}>Declined by {declined.psychologist_name}</Badge>
        </span>
      )}
      {assign && (
        <button title={pending ? `${pending.psychologist_name} has not answered - ask someone else for ${c.fullname}` : `Assign a psychologist to ${c.fullname}`}
          aria-label={pending ? `Ask another psychologist about ${c.fullname}` : `Assign psychologist to ${c.fullname}`}
          onClick={(e) => { e.stopPropagation(); onAssign(); }} {...hoverLift({ lift: -1, shadow: 'var(--shadow-md)' })}
          style={{ display: 'inline-flex', alignItems: 'center', gap: 5, padding: '3px 10px', borderRadius: 'var(--radius-pill)', border: '1px dashed var(--blue-300)', background: 'var(--blue-50)', color: 'var(--blue-700)', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 13, cursor: 'pointer' }}>
          <Icon name="user-plus" size={13} /> {pending ? 'Ask someone else' : 'Assign'}
        </button>
      )}
      {!c.psychologist_name && !pending && !declined && !assign && '—'}
    </span>
  );
}

export default function Children() {
  const { user } = useAuth();
  const { refresh: refreshActivity } = useActivity();
  const toast = useToast();
  const confirm = useConfirm();
  const notice = useNotice();
  const navigate = useNavigate();
  const location = useLocation();
  const layout = useLayout();
  const canManage = KEEPS_RECORDS.includes(user?.role_name);
  // Chooses who holds a record, closes by outcome, removes a duplicate: the
  // ISA and the RACC Officer (config/roles.js, the server's rule).
  const isAdmin = OVERSEES_CASEWORK.includes(user?.role_name);
  const isPsych = user?.role_name === 'Psychologist';
  // The shared list (context/ChildrenContext), closed cases included. Every
  // `load()` below asks the server again, so a write is shown as it lands.
  const { children, loaded, revalidate: revalidateChildren, refresh: refreshChildren } = useChildren();
  const [psychologists, setPsychologists] = useState([]);
  // Social worker accounts, for the ISA's filter and the form's owner field.
  // Each SW sees only the records they hold (accounts/scoping.py), so only
  // the ISA and the RACC Officer ever choose or move one.
  const [socialWorkers, setSocialWorkers] = useState([]);
  const [swFilter, setSwFilter] = useState('');
  const [blocks, setBlocks] = useState([]);
  const [listFailed, setListFailed] = useState(false);
  // childId -> [scheduled appointments in the next 7 days], sorted by start.
  const [apptsByChild, setApptsByChild] = useState({});
  const [searchParams, setSearchParams] = useSearchParams();
  const q = searchParams.get('q') || '';
  // A link can ask for a tab (the ISA's console sends "Possible duplicates" here
  // with status=all, because a repeat can be a closed record that the Active tab
  // hides). It is read as the page opens and again whenever the address changes
  // to one; after that, the tab the person picks is what counts.
  const statusParam = searchParams.get('status');
  const asked = ['active', 'inactive', 'all'].includes(statusParam) ? statusParam : null;
  const [status, setStatus] = useState(asked || 'active');
  useEffect(() => { if (asked) setStatus(asked); }, [asked]);
  const [sortMode, setSortMode] = useState('newest');
  const [reasonFilter, setReasonFilter] = useState(''); // Archived tab only (admin/staff)
  const [sel, setSel] = useState(null); // detail drawer record
  const [form, setForm] = useState(null); // add/edit drawer
  const [removing, setRemoving] = useState(null); // remove-duplicate dialog record (the ISA)
  const [referralFor, setReferralFor] = useState(null); // the child whose status asked for a referral
  // The child awaiting a reopen confirmation. This was a native browser
  // confirm, and the same 180-character string was written out at both call
  // sites - the row button and the drawer - which is two copies of one
  // sentence, each free to drift away from the other.
  const [reopening, setReopening] = useState(null);
  const [reopenBusy, setReopenBusy] = useState(false);
  const [reopenAsk, setReopenAsk] = useState({ ask: true, start: '', duration: 60 });
  const [reopenError, setReopenError] = useState('');
  useEffect(() => { setReopenAsk({ ask: true, start: '', duration: 60 }); setReopenError(''); }, [reopening]);
  const [error, setError] = useState('');
  const [fieldErrors, setFieldErrors] = useState(null);
  // The form as it was refused: a message stays only while its answer does.
  const [refusedWith, setRefusedWith] = useState(null);
  const others = usePresence(form?.id || sel?.id);
  // The old standalone Archive page folded in here: admin/staff viewing the
  // Archived filter get the termination-detail columns + reopen; psychologists
  // keep the plain roster (they can't reopen, see decision 2026-07-18). Staff
  // reopen too since 24 Sep 2026 - the server's rule, children/views.py.
  const showArchiveColumns = canManage && status === 'inactive';

  useEffect(() => { if (status !== 'inactive') setReasonFilter(''); }, [status]);

  // `fresh` is true after a write (the list is asked for again outright) and
  // false as the screen opens (a request already out is joined).
  const loadWith = useCallback((fresh) => {
    const today = agencyToday();
    const weekAhead = addDays(today, 6);
    return loadAll(toast, [
      // Include inactive (terminated) cases — the V2 roster shows them with chips.
      () => (fresh ? refreshChildren() : revalidateChildren())
        .then(() => setListFailed(false), (e) => { setListFailed(true); throw e; }),
      // Active psychologists + current caseload. Admin/staff only, at both
      // ends: the endpoint is IsAdminOrStaff, and the list is only rendered
      // behind canManage. Asking as a psychologist earned a guaranteed 403.
      canManage && (() => api.get('/psychologists/').then((r) => setPsychologists(r.data))),
      // Who may hold a record (GET /social-workers/): the ISA and the RACC
      // Officer read the same list, and neither is sent to the user directory.
      isAdmin && (() => api.get('/social-workers/').then((r) => setSocialWorkers((r.data || [])
        .map((u) => ({ id: u.id, name: u.name, active: u.active, mayHold: u.may_hold }))
        .sort((a, b) => a.name.localeCompare(b.name))))),
      // Availability blocks power the assignment-time comparison panel — admin/staff only.
      canManage && (() => api.get('/availability/').then((r) => setBlocks(r.data))),
      // Upcoming (today through today + 6, still ahead) scheduled appointments → roster chips + drawer list.
      // Role-scoped server-side: psychologists get only their own caseload.
      () => api.get(`/appointments/?from=${today}&to=${weekAhead}`)
        .then((r) => {
          const map = {};
          (r.data || [])
            .filter((a) => a.status === 'scheduled' && isUpcomingThisWeek(a.start))
            .sort((a, b) => a.start.localeCompare(b.start))
            .forEach((a) => { (map[a.child] ||= []).push(a); });
          setApptsByChild(map);
        })
        // Clear rather than keep: stale chips on a reloaded roster claim
        // appointments that may no longer exist. Rethrown so the screen
        // still reports the failure once, with everything else.
        .catch((e) => { setApptsByChild({}); throw e; }),
    ], 'Could not load the records. Check your connection and refresh.');
  }, [canManage, isAdmin, toast, refreshChildren, revalidateChildren]);
  const load = useCallback(() => loadWith(true), [loadWith]);
  useEffect(() => { loadWith(false); }, [loadWith]);
  const terminator = useTerminateCase({ onDone: () => { setSel(null); load(); refreshActivity(); } });

  // A tile filter lives in the address as ?view=, so a link reproduces the view.
  const tiles = tilesFor({ isPsych, isAdmin });
  const viewParam = searchParams.get('view');
  const askedView = tiles.some((t) => t.key === viewParam && t.key !== 'all') ? viewParam : null;
  const [tile, setTile] = useState(askedView);
  useEffect(() => { if (askedView) { setTile(askedView); setStatus('active'); } }, [askedView]);
  // Only Active has tiles: on the other tabs the filter is simply not applied.
  const tileKey = status === 'active' && tiles.some((t) => t.key === tile) ? tile : null;
  const tileLabel = tiles.find((t) => t.key === tileKey)?.label;
  const withParams = (change) => {
    const next = new URLSearchParams(searchParams);
    Object.entries(change).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    setSearchParams(next, { replace: true });
  };
  const pickTile = (key) => {
    setTile(key);
    if (key) setStatus('active');
    withParams({ view: key, ...(key && searchParams.get('status') ? { status: 'active' } : {}) });
  };
  const pickStatus = (s) => {
    setStatus(s);
    if (s !== 'active' && (tile || viewParam)) { setTile(null); withParams({ view: null }); }
  };

  const setQ = (v) => withParams({ q: v });

  const rows = useMemo(() => children.map((c) => ({
    ...c,
    age: ageFrom(c.birth_date),
    group: ageGroup(ageFrom(c.birth_date)),
    ref: caseRef(c.id),
  })), [children]);

  const counts = { all: rows.length, active: 0, inactive: 0 };
  rows.forEach((c) => { counts[c.status] = (counts[c.status] || 0) + 1; });

  // Adviser: improve alphabetical sorting throughout the system.
  // Both sides composed and with single spaces, so a name saved as N + a
  // combining tilde is found by the same letters typed as one character.
  const fold = (t) => String(t || '').normalize('NFC').toLowerCase().replace(/\s+/g, ' ').trim();
  const wanted = fold(q);
  const visible = rows
    .filter((c) => fold(c.fullname).includes(wanted) || c.ref.toLowerCase().includes(wanted))
    .filter((c) => status === 'all' || c.status === status)
    .filter((c) => !tileKey || inTile(tileKey, c, apptsByChild))
    .filter((c) => !showArchiveColumns || !reasonFilter || termReasons(c.termination).includes(reasonFilter))
    .filter((c) => !isAdmin || !swFilter
      || (swFilter === 'none' ? !c.social_worker : String(c.social_worker) === swFilter))
    .sort((a, b) => sortMode === 'newest'
      // LIFO: the record edited most recently first (ISO text orders as time),
      // newest created breaking a tie.
      ? String(b.updated_at || '').localeCompare(String(a.updated_at || '')) || b.id - a.id
      : a.fullname.localeCompare(b.fullname, undefined, { sensitivity: 'base' }));

  /* Only the table and the phone cards show a page of `visible`; everything
   * else (Export, tiles, Previous/Next child, empty states) uses the whole. */
  const [rowsPer, setRowsPer] = useState(readRows);
  // Anything the person changes about the list goes back to page 1; a
  // background refresh changes none of these and keeps the page.
  const listKey = JSON.stringify([q, status, tileKey, reasonFilter, swFilter, sortMode, rowsPer]);
  // The page also rides in the history entry, so Back from a child's record
  // returns to it; a fresh visit has none and opens at page 1.
  const [at, setAt] = useState(() => {
    const kept = location.state?.recordsPage;
    return { key: listKey, page: kept?.key === listKey && Number.isInteger(kept.page) && kept.page >= 1 ? kept.page : 1 };
  });
  if (at.key !== listKey) setAt({ key: listKey, page: 1 });
  const perPage = rowsPer === 'all' ? visible.length || 1 : Number(rowsPer);
  const pages = pageCount(visible.length, perPage);
  const page = Math.min(at.key === listKey ? at.page : 1, pages);
  const shown = visible.slice((page - 1) * perPage, page === pages ? visible.length : page * perPage);
  const pickRows = (v) => {
    setRowsPer(v);
    try { localStorage.setItem(ROWS_KEY, v); } catch { /* lasts until reload */ }
  };
  // After Previous/Next, a list whose top has scrolled away is brought back.
  const card = useRef(null);
  const turned = useRef(false);
  const goPage = (n) => {
    turned.current = true;
    setAt({ key: listKey, page: n });
    navigate({ pathname: location.pathname, search: location.search }, { replace: true, state: { ...location.state, recordsPage: { key: listKey, page: n } } });
  };
  useLayoutEffect(() => {
    if (!turned.current) return;
    turned.current = false;
    const main = card.current?.closest('main');
    if (main && card.current.getBoundingClientRect().top < main.getBoundingClientRect().top) card.current.scrollIntoView({ block: 'start' });
  }, [page]);

  // The child's page steps through the list as it stood when a record was opened.
  const rememberList = () => saveChildList(visible.map((c) => c.id));
  useEffect(() => { if (sel) rememberList(); }, [sel]); // eslint-disable-line react-hooks/exhaustive-deps

  const STATUS_FILTERS = [
    { key: 'active', label: 'Active' },
    { key: 'inactive', label: 'Archived' },
    { key: 'all', label: 'All' },
  ];
  const dotColor = { active: 'var(--success-500)', inactive: 'var(--text-faint)' };

  /* Columns fold against the CENTRE PANE, not the window. With both rails up a
   * 1600px window leaves this table about 1000px, and sizing it against 1600
   * is what used to push it into a horizontal scroll. */
  // The Active tab's Case Status said "Active" on every row, so there it gives
  // way to what actually varies. Only for those who can act on it (SW, ISA):
  // the facts are the social worker's care gaps. All and Archived keep it.
  const phone = layout.width < 640;
  /* On a narrower pane the child's cell gives way (its small line ends in an
     ellipsis) so the row's menu is never pushed out of sight. */
  const tight = layout.paneWidth < 1000;
  const psychCol = layout.recordsPsychCol && layout.paneWidth >= 880;
  const archiveNote = layout.paneWidth >= 1100;
  const archiveMore = layout.paneWidth >= 900;
  const columns = showArchiveColumns
    ? [
      { key: 'child', label: 'Child' }, ...(archiveMore ? [{ key: 'type', label: 'Case type' }] : []),
      { key: 'on', label: 'Terminated on' }, { key: 'reason', label: 'Reason' },
      ...(archiveMore ? [{ key: 'by', label: 'Terminated by' }] : []), ...(archiveNote ? [{ key: 'note', label: 'Note' }] : []),
      { key: 'act', label: <span className="racco-sr-only">Actions</span> },
    ]
    : [
      { key: 'child', label: 'Child' },
      ...(psychCol ? [{ key: 'psych', label: 'Psychologist' }] : []),
      { key: 'next', label: 'Next session' },
      { key: 'status', label: 'Status' },
      { key: 'act', label: <span className="racco-sr-only">Actions</span>, right: true },
    ];

  // Whatever the fold dropped is appended under the child's name, so a narrow
  // window loses the column and never the fact.
  const subLine = (c) => {
    if (showArchiveColumns) return [c.ref, c.age != null ? `${c.age} yrs` : null, !archiveMore ? c.case_type : null, !archiveMore && c.termination?.terminated_by ? `closed by ${c.termination.terminated_by}` : null].filter(Boolean).join(' · ');
    return [
      c.ref,
      c.age != null ? `${c.age} yrs` : null,
      c.case_type,
      !psychCol ? (c.psychologist_name || (c.pending_assignment ? null : 'no psychologist')) : null,
      !psychCol && c.pending_assignment ? `awaiting ${c.pending_assignment.psychologist_name}` : null,
      // The ISA sees every SW's records, so says whose each is; a SW's list
      // is all theirs, and saying so on every row would be noise.
      isAdmin ? (c.social_worker_name ? `SW ${c.social_worker_name}` : 'No social worker') : null,
    ].filter(Boolean).join(' · ');
  };

  /* The row's quick actions, each only where this account may do it - the same
   * rules as the header search (components/GlobalSearch.jsx childActions) and
   * through the same links, so nothing is widened here and the server checks
   * again. Edit opens the form on this page, as ?edit=<id> would. */
  const rowActions = (c) => {
    const active = c.status === 'active';
    const mine = isPsych && String(c.psychologist) === String(user?.id);
    const items = [{ id: 'open', label: 'Open record', icon: 'folder-open', onSelect: () => setSel(c) }];
    if (active && c.has_case_referral) {
      items.push({ id: 'book', label: 'Book a session', icon: 'calendar-plus', onSelect: () => navigate(`/schedule?book=1&child=${c.id}`) });
    }
    if (active && canManage) {
      items.push({ id: 'referral', label: 'Add a case referral', icon: 'upload', hint: c.has_case_referral ? undefined : 'Needed before a session can be booked', onSelect: () => navigate(`/reports?upload=1&child=${c.id}`) });
    }
    if (active && mine) {
      items.push({ id: 'report', label: 'Upload a report', icon: 'upload', onSelect: () => navigate(`/reports?upload=1&child=${c.id}`) });
    }
    if (canEditRecord(c)) {
      items.push({ id: 'edit', label: 'Edit record', icon: 'pencil', onSelect: () => openEdit(c) });
    }
    return items;
  };
  const rowMenu = (c, size) => (
    <Menu label={`Actions for ${c.fullname}`} size={size} items={rowActions(c)} trigger={<Icon name="more-vertical" size={17} />} />
  );

  /* The next session on the phone card's plain line. The list only knows the
   * coming seven days, so "none" is said as "none in the next 7 days". */
  const nextLine = (c) => {
    const next = (apptsByChild[c.id] || [])[0];
    if (!next) return <span>No session in the next 7 days</span>;
    if (next.start.slice(0, 10) !== agencyToday()) return <span>Next {fmtDay(next.start)}, {fmtTime(next.start)}</span>;
    return <span style={{ color: 'var(--amber-700)', fontWeight: 700 }}>Next today {fmtTime(next.start)}</span>;
  };

  /* The card's line of facts. Nothing to act on lives here, so it stays plain:
   * who and when. */
  const cardLine = (c) => {
    const parts = [
      c.psychologist_name ? <span key="who">{c.psychologist_name}</span> : null,
      c.status === 'active' ? <span key="next">{nextLine(c)}</span> : <span key="closed">Closed</span>,
    ].filter(Boolean);
    return parts.map((part, i) => <Fragment key={part.key}>{i > 0 && ' · '}{part}</Fragment>);
  };

  /* What needs doing, as a phone chip: the same words as the table's Status
   * column, and nothing at all when there is nothing to act on. */
  const statusChip = (c) => {
    if (c.status !== 'active' || !canManage) return null;
    const items = needsAttention(c);
    if (items.length === 0) return null;
    const first = items[0];
    const fix = statusFix(c)(first);
    const inner = <><Icon name={ATTN_ICON[first.tone]} size={14} />{first.label}{items.length > 1 ? ` +${items.length - 1} more` : ''}</>;
    if (!fix) return <Chip tone={first.tone} title={items.map((i) => i.label).join(', ')}>{inner}</Chip>;
    return (
      <button type="button" className="racco-rec-chip racco-btn" data-tone={first.tone} title={items.map((i) => i.label).join(', ')}
        aria-label={`${first.label}${items.length > 1 ? ` +${items.length - 1} more` : ''}: ${FIX_SAYS[first.key]} for ${c.fullname}`}
        onClick={(e) => { e.stopPropagation(); fix(); }}>
        {inner}<Icon name="chevron-right" size={14} />
      </button>
    );
  };

  /* One child as a phone card. Everything the table shows is here, as chips
   * that wrap, so a narrow screen loses nothing (the table folded it all into
   * one grey line that was cut off). */
  const renderCard = (c) => {
    const pending = c.pending_assignment;
    const declined = !pending && !c.psychologist ? c.declined_assignment : null;
    const chip = statusChip(c);
    const sub = [c.ref, c.age != null ? `${c.age} yrs` : null, c.case_type, isAdmin ? (c.social_worker_name ? `SW ${c.social_worker_name}` : 'No social worker') : null].filter(Boolean).join(' · ');
    // The quiet word for the state ends the line under the name: on a line of
    // its own it made nearly every card a row taller.
    const quiet = c.status === 'active' && (!canManage || needsAttention(c).length === 0);
    return (
      <li key={c.id} className="racco-rec-card" data-closed={c.status === 'inactive'} onClick={() => setSel(c)}>
        <div className="racco-rec-card-top">
          <Avatar name={c.fullname} tone={c.status === 'inactive' ? 'neutral' : 'brand'} size={32} />
          <div className="racco-rec-card-main">
            <button type="button" className="racco-rec-card-name" aria-label={`${c.fullname}, case ${c.ref}. Open details.`}
              onClick={(e) => { e.stopPropagation(); setSel(c); }}>{c.fullname}</button>
            <div className="racco-rec-card-sub">
              {sub}
              {/* It carries its own mark (a tick, a dot), so no "·" before it:
                  a wrap would leave one hanging. */}
              {quiet && <>{'\u2002'}<span className="racco-rec-ok">{canManage ? <><Icon name="check" size={13} />All set</> : <PaState child={c} />}</span></>}
            </div>
          </div>
          {showArchiveColumns ? null : rowMenu(c, 44)}
        </div>
        {!showArchiveColumns && <div className="racco-rec-card-line">{cardLine(c)}</div>}
        {(showArchiveColumns || pending || declined || chip) && <div className="racco-rec-card-chips">
          {showArchiveColumns ? (
            <>
              {termReasons(c.termination).map((x) => <Chip key={x}>{x}</Chip>)}
              {c.termination?.date && <Chip tone="faint">Terminated {fmtDate(c.termination.date)}{c.termination.terminated_by ? ` by ${c.termination.terminated_by}` : ''}</Chip>}
            </>
          ) : (
            <>
              {pending && <Chip tone="amber" title="The child joins their records once they accept.">Awaiting {pending.psychologist_name}</Chip>}
              {declined && <Chip tone="danger" title={`${declined.psychologist_name} declined: ${declined.reason}`}>Declined by {declined.psychologist_name}</Chip>}
              {/* "No psychologist" is the status chip's to say (needsAttention);
                  said here too, the card read it twice. A psychologist's own
                  list never has a child without one. */}
              {chip}
            </>
          )}
        </div>}
        {showArchiveColumns && c.termination?.note && <p className="racco-rec-card-note">{c.termination.note}</p>}
        {showArchiveColumns && c.termination?.referral_where && (
          <p className="racco-rec-card-note">Next: {c.termination.referral_where} · {c.termination.referral_who}{c.termination.referral_when ? ` · ${fmtDate(c.termination.referral_when)}` : ''}</p>
        )}
        {showArchiveColumns && (
          <div className="racco-rec-card-actions">
            <button type="button" className="racco-rec-tap" title="View full record" aria-label={`View ${c.fullname}'s record`} onClick={(e) => { e.stopPropagation(); rememberList(); navigate(`/report/child/${c.id}`); }} style={iconBtn('var(--blue-600)', 44)}><Icon name="eye" size={17} /></button>
            {canManage && (
              <button type="button" className="racco-rec-tap" title="Reopen case" aria-label={`Reopen ${c.fullname}'s case`} onClick={(e) => { e.stopPropagation(); setReopening(c); }} style={iconBtn('var(--success-600)', 44)}><Icon name="rotate-ccw" size={17} /></button>
            )}
          </div>
        )}
      </li>
    );
  };

  /* An empty list says WHY it is empty. "No records found" gave the same
   * advice for a typo, an empty archive and a filter that excludes everyone. */
  const emptyList = () => {
    // Before the first answer an empty list is not "no records".
    if (!loaded && listFailed) {
      return (
        <EmptyState icon={<Icon name="alert-triangle" size={24} />} title="The records could not be loaded"
          description="Check your connection, then try again."
          action={<Button variant="secondary" size="sm" onClick={load}>Try again</Button>} />
      );
    }
    const filtered = Boolean((isAdmin && swFilter) || (showArchiveColumns && reasonFilter));
    const clearFilters = () => { setSwFilter(''); setReasonFilter(''); };
    if (wanted) {
      const elsewhere = status !== 'all' && rows.some((c) => fold(c.fullname).includes(wanted) || c.ref.toLowerCase().includes(wanted));
      return (
        <EmptyState icon={<Icon name="folder-search" size={24} />} title={`Nobody matches “${q.trim()}”`}
          description={elsewhere ? `Nothing on the ${status === 'active' ? 'Active' : 'Archived'} tab. A match exists in another tab.` : 'Check the spelling, or try the case ref, like C-0042.'}
          action={(
            <span style={{ display: 'inline-flex', gap: 8, flexWrap: 'wrap', justifyContent: 'center' }}>
              <Button variant="secondary" size="sm" onClick={() => setQ('')}>Clear search</Button>
              {elsewhere && <Button variant="outline" size="sm" onClick={() => setStatus('all')}>Search all records instead</Button>}
            </span>
          )} />
      );
    }
    if (tileKey) {
      const said = { action: 'No active record needs anything right now.', week: 'No active record has a session in the next 7 days.', nopsych: 'Every active record has a psychologist.', pa: 'Every active pre-assessment is finished.', consent: 'Every active record has a signed consent.' };
      return (
        <EmptyState icon={<Icon name="folder-open" size={24} />} title={said[tileKey] || 'Nothing here right now.'}
          action={<Button variant="secondary" size="sm" onClick={() => pickTile(null)}>Clear</Button>} />
      );
    }
    if (filtered) {
      return (
        <EmptyState icon={<Icon name="folder-search" size={24} />} title="Nothing matches these filters"
          description="Another social worker or closing reason may have what you are looking for."
          action={<Button variant="secondary" size="sm" onClick={clearFilters}>Clear filters</Button>} />
      );
    }
    if (status === 'inactive') {
      return <EmptyState icon={<Icon name="archive" size={24} />} title="No closed cases yet." description="A case appears here once it is terminated." />;
    }
    if (status === 'active') {
      return (
        <EmptyState icon={<Icon name="folder-open" size={24} />} title="No active cases yet."
          description={canManage ? 'Add a record to start one.' : 'Cases appear here once they are assigned to you.'}
          action={canManage ? <Button variant="primary" size="sm" onClick={openCreate} iconLeft={<Icon name="user-plus" size={16} />}>Add record</Button> : null} />
      );
    }
    return <EmptyState icon={<Icon name="folder-open" size={24} />} title="No records yet." description={canManage ? 'Add a record to start one.' : undefined} />;
  };

  /* Placeholders the shape of the rows while the first answer is awaited, so
   * the wait is never read as "no records". A failed load says so instead. */
  const skeletons = (
    <>
      <span role="status" className="racco-sr-only">Loading records…</span>
      <div aria-hidden="true">
        {Array.from({ length: 10 }, (_, i) => (
          <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 12, height: phone ? 84 : 53, padding: '0 14px', borderBottom: '1px solid var(--divider-row)' }}>
            <Skeleton width={32} height={32} radius="50%" style={{ flex: 'none' }} />
            <div style={{ flex: 2, display: 'flex', flexDirection: 'column', gap: 7 }}>
              <Skeleton width="55%" height={13} />
              <Skeleton width="75%" height={11} />
            </div>
            {!phone && <><Skeleton style={{ flex: 1 }} /><Skeleton style={{ flex: 1 }} /><Skeleton style={{ flex: 1 }} /></>}
          </div>
        ))}
      </div>
    </>
  );

  /* The toolbar (on a phone only the search box) and the column titles stay in
   * view while the list scrolls. Both heights change with wrapping, and the
   * titles can only stick while the table needs no sideways scroller of its
   * own, so all three are measured. */
  const [stuck, setStuck] = useState({ bar: 0, head: 0, fits: false });
  const barRef = useRef(null);
  const wrapRef = useRef(null);
  useLayoutEffect(() => {
    const bar = barRef.current;
    const wrap = wrapRef.current;
    const table = wrap?.firstElementChild;
    const measure = () => {
      const next = {
        bar: bar ? Math.floor(bar.getBoundingClientRect().height) : 0,
        head: table?.tHead?.offsetHeight || 0,
        fits: Boolean(table) && table.scrollWidth <= wrap.clientWidth,
      };
      setStuck((p) => (p.bar === next.bar && p.head === next.head && p.fits === next.fits ? p : next));
    };
    measure();
    const seen = new ResizeObserver(measure);
    [bar, wrap, table].filter(Boolean).forEach((el) => seen.observe(el));
    return () => seen.disconnect();
  });

  /* Built in the browser from the rows already on screen — there is no export
   * endpoint, and adding one would put a second, differently-scoped copy of
   * the roster behind a URL. This can only ever contain what this account is
   * already looking at. */
  const exportCsv = () => {
    const head = showArchiveColumns
      ? ['Case ref', 'Child', 'Age', 'Case type', 'Terminated on', 'Reasons', 'Terminated by', 'Note', 'Where next', 'Received by', 'Referral date']
      : ['Case ref', 'Child', 'Age', 'Gender', 'Case type', 'Category', 'Case status', 'Psychologist', 'Pre-assessment',
        ...(isAdmin ? ['Social worker'] : [])];
    const body = visible.map((c) => (showArchiveColumns
      ? [c.ref, c.fullname, c.age, c.case_type, c.termination?.date, termReasons(c.termination).join('; '), c.termination?.terminated_by, c.termination?.note,
        c.termination?.referral_where, c.termination?.referral_who, c.termination?.referral_when]
      : [c.ref, c.fullname, c.age, c.gender, c.case_type, c.case_category, c.status === 'active' ? 'Active' : 'Archived', c.psychologist_name, c.pre_assessment_status,
        ...(isAdmin ? [c.social_worker_name || ''] : [])]));
    const csv = [head, ...body].map((r) => r.map(csvCell).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `racco1-records-${agencyToday()}.csv`;
    a.click();
    URL.revokeObjectURL(url);
    // The file is made here, not by the server, so the server cannot know it
    // was made unless told. This is a record of honest use and not a control:
    // it is sent after the file is saved, and a failure to send is nobody's
    // business and never stops or undoes the export.
    api.post('/children/exported/', { rows: visible.length }).catch(() => {});
  };

  const canTerminate = (c) => c.status === 'active'
    && (isAdmin || (isPsych && String(c.psychologist) === String(user?.id)));
  const canEditRecord = (c) => canManage
    || (isPsych && c.status === 'active' && String(c.psychologist) === String(user?.id));

  // Per-user draft key so an unsaved intake typed by one user never leaks
  // into another user's "Add Record" session on a shared workstation.
  const draftKey = `nacc-child-draft:${user?.id ?? 'anon'}`;

  const openCreate = () => {
    setError(''); setFieldErrors(null); setRefusedWith(null);
    let draft = null;
    try { draft = JSON.parse(localStorage.getItem(draftKey) || 'null'); } catch { /* corrupt draft */ }
    const meaningful = draft && Object.entries(draft).some(([k, v]) => !NOT_AN_ANSWER.includes(k) && v);
    // A new token for this submission; a restored draft brings its own back.
    setForm({ ...EMPTY, intake_token: newIntakeToken(), _draft: meaningful ? draft : null });
  };
  // What the form holds for a record is worked out in one place, which the
  // form's own "Load latest" uses too (ChildForm.jsx formFromRecord).
  const openEdit = (c, step) => {
    setError(''); setFieldErrors(null); setRefusedWith(null);
    setForm({ ...formFromRecord(c), _step: step });
  };

  /* What a status in the list opens, for whoever may fix it; null where there
   * is nothing to press (a request still waiting for its answer). */
  const statusFix = (c) => (item) => {
    if (!canManage) return null;
    if (item.key === 'referral') return () => setReferralFor(c);
    if (item.key === 'psych') return item.tone === 'neutral' ? null : () => openEdit(c, 4);
    return () => { rememberList(); navigate(`/report/child/${c.id}?tab=consent`); };
  };

  /* The end dialog of every NEW record (owner, 20 Dec 2026): what was saved,
   * what was asked of a psychologist, and what is still missing, with the
   * three ways on. It replaces the plain "Record added" toast and folds in the
   * branches that used to be separate - "Request sent", the custodian's
   * confirmation text and a referral that did not upload.
   *
   * "Next steps" lists only what is still missing. A social worker's come from
   * the server (brief_facts.next_steps, the same rules as the Dashboard); the
   * ISA gets none there, and a failed or slow answer (> 3 s) falls back to the
   * same short list worked out from what this save knows. */
  const endNewRecord = async ({ saved, name, asking, assignee, referralGiven, referralFailed, referralReason, typedReferralRow, preferred }) => {
    const ref = caseRef(saved.id);
    const fallback = () => {
      const steps = [];
      if (!referralGiven || referralFailed) steps.push('File the case referral (upload it or type who referred the child) - no session can be booked without it.');
      if (!asking) steps.push('Ask a psychologist to take the case.');
      if (!saved.social_worker) steps.push('Assign a social worker.');
      return steps;
    };
    let steps = null;
    // The server gives next_steps to whoever works the record (the SW, the RACC
    // Officer); the ISA gets the on-screen list.
    if (worksRecord(user, saved)) {
      try {
        const facts = await Promise.race([
          getBriefFacts(saved.id),
          new Promise((_, reject) => { setTimeout(() => reject(new Error('slow')), 3000); }),
        ]);
        if (Array.isArray(facts?.next_steps)) steps = facts.next_steps.map((x) => x.text).filter(Boolean);
      } catch { /* the on-screen list below */ }
    }
    if (steps === null) steps = fallback();
    const noSw = !saved.social_worker && isAdmin;
    const swName = saved.social_worker_name
      || socialWorkers.find((w) => String(w.id) === String(saved.social_worker))?.name || '';
    const line = noSw
      ? `${name}'s record is saved. It has no social worker yet - assign one from the record.`
      : isAdmin
        ? `${name}'s record is saved and ${swName ? `is now in ${swName}'s Records` : 'is with its social worker'}.`
        : `${name}'s record is saved and is now in your Records.`;
    const para = { margin: '10px 0 0', fontSize: 14, lineHeight: 1.6, color: 'var(--text-body)' };
    const choice = await notice({
      title: `Record saved - ${ref}`,
      description: line,
      content: (
        <>
          {asking && (
            <p style={para}>
              Request sent to {assignee}. The child joins their records once they accept; their answer comes to your notifications.
              {preferred ? ` You asked for the first session on ${dayAndTime(preferred)}.` : ''}
            </p>
          )}
          {saved.custodian_consent_text && <p style={para}>A confirmation text was sent to the custodian.</p>}
          {typedReferralRow && (
            <div style={{ ...para, display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
              <span style={{ fontWeight: 700 }}>Download the case referral</span>
              <ReferralDocumentButtons row={typedReferralRow} />
            </div>
          )}
          {referralFailed && (
            <Alert tone="warning" icon={<Icon name="alert-triangle" size={18} />} style={{ marginTop: 10 }}>
              The case referral was not saved ({referralReason}). Open the record and add it - no session can be booked without it.
            </Alert>
          )}
          {steps.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <div style={{ fontWeight: 800, fontSize: 13, color: 'var(--text-strong)' }}>Next steps:</div>
              <ol style={{ margin: '4px 0 0', paddingLeft: 20, listStyleType: 'decimal', fontSize: 13.5, lineHeight: 1.55, color: 'var(--text-body)' }}>
                {steps.map((t) => <li key={t}>{t}</li>)}
              </ol>
            </div>
          )}
        </>
      ),
      actions: [{ value: 'open', label: 'Open the record' }, { value: 'another', label: 'Add another record' }],
    });
    if (choice === 'open') setSel(saved);
    else if (choice === 'another') openCreate();
  };

  /* /children?openCreate=1 opens the intake form straight away — it is what the
   * dashboard's "Add Record" action links to. The parameter is cleared once
   * used so a refresh, or a back-navigation, does not reopen the form over
   * whatever the person moved on to. */
  const autoOpenCreate = searchParams.get('openCreate') === '1';
  useEffect(() => {
    if (!autoOpenCreate || form) return;
    openCreate();
    const next = new URLSearchParams(searchParams);
    next.delete('openCreate');
    setSearchParams(next, { replace: true });
    // openCreate is stable enough for this one-shot; re-running on every render
    // would fight the user closing the form.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoOpenCreate, form]);

  /* /children?edit=<id> opens that record's edit form, the way a deep link
   * "Edit on the record" asks. Waits for the list, opens it once, and clears the
   * parameter whether or not the record turned out to be editable here. */
  const editParam = searchParams.get('edit');
  useEffect(() => {
    if (!editParam || form || children.length === 0) return;
    const target = children.find((c) => String(c.id) === editParam);
    const next = new URLSearchParams(searchParams);
    next.delete('edit');
    setSearchParams(next, { replace: true });
    if (target && canEditRecord(target)) openEdit(target);
    else toast.error('That record cannot be edited from here.');
    // One-shot, like openCreate above: depending on the helpers would reopen
    // the form each time it was closed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editParam, form, children]);

  /* One save at a time, from the moment Save is pressed until the whole of it
   * is over: the confirmation, the POST or PUT, the referral upload and the end
   * dialog. A double click, or Enter held down, used to start the save twice
   * and add the child twice (9 Oct 2026: C-0049 and C-0050, one child, two
   * requests for the psychologist to answer). The ref is the guard - it is set
   * in the same tick as the click, before any await, which state is not.
   * `saving` is only what the button shows: it comes on once the request is
   * really going, so the button does not say "Saving…" behind the question.
   *
   * Cancelling the confirmation returns from saveRecord like any other exit,
   * so the guard is released by the finally below. So is a second confirm()
   * opening while this one is up (the form's own "Close without saving?"):
   * the provider settles the first as "no", and it lands here the same way. */
  const savingRef = useRef(false);
  const [saving, setSaving] = useState(false);
  // Resolves true only when the record was saved, so the form can tell the
  // assistant its draft was used (and keep "Revert to my text" when it was not).
  const save = async (e) => {
    e.preventDefault();
    if (savingRef.current) return false;
    savingRef.current = true;
    try {
      return await saveRecord();
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  };

  const saveRecord = async () => {
    const name = form.id ? form.fullname
      : [form.first_name, form.middle_name, form.last_name].filter(Boolean).join(' ');
    // A pick ASKS the psychologist (children/assignment.py): say so before
    // saving, and say it again after, since the record will not show them as
    // the child's psychologist until they accept.
    // Four outcomes, the same four the server reads (ChildViewSet.perform_update):
    // the pick is unchanged; it is somebody new, who is asked; it is nobody;
    // or it is the holder again while a request is open, which withdraws that
    // request and asks nobody - it used to be announced as asking the holder.
    const pick = String(form.psychologist || '');
    const holder = String(form._origPsychologist || '');
    const changing = pick !== String(form._basePsychologist || '');
    const withdrawing = !!form.id && changing && !!pick && pick === holder;
    const asking = !!pick && (!form.id || (changing && pick !== holder));
    const clearing = !!form.id && changing && !pick;
    const assignee = psychologists.find((p) => String(p.id) === String(form.psychologist))?.name
      || 'The psychologist';
    const wasAsked = form.pending_assignment?.psychologist_name || 'the psychologist asked';
    const holderName = form.psychologist_name || assignee;
    const askLine = asking
      ? ` ${assignee} is asked to take the case, and ${name} joins their records once they accept.`
      : withdrawing ? ` The request to ${wasAsked} is withdrawn, and ${name} stays with ${holderName}.` : '';
    const preferred = asking && form.preferred_start ? dayAndTime(form.preferred_start) : '';
    const ok = await confirm({
      description: form.id
        ? `This saves your changes to ${name}'s record.${askLine}`
        : `This adds ${name} to Records. The child's name cannot be changed once the record is saved, so check the spelling.${askLine}`,
      confirmLabel: form.id ? 'Yes, save changes' : 'Yes, add the record',
      details: form.id
        ? [['Asks to take the case', asking ? assignee : null], ['Preferred first session', preferred],
           ['Withdraws the request to', withdrawing ? wasAsked : null],
           ['Stays with', withdrawing ? holderName : null], ['Psychologist', clearing ? 'Unassigned' : null]]
        : [['Category', form.case_category], ['Case type', form.case_type],
           ['Date of birth or given date of birth', fmtDate(form.birth_date)], ['Psychologist', asking ? `${assignee} (asked to accept)` : 'Unassigned'],
           ['Preferred first session', preferred],
           ['Case referral', form.referralFile?.name || (typedAny(typedFromForm(form))
             ? `Referred by ${form.refer_name.trim()}${form.refer_role ? ` (${referrerRoleLabel(form.refer_role)})` : ''}` : null)]],
    });
    if (!ok) return false;
    setSaving(true);
    setError('');
    setFieldErrors(null);
    setRefusedWith(null);
    const payload = { ...form, expected_updated_at: form.updated_at };
    delete payload.age; delete payload.group; delete payload.ref;
    delete payload.psychologist_name; delete payload.social_worker_name;
    delete payload._origPsychologist; delete payload.termination; delete payload.photo;
    delete payload._basePsychologist; delete payload.pending_assignment; delete payload.declined_assignment;
    for (const k of ['_origContact', '_origCustodian', '_origConsent', '_consentFor',
      'custodian_contact_display', 'custodian_sms_consent_at', 'custodian_sms_consent_by_name',
      'custodian_texts', 'custodian_consent_text']) delete payload[k];
    delete payload.updated_at; delete payload._conflict; delete payload._draft; delete payload._record;
    delete payload._step;
    // The form keeps the answers a case type does not ask for, hidden, so a
    // changed mind brings them back. What the final case does not ask is sent
    // blank where the case changed, and as the record held it where it did
    // not: an unrelated edit of an older record sends it back as it came
    // (config/caseData.js unaskedAnswers).
    Object.assign(payload, unaskedAnswers(form, form._record || null));
    // A file, not a column. It is uploaded separately once the child exists,
    // because a CaseReferral needs a child id to belong to.
    const referralFile = form.referralFile || null;
    delete payload.referralFile;
    // Typed details of who referred the child go the same way, to the referral
    // endpoint once the child exists, and never with the child.
    const typedReferral = typedFromForm(form);
    const typedGiven = typedAny(typedReferral);
    for (const k of ['refer_name', 'refer_role', 'refer_on', 'refer_office']) delete payload[k];
    // Medical notes and Recommendation left the form on 21 Dec 2026. A record
    // keeps what it holds, so they are never sent: omitted, never blanked.
    delete payload.medical_notes; delete payload.recommendation;
    const referralGiven = !!referralFile || typedGiven;
    if (!payload.psychologist) payload.psychologist = null;
    // The history choice goes with a request, so only where there is one to
    // make or to keep: never with the holder, and never with nobody.
    if (!pick || pick === holder) delete payload.assignee_sees_history;
    // The preferred first session rides with a request too. Asking the same
    // pending psychologist again may change it, so it goes for any pick that
    // is not the holder; the server ignores it where no request is made.
    if (pick && pick !== holder && payload.preferred_start) {
      payload.preferred_duration = Number(payload.preferred_duration) || 60;
    } else if (form.id && pick && pick !== holder && !payload.preferred_start
        && form._record?.pending_assignment?.preferred_start
        && String(form._record.pending_assignment.psychologist) === String(pick)) {
      // Cleared on an edit that keeps asking the same psychologist: say so.
      payload.preferred_start = null;
      delete payload.preferred_duration;
    } else {
      delete payload.preferred_start; delete payload.preferred_duration;
    }
    // Only when the form holds one: a record loaded before this field existed
    // must not send "none" and quietly take the record off its social worker.
    if (payload.social_worker === '') payload.social_worker = null;
    if (payload.social_worker === undefined) delete payload.social_worker;
    if (!payload.birth_date) delete payload.birth_date;
    // Sent as null, not left out: the form clears the date a case no longer
    // asks for, and leaving it out of the request would keep it on the record.
    for (const f of ['date_of_admission', 'date_of_placement_to_custodian', 'date_found', 'legal_status_date']) {
      if (!payload[f]) payload[f] = null;
    }
    // The date issued goes with the legal status.
    if (!payload.legal_status) payload.legal_status_date = null;
    if (form.id) { delete payload.fullname; delete payload.intake_token; }
    try {
      let saved;
      if (form.id) saved = (await api.put(`/children/${form.id}/`, payload)).data;
      else saved = (await api.post('/children/', payload)).data;
      try { localStorage.removeItem(draftKey); } catch { /* private browsing */ }

      /* The referral goes up straight after, against the id the child has just
         been given. Separately on purpose: a CaseReferral belongs to a child,
         so there is no id to attach it to until the record exists.

         A failure here must be loud. The child IS saved at this point, and a
         quiet failure leaves somebody with a record they cannot book against
         and no idea why — which is exactly the dead end this field was added
         to remove. */
      let referralFailed = false;
      let referralReason = '';
      let typedReferralRow = null;
      if (referralGiven && saved?.id) {
        const fd = new FormData();
        fd.append('child', saved.id);
        if (referralFile) {
          fd.append('file', referralFile);
          fd.append('description', 'Case referral');
        }
        if (typedGiven) {
          fd.append('referrer_name', typedReferral.name.trim());
          fd.append('referrer_role', typedReferral.role);
          if (typedReferral.on) fd.append('referred_on', typedReferral.on);
          if (typedReferral.office.trim()) fd.append('referrer_office', typedReferral.office.trim());
        }
        try {
          const filed = await api.post('/case-referrals/', fd);
          if (typedGiven && filed.data?.referrer_name) typedReferralRow = filed.data;
        } catch (upErr) {
          referralFailed = true;
          referralReason = firstError(upErr.response?.data, 'it could not be filed');
        }
      }

      if (!form.id) {
        // A new record always ends with one end dialog (owner, 20 Dec 2026):
        // what was saved, what was asked, what is still missing.
        const was = form;
        setForm(null);
        load();
        refreshActivity();
        await endNewRecord({
          saved, name, asking, assignee, referralGiven, referralFailed, referralReason, typedReferralRow,
          preferred: was.preferred_start || '',
        });
        return true;
      }

      if (referralFailed) {
        toast.error('Record saved, but the case referral was not saved. '
          + 'Open the record and add it — sessions cannot be booked without it.');
      } else if (!asking && !clearing && !withdrawing) {
        toast.success('Record updated');
      }
      const was = form;
      setForm(null);
      load();
      refreshActivity();
      // The server says when this save texted the custodian: a fresh
      // agreement (children/custodian.py is_fresh_agreement).
      const texted = saved?.custodian_consent_text
        ? ' A confirmation text was sent to the custodian.' : '';
      // The end dialog. "Joins their records once they accept" is the
      // sentence that explains why the row does not show them yet.
      if (asking) {
        await notice({
          title: 'Request sent',
          description: `${assignee} is asked to take ${name}'s case. ${name} joins their records once they `
            + `accept. Their answer comes to your notifications and shows on this record.${texted}`,
          details: [['Record', was.id ? 'Changes saved' : 'Added to Records'], ['Asked', assignee],
            ['Currently with', was.id ? (was.psychologist_name || 'Nobody yet') : null],
            ['Case referral', referralGiven ? (referralFailed ? 'Not saved — add it from the record' : 'On file') : null]],
        });
      } else if (withdrawing) {
        await notice({
          title: 'Request withdrawn',
          description: `${wasAsked} is no longer asked to take ${name}'s case. ${name} stays with ${holderName}.${texted}`,
          details: [['Record', 'Changes saved'], ['Withdrawn', wasAsked], ['Stays with', holderName]],
        });
      } else if (clearing) {
        await notice({
          title: 'Assignment cleared',
          description: [
            was.pending_assignment ? `The request to ${was.pending_assignment.psychologist_name} is withdrawn.` : '',
            was._origPsychologist ? `${was.psychologist_name || 'The psychologist'} no longer holds ${name}'s case.` : '',
            'Pick a psychologist whenever you are ready.',
            texted.trim(),
          ].filter(Boolean).join(' '),
        });
      } else if (texted) {
        await notice({
          title: was.id ? 'Record updated' : 'Record added',
          description: texted.trim(),
        });
      }
      return true;
    } catch (err) {
      /* A new record the server already holds - this very submission, by its
         token. The first attempt got through (a response that never arrived,
         then a retry), so there is nothing to add and nothing to upload: the
         referral went, or failed, with that attempt. */
      if (err.response?.status === 409 && !form.id) {
        const body = err.response.data || {};
        if (body.id) {
          try { localStorage.removeItem(draftKey); } catch { /* private browsing */ }
          setForm(null);
          load();
          refreshActivity();
          toast.success(referralGiven
            ? 'Already saved. Open the record and check its case referral is on file.'
            : 'Already saved');
          // The server already holds this very submission, text included.
          return true;
        }
        const said = body.detail || 'This record was already saved.';
        setError(String(said));
        toast.error(String(said));
        return false;
      }
      if (err.response?.status === 409) {
        const fresh = err.response.data.current;
        setError('');
        setForm((f) => ({ ...f, _conflict: fresh }));
        toast.error('Someone updated this record while you were editing.');
        return false;
      }
      /* Field by field, beside the fields, rather than one line of JSON: the
         form opens the step holding the first field named. */
      const body = err.response?.data;
      const perField = body && typeof body === 'object' && !Array.isArray(body) ? body : null;
      setFieldErrors(perField);
      setRefusedWith(form);
      // The per-field messages are the form's to show, and to take away as
      // each is corrected; only what belongs to no field is said here.
      setError(perField
        ? (perField.detail || perField.non_field_errors?.join(' ') || '')
        : 'Save failed. Please try again.');
      toast.error(typeof perField?.detail === 'string' ? perField.detail
        : 'Could not save the record. Please check the marked fields.');
      return false;
    }
  };

  /* Withdraw the open request from the record form. The form stays open on
   * the holder (or nobody), since the rest of the edit may still be wanted. */
  const withdrawRequest = async () => {
    const pending = form?.pending_assignment;
    if (!pending) return;
    const name = form.fullname;
    if (!(await confirm({
      description: `This withdraws the request to ${pending.psychologist_name}. ${name} `
        + `${form.psychologist_name ? `stays with ${form.psychologist_name}` : 'stays unassigned'}.`,
      confirmLabel: 'Yes, withdraw it',
      details: [['Child', name], ['Asked', pending.psychologist_name]],
    }))) return;
    try {
      await api.post(`/assignment-requests/${pending.id}/withdraw/`);
    } catch (err) {
      load();
      await notice({
        title: 'The request could not be withdrawn', tone: 'warning', icon: 'alert-triangle',
        description: firstError(err.response?.data, 'Could not withdraw the request. Try again.'),
      });
      return;
    }
    const holder = form._origPsychologist ? String(form._origPsychologist) : '';
    setForm((f) => f && ({ ...f, pending_assignment: null, psychologist: holder, _basePsychologist: holder }));
    load();
    refreshActivity();
    await notice({
      title: 'Request withdrawn',
      description: `${pending.psychologist_name} is no longer asked to take ${name}'s case. `
        + 'Pick another psychologist whenever you are ready.',
    });
  };

  /* The duplicate is gone: close the drawer behind the dialog, reload, and say
   * what happened and what comes next. `kept` is the record it repeated. */
  const duplicateRemoved = async (c, result, kept) => {
    setRemoving(null);
    setSel(null);
    load();
    refreshActivity();
    await notice({
      title: 'Duplicate record removed',
      icon: 'trash-2',
      description: `${c.fullname}'s second record (${result.removed}) is deleted. The record to keep is ${result.duplicate_of}.`,
      details: [['Removed', `${result.removed} · ${c.fullname}`],
        ['Kept', kept ? `${result.duplicate_of} · ${kept.fullname}` : result.duplicate_of],
        ['Request to a psychologist', c.pending_assignment
          ? `${c.pending_assignment.psychologist_name} — withdrawn, and they are told why` : null],
        ['Case referral file', c.has_case_referral ? 'Deleted with it' : null],
        ['Recorded', 'In the audit trail']],
    });
  };

  const reopen = async () => {
    const c = reopening;
    const who = previousPsychologistOf(c);
    setReopenBusy(true);
    setReopenError('');
    try {
      // A case taken over at intake is found again by the name typed there;
      // the server will not hand over another worker's case by id alone.
      const body = { ...(c.typed || {}) };
      if (who) {
        body.ask_psychologist = reopenAsk.ask;
        if (reopenAsk.ask && reopenAsk.start) {
          body.preferred_start = reopenAsk.start;
          body.preferred_duration = reopenAsk.duration || 60;
        }
      }
      const { data } = await api.post(`/children/${c.id}/reopen/`, body);
      setReopening(null);
      setSel(null);
      // Reopened from the Add Record duplicate warning: the old record is the
      // one being kept, so the half-typed new one and its draft go.
      if (c.fromForm) {
        setForm(null);
        try { localStorage.removeItem(draftKey); } catch { /* private browsing */ }
      }
      load();
      refreshActivity();
      const asked = data?.psychologist_asked || null;
      const reason = data?.not_asked_reason || '';
      const whose = c.takeover || !isAdmin
        ? 'your Records'
        : (c.social_worker_name ? `${c.social_worker_name}'s Records` : "its social worker's Records");
      const para = { margin: '10px 0 0', fontSize: 14, lineHeight: 1.6, color: 'var(--text-body)' };
      const preferred = asked && reopenAsk.start ? dayAndTime(reopenAsk.start) : '';
      const notAsked = {
        declined_by_user: 'No psychologist was asked - pick one from Edit record.',
        none: 'No psychologist was asked - the case had none. Pick one from Edit record.',
        inactive: 'No psychologist was asked - the one who had the case no longer has an active account. Pick one from Edit record.',
      }[reason] || 'No psychologist was asked - pick one from Edit record.';
      const choice = await notice({
        title: `Case reopened - ${(data?.case_ref || caseRef(c.id))}`,
        description: `It is back in ${whose} and in Pre-Assessment.`,
        content: (
          <>
            <p style={para}>
              {asked
                ? `${asked.name} has been asked to take the case again.${preferred ? ` Suggested first session: ${preferred}.` : ''}`
                : notAsked}
            </p>
            <p style={para}>
              Recommended next: book the next session{asked ? ` once ${asked.name} accepts` : ' once a psychologist holds the case'}.
            </p>
          </>
        ),
        actions: [{ value: 'open', label: 'Open the record' }],
        confirmLabel: 'Done',
      });
      if (choice === 'open') {
        try { const { data: rec } = await api.get(`/children/${c.id}/`); setSel(rec); } catch { /* the list is already reloaded */ }
      }
    } catch (err) {
      const d = err.response?.data;
      const msg = (d && typeof d === 'object' && (d.detail || firstError(d))) || 'Could not reopen the case.';
      setReopenError(String(msg));
    } finally { setReopenBusy(false); }
  };

  // Duplicate-check warning shortcuts (Add Record form): reuse the existing
  // reopen() for archived matches, or just open the active match's drawer.
  // Through the same confirmation as every other reopen. It used to call
  // reopen() with the match as an argument reopen() never read, so it reopened
  // nothing and closed the form anyway.
  const onDupReopen = (m) => setReopening({
    id: m.id, fullname: m.fullname, fromForm: true,
    // Another worker's closed case (or nobody's): reopening makes it this
    // worker's, and the server wants the name it was found by.
    ...(m.yours === false && {
      takeover: true, heldBy: m.held_by,
      typed: { first_name: form?.first_name || '', last_name: form?.last_name || '', birth_date: form?.birth_date || '' },
    }),
  });
  const onDupOpenExisting = (m) => { setForm(null); const c = rows.find((r) => r.id === m.id); if (c) setSel(c); };

  const searchBox = (
        <div className="racco-rec-search">
          <Input
            size="md" style={{ width: 320 }} fullWidth={false}
            placeholder="Search by name or case number" value={q} onChange={(e) => setQ(e.target.value)}
            leading={<Icon name="search" size={16} />} aria-label="Search records by name or case number"
            trailing={q ? (
              <button type="button" className="racco-rec-clear" aria-label="Clear search" onClick={() => setQ('')}
                style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 24, height: 24, padding: 0, border: 'none', background: 'transparent', borderRadius: '50%', color: 'var(--text-muted)', cursor: 'pointer' }}>
                <Icon name="x" size={15} />
              </button>
            ) : null}
          />
        </div>
  );

  return (
    <div style={{ ...PAGE, position: 'relative' }}>
      <PageHeader
        title="Records"
        subtitle={!loaded ? (listFailed ? 'Not loaded' : 'Loading…') : `${counts.all} children · ${counts.active || 0} active · ${counts.inactive || 0} archived`}
      >
        <Button variant="secondary" disabled={!loaded} onClick={exportCsv} iconLeft={<Icon name="download" size={17} />}>Export CSV</Button>
        {canManage && (
          <Button variant="primary" onClick={openCreate} iconLeft={<Icon name="user-plus" size={18} />}>Add record</Button>
        )}
      </PageHeader>

      {/* Asked, not yet theirs: the one place these children appear to a
          psychologist until they answer (components/AssignmentRequests). */}
      {isPsych && <AssignmentRequests onChanged={load} />}

      <RecordsSummary
        rows={rows.filter((c) => c.status === 'active')} apptsByChild={apptsByChild} tiles={tiles}
        value={tileKey} onChange={pickTile} loading={!loaded}
      />

      {/* overflow: clip, not hidden: hidden would make the card a scroller
          and nothing in it could stick to the page. */}
      <div ref={card} className="racco-glass" style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', overflow: 'clip', '--rec-stuck': `${stuck.bar + (stuck.fits ? stuck.head : 0)}px` }}>
        {phone && <div ref={barRef} className="racco-solid racco-rec-toolbar racco-rec-stick" style={TOOLBAR}>{searchBox}</div>}
        {/* Toolbar. Search, the counted status filters and the sort, all in
            the card's own header strip rather than floating above it — the
            filters and the rows they filter belong to the same object. */}
        <div ref={phone ? undefined : barRef} className={phone ? 'racco-rec-toolbar' : 'racco-solid racco-rec-toolbar racco-rec-stick'} style={TOOLBAR}>
          {!phone && searchBox}
          <FilterPills
            label="Filter children by status"
            value={status} onChange={pickStatus}
            options={STATUS_FILTERS.map((f) => ({ ...f, dot: dotColor[f.key], count: loaded ? counts[f.key] || 0 : undefined }))}
          />
          <span style={{ flex: 1 }} />
          {isAdmin && (
            <div className="racco-rec-wide" style={{ width: 200 }}>
              <Select size="sm" value={swFilter} onChange={(e) => setSwFilter(e.target.value)} aria-label="Filter by social worker">
                <option value="">Every social worker</option>
                <option value="none">No social worker yet</option>
                {/* A holder that cannot hold records any more still has its
                    records in the list, so it is here, marked. */}
                {socialWorkers.map((w) => <option key={w.id} value={String(w.id)}>{w.mayHold ? w.name : `${w.name} ${w.active ? '(not a social worker)' : '(inactive)'}`}</option>)}
              </Select>
            </div>
          )}
          {showArchiveColumns && (
            <div className="racco-rec-wide" style={{ width: 210 }}>
              <Select size="sm" value={reasonFilter} onChange={(e) => setReasonFilter(e.target.value)} aria-label="Filter by termination reason">
                <option value="">All termination reasons</option>
                {ALL_CLOSURE_REASONS.map((r) => <option key={r} value={r}>{r}</option>)}
              </Select>
            </div>
          )}
          <Segmented
            label="Sort"
            value={sortMode} onChange={setSortMode}
            options={[{ value: 'newest', label: 'Recently updated' }, { value: 'az', label: 'A–Z' }]}
          />
        </div>

        {tileKey && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 14px', fontSize: 14, color: 'var(--text-body)', borderBottom: '1px solid var(--divider)' }}>
            <span>Showing: <strong style={{ color: 'var(--text-strong)' }}>{tileLabel}</strong></span>
            <button type="button" className="racco-rec-clear" onClick={() => pickTile(null)}
              style={{ border: 'none', background: 'none', padding: '2px 4px', color: 'var(--blue-700)', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 14, cursor: 'pointer' }}>Clear</button>
          </div>
        )}

        {!loaded && !listFailed ? skeletons : visible.length === 0 ? (
          <div className="racco-rec-empty">{emptyList()}</div>
        ) : phone ? (
          <ul className="racco-rec-cards" aria-label="Records">{shown.map(renderCard)}</ul>
        ) : (
          <div ref={wrapRef} className="racco-scroll" style={{ overflowX: stuck.fits ? 'visible' : 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={THEAD_ROW}>
                  {columns.map((h) => (
                    <th key={h.key} scope="col" className={stuck.fits ? 'racco-solid' : undefined} style={{
                      ...TH, fontSize: 12.5, padding: '8px 14px', textAlign: h.right ? 'right' : 'left',
                      ...(stuck.fits ? { position: 'sticky', zIndex: 3, top: `calc(${stuck.bar}px - var(--bleed-y, 0px))`, background: 'var(--ink-25)' } : { position: 'relative' }),
                    }}>{h.label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.map((c) => (
                  /* The row stays clickable for the mouse, but the keyboard and
                     screen readers use the child's name, a real button: a row
                     that is itself role=button cannot hold the buttons in it
                     (Assign, Reopen, the menu). */
                  <tr
                    key={c.id} className="racco-rec-row" onClick={() => setSel(c)}
                    style={{ ...TR, cursor: 'pointer', transition: 'background var(--dur-fast) var(--ease-out)' }}
                    onMouseEnter={(e) => (e.currentTarget.style.background = 'var(--blue-50)')} onMouseLeave={(e) => (e.currentTarget.style.background = 'transparent')}
                  >
                    <td style={{ padding: '6px 14px', ...(tight ? { width: '100%', maxWidth: 0, minWidth: 190 } : { maxWidth: 380 }) }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
                        <Avatar name={c.fullname} tone={c.status === 'inactive' ? 'neutral' : 'brand'} size={32} />
                        <div style={{ minWidth: 0 }}>
                          <button type="button" className="racco-rec-name" aria-label={`${c.fullname}, case ${c.ref}. Open details.`}
                            onClick={(e) => { e.stopPropagation(); setSel(c); }}>{c.fullname}</button>
                          {/* Whatever this width dropped is appended here, so
                              no field is ever actually lost — only moved. */}
                          <div className="racco-rec-sub" title={subLine(c)}>{subLine(c)}</div>
                        </div>
                      </div>
                    </td>
                    {showArchiveColumns ? (
                      <>
                        {archiveMore && <td style={{ ...TD14, whiteSpace: 'nowrap' }}>{c.case_type || '—'}</td>}
                        <td style={{ ...TD14, whiteSpace: 'nowrap' }}>{fmtDate(c.termination?.date) || '—'}</td>
                        <td style={TD14}>{termReasons(c.termination).length
                          ? <span style={{ display: 'inline-flex', gap: 4, flexWrap: 'wrap' }}>{termReasons(c.termination).map((x) => <Badge key={x} tone="neutral" size="sm" dot>{x}</Badge>)}</span> : '—'}</td>
                        {archiveMore && <td style={{ ...TD14, whiteSpace: 'nowrap' }}>{c.termination?.terminated_by || '—'}</td>}
                        {archiveNote && <td style={{ ...TD14, maxWidth: 260 }}>
                          <span style={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', color: 'var(--text-muted)' }} title={c.termination?.note || ''}>
                            {c.termination?.note || '—'}
                          </span>
                        </td>}
                        <td style={{ padding: '6px 14px' }}>
                          <div style={{ display: 'flex', gap: 6 }}>
                            <button title="View full record" aria-label={`View ${c.fullname}'s record`} onClick={(e) => { e.stopPropagation(); rememberList(); navigate(`/report/child/${c.id}`); }} {...hoverLift({ lift: -1, shadow: 'var(--shadow-md)' })} style={iconBtn('var(--blue-600)')}><Icon name="eye" size={15} /></button>
                            {canManage && (
                              <button title="Reopen case" aria-label={`Reopen ${c.fullname}'s case`}
                                onClick={(e) => { e.stopPropagation(); setReopening(c); }}
                                {...hoverLift({ lift: -1, shadow: 'var(--shadow-md)' })} style={iconBtn('var(--success-600)')}><Icon name="rotate-ccw" size={15} /></button>
                            )}
                          </div>
                        </td>
                      </>
                    ) : (
                      <>
                        {psychCol && (
                          <td style={{ ...TD14, fontWeight: 600, whiteSpace: 'nowrap' }}>
                            <PsychologistCell child={c} canManage={canManage} onAssign={() => openEdit(c, 4)} />
                          </td>
                        )}
                        <td style={{ ...TD14, whiteSpace: 'nowrap' }}><NextCell child={c} appts={apptsByChild[c.id]} /></td>
                        <td style={TD14}><StatusCell child={c} canManage={canManage} onFix={statusFix(c)} /></td>
                        <td style={{ padding: '4px 10px 4px 4px', textAlign: 'right', whiteSpace: 'nowrap', width: 1 }}>
                          {/* The chevron says the row opens; the menu holds the
                              quick actions. This used to be a "..." that did
                              nothing but what a click anywhere else did. */}
                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}>
                            <span className="racco-rec-open" aria-hidden="true">
                              <span className="racco-rec-open-word">Open</span>
                              <Icon className="racco-rec-open-chev" name="chevron-right" size={16} />
                            </span>
                            {rowMenu(c, 30)}
                          </span>
                        </td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {loaded && (
          <Pager
            page={page} pages={pages} size={rowsPer} onSize={pickRows} onPage={goPage}
            from={(page - 1) * perPage + 1} to={(page - 1) * perPage + shown.length} count={visible.length}
            total={{ tab: counts[status] || 0, all: rows.length }}
          />
        )}
      </div>

      {canManage && psychologists.length > 0 && <CaseloadCard psychologists={psychologists} />}

      {sel && <ChildDrawer child={sel} upcoming={apptsByChild[sel.id] || []} canEdit={canEditRecord(sel)} canTerminate={canTerminate(sel)} canReopen={canManage} canRemoveDuplicate={isAdmin} others={others} onEdit={() => { openEdit(sel); setSel(null); }} onTerminate={() => terminator.start(sel)} onReopen={() => setReopening(sel)} onRemoveDuplicate={() => setRemoving(sel)} onClose={() => setSel(null)} />}
      {form && <ChildForm form={form} setForm={setForm} draftKey={draftKey} psychologists={psychologists} socialWorkers={isAdmin ? socialWorkers.filter((w) => w.mayHold) : null} blocks={blocks} error={error} isPsych={isPsych} canReopen={canManage} others={others} fieldErrors={fieldErrors} refusedWith={refusedWith} saving={saving} onSubmit={save} onWithdraw={withdrawRequest} onClose={() => setForm(null)} onReopen={onDupReopen} onOpenExisting={onDupOpenExisting} />}
      {terminator.modal}
      {referralFor && <UploadDrawer kind="case_referral" child={referralFor} onClose={() => setReferralFor(null)} onUploaded={load} />}
      {removing && <RemoveDuplicateDialog child={removing} onClose={() => setRemoving(null)} onRemoved={(result, kept) => duplicateRemoved(removing, result, kept)} />}
      {reopening && (
        <ConfirmDialog
          onClose={() => setReopening(null)}
          onConfirm={reopen}
          busy={reopenBusy}
          tone="brand"
          icon={<Icon name="rotate-ccw" size={19} />}
          title={`Reopen ${reopening.fullname}'s case?`}
          description="Records and termination history are kept — nothing is erased by reopening."
          confirmLabel="Reopen the case" cancelLabel="Leave it closed"
        >
          {/* The half people forget, and the half that needs doing next: the
              case comes back with nobody responsible for it. */}
          {reopening.takeover && (
            <Alert tone="info" icon={<Icon name="folder-input" size={18} />}>
              It moves to your records{reopening.heldBy ? <> from <strong>{reopening.heldBy}</strong>, who is notified</> : ''}.
            </Alert>
          )}
          <Alert tone="warning" icon={<Icon name="user-x" size={18} />}>
            Nobody holds the case until a psychologist accepts it. Leave the
            box below ticked to ask them now, or pick one later from Edit record.
          </Alert>
          <ReopenAsk who={previousPsychologistOf(reopening)} value={reopenAsk} onChange={setReopenAsk} disabled={reopenBusy} />
          {reopenError && <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />} style={{ marginTop: 10 }}>{reopenError}</Alert>}
        </ConfirmDialog>
      )}
    </div>
  );
}

