import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { matchPath, useLocation, useNavigate } from 'react-router-dom';
import { askAssistant, getBriefFacts, runFollowup, sendFeedback } from '../api/assistant';
import { WRITE_EVENT } from '../api/client';
import { DOCK_FROM, useAssistant } from '../context/AssistantContext';
import { useAuth } from '../context/AuthContext';
import { useCensus } from '../context/CensusContext';
import { useChildren } from '../context/ChildrenContext';
import { useLayout } from '../context/LayoutContext';
import { Icon, LiveStatus } from '../ui';
import { useDialogBehaviour } from '../ui/useDialogBehaviour';
import { fold, matchChildren } from '../utils/search';
import { clock } from '../utils/time';
import Answer, { Line, headingOf } from './assistant/Answer';
import { Home, HowtoList, ListView, RecordView } from './assistant/NowBoard';
import { useNowBoard, waitingLabel } from './assistant/useNowBoard';
import { RunCard } from './assistant/RunCard';
import { leftWords, useChildRun } from './assistant/useChildRun';
import './assistant/assistant.css';

/* The chatbot, docked on every protected screen.
 *
 * The model picks a tool; the server runs the query and sends back plain data.
 * Nothing rendered here is model prose — every name, date and count below came
 * out of the database under the caller's own scope. That is what makes an
 * invented child name impossible rather than merely unlikely.
 *
 * The echo line is not decoration. A turn can go wrong in exactly one way the
 * validator cannot catch: the model hears "this week" as "today" and produces
 * a plausible answer to a question nobody asked. What was understood is shown
 * above the answer: by the filter beside its heading where there is one, and
 * by the echo line where there is not.
 *
 * Nothing asked yet shows one of three views: `home` (a greeting, one button
 * with the one number of what is waiting, two chips), `list` (what that number
 * counts) and `howto` (topics to browse). On a child's page home is that
 * record instead. A conversation replaces them; New conversation returns.
 * None of them uses the model.
 *
 * How it behaves for the keyboard and a screen reader:
 *  - One toggle (aria-expanded / aria-controls): the header's button from
 *    1024px, the floating launcher below it. Ctrl+/ opens the same panel.
 *  - The panel is a dialog named by its heading. Above 640px it is docked and
 *    leaves the page usable; Esc closes it and focus goes back to whatever
 *    opened it. From 1180 it can be kept beside the page instead: a column of
 *    the shell and a complementary region, closed by Esc the same way. Below 640px it covers the screen, so it is modal: the shared
 *    dialog behaviour (ui useDialogBehaviour) traps Tab, answers Esc and
 *    returns focus, exactly as a Drawer does.
 *  - From 640px "Full screen" under More makes the same element fill the window,
 *    modal in the same way; Esc leaves full screen first, the next Esc closes.
 *  - The conversation is a polite log. A pending reply is aria-busy, and the
 *    box stays readOnly (not disabled) while a typed question waits, so focus
 *    and typing survive the two to nineteen seconds a model takes.
 *  - Starter questions, filters and "Ask about this child" run through
 *    /assistant/followup/ with NO model, so they answer at once, still work
 *    when the model is stopped, and are never held up by a typed question.
 */

/* Fallback only. The real list is served per role by
 * /api/assistant/capabilities/ (fetched in AssistantContext), from the same
 * source as the assistant's own refusal text; these are what shows if that
 * request fails, and they are deliberately the psychologist's, who is the
 * majority of users. They are typed questions. */
const SUGGESTIONS = [
  'Who am I seeing tomorrow?',
  'How many children am I handling?',
  'Who still needs a follow-up?',
];

/* Server-side cap. Mirrored so the user is stopped by a counter rather than a
 * 400 they cannot see coming. */
const MAX_QUESTION = 150;

/* The fixed reasons a 503 carries (assistant/services.py *_CODE). */
const UNAVAILABLE = {
  switched_off: 'The assistant is switched off by the ISA. Everything else still works.',
  runtime_unreachable: 'The model is not answering right now, so typed questions cannot be answered. '
    + 'The starter questions and buttons here do not need it and still work.',
  hosted_not_allowed: 'That is not available on this deployment.',
};
const UNAVAILABLE_DEFAULT = 'The assistant is unavailable right now. Everything else still works.';

const OPENER = /^\s*(tell me about|what about|how is|how's|about|show|find|open|kumusta( na)?( si)?|sino si)\s+/i;

// Which starter questions come first on which screen. Only reorders what the
// server offered.
const FIRST_ON = [
  [/^\/schedule/, ['list_my_appointments', 'find_availability']],
  [/^\/(monitoring|reports?)/, ['list_self_report_flags']],
];

function ordered(examples, path) {
  const first = FIRST_ON.find(([re]) => re.test(path))?.[1];
  if (!first) return examples;
  const rank = (e) => { const i = first.indexOf(e.tool); return i < 0 ? first.length : i; };
  return [...examples].sort((a, b) => rank(a) - rank(b));
}

// A 429 says which of the two hourly limits was hit.
function limitMessage(err, byModel) {
  const seconds = /available in (\d+) second/.exec(err.response.data?.detail || '')?.[1];
  const minutes = seconds ? Math.max(1, Math.ceil(seconds / 60)) : 0;
  const when = minutes ? ` Try again in about ${minutes} minute${minutes === 1 ? '' : 's'}.` : ' Try again later.';
  return byModel
    ? `You have reached the hourly limit for typed questions.${when} The buttons are counted separately and still answer.`
    : `You have reached the hourly limit for the buttons and filters.${when} Typed questions are counted separately.`;
}

function failureOf(err, byModel) {
  // 503 is the assistant switched off or the runtime down; the reason is a
  // fixed code. Neither is an error the user caused.
  const code = err?.response?.status;
  if (code === 503) return UNAVAILABLE[err.response.data?.reason] || UNAVAILABLE_DEFAULT;
  if (code === 429) return limitMessage(err, byModel);
  return 'Something went wrong on the way to the assistant.';
}

/* Three dots, the gesture everyone already reads as "it is working". The words
 * of what is happening are beside them; the live region says them aloud. */
function Typing({ text }) {
  return (
    <div className="as-typing">
      <span aria-hidden="true" className="as-dots">
        {[0, 1, 2].map((i) => (
          <span key={i} className="racco-typing-dot" style={{ animationDelay: `${i * 0.16}s` }} />
        ))}
      </span>
      <span>{text}</span>
    </div>
  );
}

/* The icon each tool's question carries. */
const TOOL_ICON = {
  list_care_gaps: 'clipboard-list',
  list_my_appointments: 'calendar',
  get_statistics: 'bar-chart-3',
  search_children_by_concern: 'search',
  list_self_report_flags: 'alert-circle',
  list_unassigned_children: 'user-x',
  find_availability: 'clock',
  count_people: 'users',
  get_child_summary: 'user-round-search',
};
const iconFor = (s) => TOOL_ICON[s.tool] || 'message-square';
const labelOf = (s) => (typeof s === 'string' ? s : s.label);

/* A suggestion pill, for the starter questions, a child's and the follow-ups
 * under an answer, so they cannot drift apart. */
function Chip({ children, onClick, disabled = false, icon }) {
  return (
    <button type="button" className="as-chip" onClick={onClick} disabled={disabled}>
      {icon && <Icon name={icon} size={15} aria-hidden="true" />}
      <span>{children}</span>
    </button>
  );
}

function Chips({ children, label }) {
  return <div role="group" aria-label={label} className="as-chips">{children}</div>;
}

/* An answer's arguments that can be changed in place. */
function Filters({ turn, onChange }) {
  if (!turn.filters?.length) return null;
  return (
    <div className="as-filters">
      {turn.filters.map((f) => {
        const current = turn.choice?.param === f.param
          ? turn.choice.index
          : Math.max(0, f.options.findIndex((o) => o.value === f.value));
        return (
          <label key={f.param}>
            <span>{f.label}</span>
            <select value={current} onChange={(e) => onChange(turn, f, Number(e.target.value))}>
              {f.options.map((o, i) => <option key={o.label} value={i}>{o.label}</option>)}
            </select>
          </label>
        );
      })}
    </div>
  );
}

/* Did this answer help? The verdict lands on the same log row as the answer,
 * which is what lets an administrator see an answer that LOOKED fine and was
 * not — the one failure no amount of logging on the server can detect. */
function Feedback({ rated, onRate }) {
  if (rated === 'helpful' || rated === 'not_helpful') {
    return <div className="as-rate">Thanks, noted.</div>;
  }
  return (
    <div className="as-rate">
      <span>{rated === 'error' ? "Couldn't save that. Try again?" : 'Did this help?'}</span>
      <button type="button" className="as-thumb" aria-label="This answer helped"
              onClick={() => onRate('helpful')}>
        <Icon name="thumbs-up" size={13} />
      </button>
      <button type="button" className="as-thumb" aria-label="This answer did not help"
              onClick={() => onRate('not_helpful')}>
        <Icon name="thumbs-down" size={13} />
      </button>
    </div>
  );
}

/* What the header line says, from what is known: the
 * administrator's switch (capabilities), and how the last typed question went.
 * Green means the model answered; nothing else is dressed as working. */
// A header line only where something is wrong.
function statusOf({ enabled, health, hosted }) {
  if (!enabled || health === 'off') {
    return { key: 'off', text: 'Switched off by the ISA', dot: 'var(--ink-400)', ink: 'var(--text-muted)' };
  }
  if (health !== 'down') return null;
  return {
    key: 'down', dot: 'var(--warning-500)', ink: 'var(--warning-700)',
    text: hosted ? 'The hosted model is not answering' : 'The local model is not running',
  };
}

export default function AssistantPanel() {
  // Open state lives in the context so a quick action can open this panel;
  // nothing outside the component could reach a useState here.
  const {
    open, closeAssistant, toggleAssistant, caps, enabled, drafting,
    request, takeRequest, record, pinned, setPinned, quiet,
  } = useAssistant();
  const { user } = useAuth();
  const { refreshAll, refreshIfStale, failed: censusFailed } = useCensus();
  const role = user?.role_name;
  const firstName = (user?.fullname || user?.username || '').split(' ')[0];
  const { width, dockOpen: docked, utilityIconsOn } = useLayout();
  const narrow = width < 640;
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const panelId = 'assistant-panel';
  const titleId = useId();

  const [question, setQuestion] = useState('');
  const [turns, setTurns] = useState([]);
  // 'unknown' until a typed question has been tried; then what happened.
  const [health, setHealth] = useState('unknown');
  const [slow, setSlow] = useState(false);
  // 'home' | 'list' | 'howto', what shows before (or instead of) a conversation.
  const [view, setView] = useState('home');
  const [menu, setMenu] = useState(false);
  const [info, setInfo] = useState(false);
  const moreBox = useRef(null);
  const moreButton = useRef(null);
  const infoBox = useRef(null);
  const infoButton = useRef(null);
  const listButton = useRef(null);
  const viewHead = useRef(null);
  const wantFocus = useRef(null);
  const scroller = useRef(null);
  const form = useRef(null);
  const input = useRef(null);
  const launcher = useRef(null);
  // From 1024px the header carries the button, so no launcher floats over the
  // page; focus goes to whichever of the two is there.
  const door = useCallback(
    () => launcher.current || document.querySelector('[aria-controls="assistant-panel"]'),
    [],
  );
  const opener = useRef(null);
  const wasOpen = useRef(false);
  const boardRef = useRef(null);
  const nextId = useRef(0);
  const focusTurn = useRef(null);
  // The typed question that is out (only a second TYPED one waits), the chips
  // already running, and the newest request per turn for its filters.
  const typing = useRef(null);
  const running = useRef(new Set());
  const latest = useRef(new Map());
  const clears = useRef(0);

  const typed = turns.find((t) => t.pending && t.byModel);
  const busy = Boolean(typed);
  const pending = turns.some((t) => t.pending);
  const hosted = !drafting;
  const status = statusOf({ enabled, health, hosted });
  const { board, ready, failed, total, retry, desk } = useNowBoard(boardRef);
  const officer = role === 'Officer';
  const workload = officer ? desk.data?.workload?.social_workers : undefined;
  const topics = (caps?.howto ?? []).filter((g) => g.topics?.length);

  // Another person starts with a new conversation; a reply that is still on
  // its way belongs to a turn that is gone, so it lands nowhere.
  const userId = user?.id;
  const clear = useCallback(() => {
    clears.current += 1;
    typing.current = null;
    running.current.clear();
    latest.current.clear();
    setTurns([]);
    setQuestion('');
    setView('home');
  }, []);
  useEffect(() => { clear(); setHealth('unknown'); }, [userId, clear]);

  // A fresh answer that says it is on again lifts the "switched off" a refused
  // question left behind.
  useEffect(() => { if (enabled) setHealth((h) => (h === 'off' ? 'unknown' : h)); }, [enabled, caps]);

  // Honest stages for a typed question: after four seconds, say it is slow.
  const typedId = typed?.id;
  useEffect(() => {
    setSlow(false);
    if (typedId == null) return undefined;
    const timer = setTimeout(() => setSlow(true), 4000);
    return () => clearTimeout(timer);
  }, [typedId]);
  const stage = busy
    ? (slow ? 'Still working. The buttons below answer at once.' : 'Reading your question')
    : '';
  const off = status?.key === 'off';
  const examples = ordered(caps?.examples ?? SUGGESTIONS, pathname);

  // The newest turn starts at the top of the view, so its heading is read
  // before a long answer.
  const count = turns.length;
  const shownCount = useRef(0);
  const inRun = useRef(false);
  useEffect(() => {
    if (!open) { shownCount.current = -1; return undefined; }
    // The topics and the list start at the top of their own.
    if (view !== 'home') return undefined;
    const toRun = inRun.current && shownCount.current === -1;
    shownCount.current = count;
    const frame = requestAnimationFrame(() => {
      const box = scroller.current;
      const last = box?.querySelector('[data-turn]:last-of-type');
      if (box) box.scrollTop = last && !toRun ? last.offsetTop - 10 : 0;
    });
    return () => cancelAnimationFrame(frame);
  }, [open, count, pending, view]);

  useEffect(() => { if (open) refreshIfStale(); }, [open, refreshIfStale]);
  const { refreshIfStale: refreshDesk } = desk;
  useEffect(() => { if (open) refreshDesk?.(); }, [open, refreshDesk]);
  useEffect(() => { if (!open) { setView('home'); setMenu(false); setInfo(false); } }, [open]);

  // Focus follows a view the person moved to; a new view starts at the top.
  useEffect(() => {
    const want = wantFocus.current;
    wantFocus.current = null;
    if (scroller.current && view !== 'home') scroller.current.scrollTop = 0;
    if (want) (want === 'home' ? listButton.current || input.current : viewHead.current)?.focus();
  }, [view]);
  const showView = (next) => { wantFocus.current = next; setView(next); };

  // The two popovers close on a press outside them.
  useEffect(() => {
    if (!menu && !info) return undefined;
    const outside = (e) => {
      const path = e.composedPath();
      if (!path.includes(moreBox.current)) setMenu(false);
      if (!path.includes(infoBox.current)) setInfo(false);
    };
    document.addEventListener('pointerdown', outside, true);
    return () => document.removeEventListener('pointerdown', outside, true);
  }, [menu, info]);

  /* One child at a time. Focus follows the new child only when moving was
   * pressed in the panel, never because figures arrived. */
  const run = useChildRun();
  const runHead = useRef(null);
  const bar = useRef(null);
  const wantRunHead = useRef(false);
  useEffect(() => {
    if (!wantRunHead.current) return;
    wantRunHead.current = false;
    runHead.current?.focus();
  }, [run.active, run.position, run.atEnd]);
  const moveRun = (how) => { wantRunHead.current = true; setView('home'); run[how](); };
  const endRun = () => {
    run.end();
    requestAnimationFrame(() => {
      const box = scroller.current;
      (box?.querySelector('.as-home, .as-view') || box || door())?.focus();
    });
  };
  const showBar = run.active && !open;
  // The page can still be scrolled clear of the bar.
  useEffect(() => {
    if (!showBar) return undefined;
    document.body.classList.add('as-has-run-bar');
    return () => document.body.classList.remove('as-has-run-bar');
  }, [showBar]);

  const floating = !showBar && !docked && !utilityIconsOn;
  // The scrolling column keeps room at its foot, so the launcher never sits on
  // a page's last button.
  useEffect(() => {
    if (!floating) return undefined;
    document.body.classList.add('as-has-launcher');
    return () => document.body.classList.remove('as-has-launcher');
  }, [floating]);

  /* The launcher slides away while the page is read downward and comes back on
   * the way up, at the foot, on a new screen, and for the keyboard (the CSS
   * leaves a focus-visible one alone). A page that does not scroll sends no
   * scroll, so it is always there. */
  const [tucked, setTucked] = useState(false);
  useEffect(() => {
    setTucked(false);
    if (!floating) return undefined;
    let last = 0;
    const onScroll = (e) => {
      const box = e.target;
      if (!box.matches?.('.racco-shell main')) return;
      const y = box.scrollTop;
      if (y <= 0 || y + box.clientHeight >= box.scrollHeight - 4) setTucked(false);
      else if (Math.abs(y - last) < 6) return;
      else setTucked(y > last);
      last = y;
    };
    document.addEventListener('scroll', onScroll, true);
    return () => document.removeEventListener('scroll', onScroll, true);
  }, [floating, pathname]);

  // Whatever had focus when the panel opened gets it back when it closes (the
  // header button, the launcher, the page's own control) - the launcher when
  // that is gone. Taken in a layout effect: it runs before the dialog
  // behaviour moves focus in.
  useLayoutEffect(() => {
    if (open && !wasOpen.current) {
      const at = document.activeElement;
      opener.current = at && at !== document.body ? at : null;
    }
  }, [open]);
  useEffect(() => {
    if (open && !quiet.current) {
      // On a phone a run opens on the child, not on the keyboard.
      if (narrow && inRun.current) runHead.current?.focus();
      else input.current?.focus();
    } else if (!open && wasOpen.current) {
      const back = opener.current && document.contains(opener.current)
        ? opener.current : bar.current || door();
      back?.focus();
      opener.current = null;
    }
    wasOpen.current = open;
    // Only the moment of opening or closing moves focus, not a resize.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  /* What the box offers while a name or a question is being typed. The names
   * come from the list this account already downloads, so nothing is asked of
   * anybody and nothing reaches the model. */
  const { children: kids, revalidate } = useChildren();
  useEffect(() => { if (open) revalidate().catch(() => {}); }, [open, revalidate]);
  const [typingFocus, setTypingFocus] = useState(false);
  const [hiddenFor, setHiddenFor] = useState(null);
  const [active, setActive] = useState(-1);
  const listId = useId();
  const needle = fold(question.trim());
  // "Tell me about Ana" offers Ana too.
  const nameTyped = question.replace(OPENER, '');
  const offered = (needle.length >= 2 && !off && !busy && typingFocus && hiddenFor !== question)
    ? [
      ...(nameTyped.trim().length < 2 ? [] : matchChildren(kids, nameTyped))
        .filter((m) => m.field === null)
        .sort((a, b) => Number(a.child.status === 'inactive') - Number(b.child.status === 'inactive'))
        .slice(0, 3)
        .map((m) => ({ key: `child-${m.child.id}`, child: m.child, text: `Tell me about ${m.child.fullname}` })),
      ...examples.filter((e) => fold(labelOf(e)).includes(needle))
        .slice(0, 2)
        .map((e) => ({ key: `q-${labelOf(e)}`, question: e, text: labelOf(e) })),
    ]
    : [];
  const sugOpen = offered.length > 0;
  const at = active < offered.length ? active : -1;
  useEffect(() => { setActive(-1); }, [question]);

  // Full screen lasts until the panel closes; under 640px it is full already.
  const [full, setFull] = useState(false);
  const isFull = open && full && !narrow;
  const modal = open && (narrow || isFull);
  useEffect(() => { if (!open) setFull(false); }, [open]);
  const fullPressed = useRef(false);
  // The column rewraps between the two widths, so the line being read is held
  // by element, not by scroll offset.
  const place = useRef(null);
  const toggleFull = (next) => {
    const box = scroller.current;
    const top = box.getBoundingClientRect().top;
    const line = box.scrollTop > 0 && [...box.querySelectorAll('[data-turn] :is(h3, li, p, button)')]
      .find((el) => el.getBoundingClientRect().bottom > top);
    place.current = line ? [line, line.getBoundingClientRect().top - top] : null;
    setFull(next);
  };
  useLayoutEffect(() => {
    const [line, offset] = place.current || [];
    place.current = null;
    const box = scroller.current;
    if (line?.isConnected) box.scrollTop += line.getBoundingClientRect().top - box.getBoundingClientRect().top - offset;
  }, [isFull]);

  // Below 640px and in full screen the panel is modal: Tab stays inside, Esc
  // closes (full screen first), and focus returns, from the one place that
  // already does this for Drawer and Modal.
  const dialogRef = useDialogBehaviour({
    active: modal, onClose: isFull ? () => toggleFull(false) : closeAssistant,
    closeOnEscape: !sugOpen && !menu && !info,
  });
  // The dialog behaviour moves focus as it turns on; the pressed button keeps
  // it. Must stay below the hook, so this effect runs after its own.
  useEffect(() => {
    if (!fullPressed.current) return;
    fullPressed.current = false;
    moreButton.current?.focus();
  }, [full]);
  const onKeyDown = (e) => {
    if (e.key === 'Escape' && (menu || info)) {
      e.preventDefault();
      (menu ? moreButton : infoButton).current?.focus();
      setMenu(false);
      setInfo(false);
    } else if (e.key === 'Escape' && !modal && !e.defaultPrevented) {
      e.preventDefault();
      closeAssistant();
    }
  };

  /* The record that is open, until it is set aside or the page changes. */
  const match = matchPath('/report/child/:id', pathname);
  const routeId = /^\d+$/.test(match?.params.id ?? '') ? Number(match.params.id) : null;
  const [dismissed, setDismissed] = useState(false);
  useEffect(() => { setDismissed(false); }, [pathname]);
  const followId = dismissed ? null : routeId;
  const followName = String(record?.id) === String(followId) && record?.name ? record.name : 'This child';

  const [facts, setFacts] = useState({ key: '', data: null, failed: false });
  const factsKey = followId == null ? '' : `${userId}:${followId}`;
  const factsSeq = useRef(0);
  const loadFacts = useCallback(() => {
    if (!factsKey) return undefined;
    const mine = ++factsSeq.current;
    return getBriefFacts(followId)
      .then((data) => { if (mine === factsSeq.current) setFacts({ key: factsKey, data, failed: false }); })
      .catch(() => {
        if (mine !== factsSeq.current) return;
        setFacts((f) => ({ key: factsKey, data: f.key === factsKey ? f.data : null, failed: true }));
      });
  }, [factsKey, followId]);
  useEffect(() => { if (open) loadFacts(); }, [open, loadFacts]);
  // And again after a save, once the saves have settled. The old ones stay up.
  useEffect(() => {
    if (!open) return undefined;
    let timer = null;
    const onWrite = () => { clearTimeout(timer); timer = setTimeout(loadFacts, 1500); };
    window.addEventListener(WRITE_EVENT, onWrite);
    return () => { clearTimeout(timer); window.removeEventListener(WRITE_EVENT, onWrite); };
  }, [open, loadFacts]);
  const shown = facts.key === factsKey ? facts : { data: null, failed: false };

  const patch = useCallback((id, change) => {
    setTurns((prev) => prev.map((t) => (t.id === id ? { ...t, ...change } : t)));
  }, []);

  // One path for a typed question, a follow-up chip and a starter: the turn
  // appears at once, the answer replaces the dots, and a failure never breaks
  // the panel. `byModel` is a typed question, the only kind that proves the
  // model is running.
  const submit = useCallback(async (asked, run, byModel, key, sent) => {
    if (!asked || (byModel ? typing.current : running.current.has(key))) return;
    const id = (nextId.current += 1);
    const cleared = clears.current;
    if (byModel) typing.current = id;
    else running.current.add(key);
    // The box keeps focus for a typed question. A chip must not raise a phone's
    // keyboard: there the new answer's heading takes focus. On a wide screen
    // the box takes it only where the pressed chip leaves with the board.
    const pressed = document.activeElement;
    const fromBox = form.current?.contains(pressed);
    if (!fromBox && narrow) focusTurn.current = id;
    setView('home');
    setTurns((prev) => [...prev, { id, asked, sent, byModel, pending: true }]);
    if (fromBox || (!narrow && boardRef.current?.contains(pressed))) input.current?.focus();

    let answered;
    try {
      answered = await run();
      // A how-to is answered by rule: it says nothing about the model.
      if (answered?.tool !== 'howto') setHealth((h) => (byModel ? 'ok' : h === 'off' ? 'unknown' : h));
    } catch (err) {
      if (err?.response?.status === 503) {
        setHealth(err.response.data?.reason === 'switched_off' ? 'off' : 'down');
      }
      answered = { ok: false, message: failureOf(err, byModel) };
    }
    if (typing.current === id) typing.current = null;
    running.current.delete(key);
    // A conversation cleared meanwhile has no turn of this id.
    if (cleared !== clears.current) return;
    patch(id, { ...answered, pending: false, at: Date.now() });
    // The answer is in the conversation, so that is what shows.
    setView('home');
    // A follow-up chip leaves once a newer answer lands.
    if (document.activeElement === document.body) {
      if (narrow) scroller.current?.querySelector(`[data-id="${id}"] h3`)?.focus({ preventScroll: true });
      else input.current?.focus();
    }
  }, [patch, narrow]);
  useLayoutEffect(() => {
    if (focusTurn.current == null) return;
    scroller.current?.querySelector(`[data-id="${focusTurn.current}"] h3`)?.focus({ preventScroll: true });
    focusTurn.current = null;
  }, [turns]);

  const send = useCallback((text) => {
    const asked = (text ?? '').trim();
    if (!asked || typing.current) return;
    setQuestion('');
    submit(asked, () => askAssistant(asked), true);
  }, [submit]);

  // A chip runs the call it was offered, without the model. The user's side of
  // the conversation shows the chip's own words, as if they had typed them —
  // and anything half-typed in the box is left alone.
  const follow = useCallback(
    (f) => submit(f.label, () => runFollowup(f), false, JSON.stringify([f.tool, f.args])),
    [submit],
  );

  // Picking a name asks by the child's number. The name is only drawn here:
  // what is sent says "this child".
  const askAbout = (child) => submit(
    `Tell me about ${child.fullname}`,
    () => runFollowup({ label: 'Tell me about this child', tool: 'get_child_summary', args: { child_id: child.id } }),
    false, JSON.stringify(['get_child_summary', child.id]), 'Tell me about this child',
  );
  const pick = (item) => {
    setQuestion('');
    input.current?.focus();
    if (item.child) askAbout(item.child);
    else if (typeof item.question === 'string') send(item.question);
    else follow(item.question);
  };
  const onBoxKey = (e) => {
    if (!sugOpen) return;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      const n = offered.length;
      setActive(e.key === 'ArrowDown' ? (at + 1) % n : (at <= 0 ? n - 1 : at - 1));
    } else if (e.key === 'Enter' && at >= 0) {
      e.preventDefault();
      pick(offered[at]);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      setHiddenFor(question);
    }
  };

  // A card drawn from what is already here: no request is made.
  const addLocal = (asked, result) => {
    const id = (nextId.current += 1);
    if (narrow) focusTurn.current = id;
    setView('home');
    setTurns((prev) => [...prev, { id, asked, ok: true, local: true, result, at: Date.now() }]);
    if (!narrow) input.current?.focus();
  };
  const openTopic = (topic) => addLocal(topic.title, { kind: 'howto', topic, who: '', lead: '' });
  const topicById = (id) => topics.flatMap((g) => g.topics).find((t) => t.id === id);

  // A filter runs the same tool again and replaces that answer where it is,
  // leaving the old one up until the new one lands.
  const refine = async (turn, f, index) => {
    const args = { ...(turn.wanted ?? turn.args) };
    const { value } = f.options[index];
    if (value === null) delete args[f.param];
    else args[f.param] = value;
    const seq = (latest.current.get(turn.id) || 0) + 1;
    latest.current.set(turn.id, seq);
    patch(turn.id, { refreshing: true, wanted: args, choice: { param: f.param, index }, problem: '' });
    const done = { refreshing: false, wanted: undefined, choice: null };
    try {
      const answer = await runFollowup({ tool: turn.tool, args, label: turn.sent || turn.asked });
      if (latest.current.get(turn.id) !== seq) return;
      patch(turn.id, answer.ok
        ? {
          ...done, ...answer, args: answer.args ?? args, filters: answer.filters ?? [],
          suggestions: answer.suggestions, rated: undefined, at: Date.now(),
        }
        : { ...done, problem: answer.message });
    } catch (err) {
      if (latest.current.get(turn.id) !== seq) return;
      patch(turn.id, { ...done, problem: failureOf(err, false) });
    }
  };

  // A door that brings a request (the child's page, the header search): the
  // child's chips, or the typed question the person chose to send.
  useEffect(() => {
    if (!open || !request) return;
    takeRequest();
    // Behind the topics or the list it would not be seen.
    setView('home');
    if (request.child) {
      // With nothing asked yet, the record that is open already offers them -
      // except during a run, which takes the record's place.
      if (request.child.id === routeId && turns.length === 0 && !run.active) {
        setDismissed(false);
        if (scroller.current) scroller.current.scrollTop = 0;
        input.current?.focus();
      } else setTurns((prev) => [...prev, { id: (nextId.current += 1), context: request.child }]);
    } else if (request.ask) {
      if (typing.current) setQuestion(request.ask.slice(0, MAX_QUESTION));
      else send(request.ask.slice(0, MAX_QUESTION));
    }
  }, [open, request, takeRequest, send, routeId, turns.length, run.active]);

  // Optimistic: the thanks shows at once, and only a failed save brings the
  // buttons back. Rating is a courtesy the user does us; making them wait on
  // it is how nobody rates anything.
  const rate = useCallback(async (id, job, verdict) => {
    patch(id, { rated: verdict });
    try {
      await sendFeedback(job, verdict === 'helpful' ? 'accepted' : 'discarded');
    } catch {
      patch(id, { rated: 'error' });
    }
  }, [patch]);

  // A followed link has to get the panel out of the way of the page.
  const onNavigate = () => {
    if (narrow) closeAssistant();
    else if (isFull) toggleFull(false);
  };
  const go = (to) => { onNavigate(); navigate(to); };

  const empty = turns.length === 0;
  const lastAnswered = turns.filter((t) => t.asked && !t.pending).at(-1)?.id;
  const sendable = !busy && !off && question.trim().length > 0;
  inRun.current = run.active;
  const runName = run.name || 'This child';
  const barText = run.atEnd
    ? (run.summary ? `${run.summary.clear} of ${run.summary.total} clear` : 'Last one done')
    : `${run.position} of ${run.total} · ${runName}${run.loaded ? ` · ${leftWords(run.open)}` : ''}`;
  let runSaid = '';
  if (run.active && run.loaded) {
    runSaid = run.atEnd
      ? `That was the last one. ${barText}.`
      : `Child ${run.position} of ${run.total}, ${runName}. ${run.open ? `${run.open} ${run.open === 1 ? 'thing' : 'things'} left.` : 'Nothing left.'}`;
  }

  const childChips = (child) => (
    <Chips label="Questions about this child">
      <Chip disabled={off}
            onClick={() => follow({ label: 'Tell me about this child', tool: 'get_child_summary', args: { child_id: child } })}>
        Tell me about this child
      </Chip>
      <Chip disabled={off}
            onClick={() => follow({ label: 'What is left to do for this child?', tool: 'list_care_gaps', args: { child_id: child } })}>
        What is left to do for this child?
      </Chip>
    </Chips>
  );
  const starterChip = (s) => (typeof s === 'string'
    ? <Chip key={s} disabled={busy} onClick={() => send(s)}>{s}</Chip>
    : <Chip key={s.label} icon={iconFor(s)} onClick={() => follow(s)}>{s.label}</Chip>);
  // The button above already asks "what needs me", so that one is not repeated.
  // A social worker's is the schedule.
  const firstAsk = (role === 'Staff' && examples.find((e) => e.tool === 'list_my_appointments'))
    || examples.find((e) => e.tool !== 'list_care_gaps');
  const howChip = topics.length > 0 && (
    <Chip onClick={() => showView('howto')}>How do I…?</Chip>
  );
  const homeChips = ((!off && firstAsk) || howChip) && (
    <Chips label="Questions to start with">
      {!off && firstAsk && starterChip(firstAsk)}
      {howChip}
    </Chips>
  );

  // The More menu: only what can be done right now.
  const closeMenu = () => { moreButton.current?.focus(); setMenu(false); };
  const menuItems = [
    !empty && {
      icon: 'plus', label: 'New conversation',
      run: () => { clear(); setMenu(false); input.current?.focus(); },
    },
    width >= DOCK_FROM && !isFull && {
      icon: pinned ? 'pin-off' : 'pin', label: pinned ? 'Float again' : 'Keep beside the page',
      run: () => { closeMenu(); setPinned(!pinned); },
    },
    !narrow && {
      icon: isFull ? 'minimize-2' : 'maximize-2', label: isFull ? 'Exit full screen' : 'Full screen',
      run: () => { closeMenu(); fullPressed.current = true; toggleFull(!isFull); },
    },
    topics.length > 0 && {
      icon: 'help-circle', label: 'How do I…?',
      run: () => { setMenu(false); showView('howto'); },
    },
    !off && {
      icon: 'message-square', label: 'What can I ask?',
      run: () => {
        setMenu(false);
        addLocal('What can I ask?', {
          kind: 'ask', all: true,
          text: `${caps?.can_ask ?? 'I answer from your own records.'} English or Tagalog.`,
        });
      },
    },
  ].filter(Boolean);

  return (
    <>
      {showBar && (
        <div className="racco-no-print as-runbar">
          <button ref={bar} type="button" className="as-runbar-main" aria-expanded={false}
                  aria-keyshortcuts="Control+/ Meta+/" title="Open the assistant (Ctrl+/)"
                  onClick={toggleAssistant}>
            {barText}
          </button>
          <button type="button" className="as-amber"
                  onClick={run.atEnd ? () => { run.end(); requestAnimationFrame(() => door()?.focus()); } : run.next}>
            {run.atEnd ? 'End' : 'Next'}
          </button>
        </div>
      )}
      <LiveStatus text={runSaid} />
      {floating && <button
        ref={launcher}
        type="button"
        onClick={toggleAssistant}
        className="racco-no-print racco-assistant-launcher racco-btn"
        data-open={open}
        data-tucked={tucked && !open}
        aria-expanded={open}
        aria-controls={panelId}
        aria-keyshortcuts="Control+/ Meta+/"
        aria-label={waitingLabel(total)}
        title="Ask the assistant (Ctrl+/)"
      >
        <Icon name={open ? 'x' : 'sparkles'} size={26} aria-hidden="true" />
        {total > 0 && <span aria-hidden="true" className="as-count">{total > 99 ? '99+' : total}</span>}
      </button>}

      {open && (
        <section
          ref={dialogRef}
          id={panelId}
          role={docked && !isFull ? 'complementary' : 'dialog'}
          aria-modal={modal ? 'true' : docked ? undefined : 'false'}
          aria-labelledby={titleId}
          tabIndex={-1}
          onKeyDown={onKeyDown}
          className={`racco-no-print racco-solid racco-assistant-panel${isFull ? ' is-full' : `${docked ? ' is-docked' : ''}${utilityIconsOn ? ' is-tall' : ''}`}`}
        >
          <div className="as-head">
            <div className="as-head-text">
              <h2 id={titleId}>Assistant</h2>
              {status && (
                <div className="as-status" style={{ color: status.ink }}>
                  <span aria-hidden="true" style={{ background: status.dot }} />
                  {status.text}
                </div>
              )}
            </div>
            {menuItems.length > 0 && (
              <div
                ref={moreBox}
                className="as-more"
                onBlur={(e) => {
                  if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setMenu(false);
                }}
              >
                <button ref={moreButton} type="button" className="as-headbtn" aria-label="More"
                        aria-expanded={menu} onClick={() => { setInfo(false); setMenu((v) => !v); }}>
                  <Icon name="more-horizontal" size={20} aria-hidden="true" />
                </button>
                {menu && (
                  <div role="group" aria-label="More" className="as-menu">
                    {menuItems.map((m) => (
                      <button key={m.label} type="button" onClick={m.run}>
                        <Icon name={m.icon} size={17} aria-hidden="true" />
                        {m.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
            <button type="button" className="as-headbtn" onClick={closeAssistant} aria-label="Close the assistant">
              <Icon name="x" size={18} aria-hidden="true" />
            </button>
          </div>

          {/* Focusable so the scrolling is reachable from the keyboard. */}
          <div ref={scroller} className="as-scroll racco-scroll" tabIndex={0} role="group" aria-label="Assistant content">
            {run.active && (
              <RunCard run={run} headingRef={runHead} failed={censusFailed} onCheck={refreshAll}
                       onMove={moveRun} onEnd={endRun} onNavigate={onNavigate} />
            )}

            {view === 'howto' && (
              <HowtoList groups={topics} headingRef={viewHead} onPick={openTopic} onBack={() => showView('home')} />
            )}
            {view !== 'howto' && empty && (
              <div ref={boardRef} className="as-board">
                {run.active ? homeChips : followId != null ? (
                  <RecordView name={followName} childId={followId} role={role} facts={shown.data}
                              failed={shown.failed} onRetry={loadFacts} onGo={go}
                              onBack={() => { setDismissed(true); input.current?.focus(); }}>
                    {!off && childChips(followId)}
                  </RecordView>
                ) : view === 'list' ? (
                  <ListView board={board} ready={ready} failed={failed} onRetry={retry}
                            onBack={() => showView('home')} onNavigate={onNavigate} headingRef={viewHead}
                            runCount={officer ? 0 : run.waiting} onRun={() => moveRun('start')} workload={workload}
                            capped={!officer && role !== 'Administrator'} />
                ) : (
                  <Home name={firstName} board={board} ready={ready} failed={failed} onRetry={retry}
                        more={board.later.length > 0 || board.info.length > 0 || Boolean(workload?.length)}
                        onList={() => showView('list')} listButton={listButton} onNavigate={onNavigate}>
                    {homeChips}
                  </Home>
                )}
              </div>
            )}

            {/* A polite log: what is added is read out. */}
            <div role="log" aria-live="polite" aria-relevant="additions text" aria-label="Conversation"
                 className="as-log" hidden={view === 'howto'}>
              {turns.map((t) => (t.context ? (
                /* "Ask about this child": chips for that child, nothing typed.
                   The name is shown here, on the screen it came from; what is
                   sent is the child's number. */
                <div key={t.id} data-turn className="as-turn racco-chat-turn">
                  <Line>Ask about <strong>{t.context.name || 'this child'}</strong>. These look the child up in your records; nothing is typed or sent to the model.</Line>
                  {childChips(t.context.id)}
                </div>
              ) : (
                <div key={t.id} data-turn data-id={t.id} className="as-turn racco-chat-turn">
                  <h3 className="as-asked" tabIndex={-1}><span className="racco-sr-only">You asked: </span>{t.asked}</h3>
                  {t.pending ? (
                    <div aria-busy="true"><Typing text={t.byModel ? stage : 'Looking it up'} /></div>
                  ) : (
                    <>
                      {/* What the system understood, above the answer it gives:
                          the mitigation for a silently dropped filter. A filter
                          on the heading line already says it. */}
                      {t.echo && !(t.ok && t.filters?.length) && <p className="as-echo">{t.echo}</p>}
                      {t.ok && (headingOf(t.result) || t.filters?.length > 0) && (
                        <div className="as-answer-head">
                          {headingOf(t.result) && <h4>{headingOf(t.result)}</h4>}
                          <Filters turn={t} onChange={refine} />
                        </div>
                      )}
                      {t.problem && <p className="as-problem" role="alert">{t.problem}</p>}
                      <div aria-busy={t.refreshing ? 'true' : undefined} className="as-answer">
                        {t.ok
                          ? <Answer result={t.result} role={role} onNavigate={onNavigate} childId={routeId} />
                          : <Line muted>{t.message}</Line>}
                      </div>
                      {t.result?.all && !off && (
                        <Chips label="Ready questions">{examples.map(starterChip)}</Chips>
                      )}
                      {t.suggestions?.length > 0 && (
                        <div role="group" aria-label="Did you mean" className="as-suggestions">
                          {t.suggestions.filter((s) => !s.howto || topicById(s.howto)).map((s) => (
                            <button key={s.label} type="button" className="as-chip"
                                    onClick={() => (s.howto ? openTopic(topicById(s.howto)) : follow(s))}>
                              {s.label}
                            </button>
                          ))}
                        </div>
                      )}
                      {t.ok && !t.local && !t.filters?.length
                        && !['message', 'howto'].includes(t.result?.kind) && (
                        <p className="as-read">Read from your records at {clock(new Date(t.at))}</p>
                      )}
                      {t.ok && t.job && t.result?.reason !== 'greeting_or_closing' && (
                        <Feedback rated={t.rated} onRate={(v) => rate(t.id, t.job, v)} />
                      )}
                    </>
                  )}
                  {/* A refinement of the latest answer, offered by the server
                      and run without the model. All of them where they are the
                      answer: the concerns on record, or which child was meant. */}
                  {t.id === lastAnswered && t.ok && t.followups?.length > 0 && (
                    <Chips label="Follow-up questions">
                      {(t.result?.available?.length || t.result?.match === 'several' || t.result?.near
                        ? t.followups : t.followups.slice(0, 1))
                        .map((f) => <Chip key={f.label} onClick={() => follow(f)}>{f.label}</Chip>)}
                    </Chips>
                  )}
                </div>
              )))}
            </div>
          </div>

          {sugOpen && (
            <ul id={listId} role="listbox" aria-label="Suggestions" className="as-suggest"
                onMouseDown={(e) => e.preventDefault()}>
              {offered.map((o, i) => (
                <li key={o.key} id={`${listId}-${i}`} role="option" aria-selected={i === at}
                    className="as-option" onMouseMove={() => setActive(i)} onClick={() => pick(o)}>
                  <Icon name={o.child ? 'user' : iconFor(o.question)} size={16} aria-hidden="true" />
                  <span>{o.text}</span>
                </li>
              ))}
            </ul>
          )}
          {/* Composer. readOnly, not disabled, while a typed question is on its
              way: a disabled box drops focus and the typing with it. */}
          <form ref={form} className="as-form" onSubmit={(e) => { e.preventDefault(); send(question); }}>
            <div className="as-field">
              <input
                ref={input}
                value={question}
                onChange={(e) => { setTypingFocus(true); setQuestion(e.target.value.slice(0, MAX_QUESTION)); }}
                onFocus={() => setTypingFocus(true)}
                onBlur={() => setTypingFocus(false)}
                onKeyDown={onBoxKey}
                placeholder={off ? 'The assistant is switched off' : 'Ask, or type a child’s name'}
                readOnly={busy || off}
                aria-busy={busy ? 'true' : undefined}
                aria-label="Ask the assistant"
                role="combobox"
                aria-autocomplete="list"
                aria-expanded={sugOpen}
                aria-controls={sugOpen ? listId : undefined}
                aria-activedescendant={sugOpen && at >= 0 ? `${listId}-${at}` : undefined}
                autoComplete="off"
              />
              <button
                type="submit"
                className="as-send"
                aria-disabled={sendable ? undefined : 'true'}
                aria-label="Send"
                onClick={(e) => { if (!sendable) e.preventDefault(); }}
              >
                <Icon name="arrow-up" size={18} aria-hidden="true" />
              </button>
            </div>
          </form>

          {question.length > MAX_QUESTION - 30 && (
            <div className="as-left">{MAX_QUESTION - question.length} characters left</div>
          )}
          {/* Never hidden where typed questions leave this machine. */}
          {hosted ? (
            <div
              ref={infoBox}
              className="as-lock"
              onBlur={(e) => {
                if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) setInfo(false);
              }}
            >
              <span>
                What you type goes to an outside service.{' '}
                <button ref={infoButton} type="button" className="as-details" aria-expanded={info}
                        onClick={() => { setMenu(false); setInfo((v) => !v); }}>
                  Details
                </button>
              </span>
              {info && (
                <div role="group" aria-label="What happens to what you type" className="as-info">
                  <p>
                    Typed questions are sent out to be understood. Names of children in your records,
                    phone numbers and email addresses are masked first.
                  </p>
                  <p>Buttons send nothing out. The assistant cannot change a record.</p>
                </div>
              )}
            </div>
          ) : (
            <p className="as-lock">English or Tagalog. It cannot change a record.</p>
          )}

          {/* Spoken, never drawn: the stages of a typed question, and the header
              line when the model stops answering or the switch is thrown. */}
          <LiveStatus text={stage} />
          <LiveStatus text={status?.text ?? ''} />
        </section>
      )}
    </>
  );
}
