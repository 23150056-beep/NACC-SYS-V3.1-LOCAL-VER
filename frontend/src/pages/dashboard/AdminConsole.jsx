import { useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../../api/client';
import { testEmailDelivery } from '../../api/email';
import { checkSmsGateway } from '../../api/sms';
import { useAuth } from '../../context/AuthContext';
import { useConfirm } from '../../context/ConfirmContext';
import { useDesk, useDeskOpening } from '../../context/DeskContext';
import { useLayout } from '../../context/LayoutContext';
import { Icon, ROLE_META } from '../../ui';
import { halvesDiffer, healthRows, judge } from '../../utils/deskHealth';
import { useOpenFromLink } from '../../utils/links';
import { agencyDateText, agencyDay, agencyToday, clock, dayDiff } from '../../utils/time';
import ConsoleActions from './ConsoleActions';
import {
  CardHead, CardSkeleton, DeskHeader, NeedsYouNow, Quiet, SubHead, Workload, cardStyle, linkBtn, monthDay, plural,
} from './consoleParts';
import UserAvatar from '../../components/UserAvatar';
import './dashboard.css';

/* The ISA's admin console, at the top of their Dashboard.
 *
 * The ISA is the agency's IT support, not the Head of Office, so the top of
 * the page answers three questions in this order: who is waiting on me, is
 * anything broken, and who has access to what. The figures, the team, the care
 * gaps and the census stay exactly as they were underneath.
 *
 * Everything on it comes from ONE request, GET /api/admin/overview/
 * (backend accounts/admin_overview.py), held by context/DeskContext.jsx. The only other calls are the three Test buttons, each of which
 * asks for something an administrator can already ask for in Settings, and the
 * footer's actions (ConsoleActions.jsx), which are ones an administrator already
 * had on the Users, Records and Settings screens.
 * Children appear by case number and name only where a queue has to say which
 * record to open; no case note, report or custodian detail is in
 * the response, so none can be on this screen.
 *
 * Only an administrator's Dashboard mounts this, so nobody else ever sends the
 * request. The queue tiles, the card parts and the workload card are shared
 * with the RACC Officer's casework desk and live in consoleParts.jsx.
 */

/* ------------------------------ shared bits ------------------------------ */

// Whole agency days between an instant and today.
const daysAgo = (iso) => dayDiff(agencyDay(iso), agencyToday());

/** "Today 3:12 PM", "Yesterday 9:40 AM", "Tue 11:48 PM", "Oct 9, 2:15 PM". */
function whenLabel(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const ago = daysAgo(iso);
  if (ago <= 0) return `Today ${clock(d)}`;
  if (ago === 1) return `Yesterday ${clock(d)}`;
  if (ago < 7) return `${agencyDateText(iso, { weekday: 'short' })} ${clock(d)}`;
  return `${monthDay(iso)}, ${clock(d)}`;
}

/** "today", "yesterday", "Oct 13". */
function dayWord(iso) {
  const ago = daysAgo(iso);
  if (ago <= 0) return 'today';
  if (ago === 1) return 'yesterday';
  return monthDay(iso);
}

/* ----------------------------- 2. needs you ----------------------------- */

// Two queues, in the order an ISA should work them. The first is people who
// cannot do their job until the ISA acts, so it is the only one drawn in amber;
// the second is records to tidy, neutral with a number, and a zero stays quiet.
//
// The rows are laid out here, four tiles each, by queue key, not by the
// server's `group`: that puts "stuck requests" with the records, and the
// picture the owner approved has it with the people, four tiles to a row.
const GROUPS = [
  { key: 'people', label: 'People waiting on you', urgent: true, keys: ['new_accounts', 'psychologists_to_verify', 'lockouts', 'temp_passwords', 'stuck_requests'] },
  { key: 'records', label: 'Records to tidy', urgent: false, keys: ['no_social_worker', 'archived_holder', 'names_to_fix', 'duplicates'] },
];

/* ----------------------------- 3a. system health ----------------------------- */

// A colour on its own is not a status, so each is also named in words beside
// the title, and the dot carries the same words for a screen reader.
const DOT = {
  success: ['var(--success-500)', 'var(--success-50)', 'var(--success-700)'],
  warning: ['var(--warning-500)', 'var(--warning-50)', 'var(--warning-700)'],
  danger: ['var(--red-500)', 'var(--red-50)', 'var(--red-700)'],
  neutral: ['var(--ink-400)', 'var(--ink-50)', 'var(--text-muted)'],
};

function StatusDot({ tone }) {
  const [c, halo] = DOT[tone];
  return <span aria-hidden="true" style={{ width: 9, height: 9, borderRadius: '50%', flex: 'none', marginTop: 5, background: c, boxShadow: `0 0 0 3px ${halo}` }} />;
}

// The three Test buttons. Each asks for something an administrator can already
// ask for in Settings, and none of the checks spends a text or an email except
// the email one, which really sends and so asks first.
const withTimeout = (promise, ms) => new Promise((resolve, reject) => {
  const timer = setTimeout(() => reject(new Error('timeout')), ms);
  promise.then((v) => { clearTimeout(timer); resolve(v); }, (e) => { clearTimeout(timer); reject(e); });
});

// The assistant check puts the runtime's own error in `detail`, and for a
// server that is not running that is a Python exception
// ("<urlopen error [Errno 111] Connection refused>"). A sentence the ISA can act
// on replaces it; a message from a hosted service ("HTTP 410 ...") is kept,
// because the number is what they would look up.
const RAW_ERROR = /<urlopen|\[Errno|Errno \d+|Traceback|Exception\b/;
function modelFault(d) {
  const said = d.detail || '';
  if (said && !RAW_ERROR.test(said)) return said;
  return d.provider === 'hosted'
    ? 'The hosted model did not answer. Check its address and key in the server settings.'
    : 'The model server did not answer. Check that it is running on the server computer.';
}

const TESTS = {
  sms: {
    seconds: 30,
    call: () => checkSmsGateway(),
    read: (d, status) => (d.ok
      ? { tone: 'ok', title: 'Passed', detail: d.detail }
      : { tone: status === 'off' ? 'neutral' : 'bad', title: status === 'off' ? 'Not set up' : 'Failed', detail: d.detail }),
  },
  email: {
    seconds: 45,
    call: () => testEmailDelivery(),
    read: (d, status) => (d.ok
      ? { tone: 'ok', title: 'Sent', detail: d.detail }
      : { tone: status === 'off' ? 'neutral' : 'bad', title: status === 'off' ? 'Not set up' : 'Failed', detail: d.detail }),
  },
  assistant: {
    seconds: 60,
    call: () => api.get('/assistant/model-health/').then((r) => r.data),
    read: (d) => {
      if (d.reachable) {
        return { tone: 'ok', title: 'Passed', detail: `The ${d.provider === 'hosted' ? 'hosted' : 'local'} model${d.model ? ` ${d.model}` : ''} answered.` };
      }
      if (d.provider === 'off') return { tone: 'neutral', title: 'Switched off', detail: d.detail || 'The assistant is switched off in Settings.' };
      return { tone: 'bad', title: 'Failed', detail: modelFault(d) };
    },
  },
};

const sentenceFor = (err, seconds) => {
  if (err?.message === 'timeout') return `No answer after ${seconds} seconds.`;
  if (err?.response?.status === 403) return 'Only the ISA can run this check.';
  const said = err?.response?.data?.detail;
  if (typeof said === 'string' && said) return said;
  // The title above already says the test could not run; this says why.
  if (err?.response) return `The server answered with an error (${err.response.status}).`;
  return 'Could not reach the server.';
};

const RESULT_TONE = {
  ok: { icon: 'check-circle', color: 'var(--success-700)' },
  neutral: { icon: 'info', color: 'var(--text-muted)' },
  bad: { icon: 'alert-triangle', color: 'var(--red-700)' },
};

// Not `disabled` while it runs: a disabled button loses the keyboard focus, and
// the person who pressed Enter on it is left at the top of the page. It stays
// focusable and says it is busy; the click is ignored.
function TestButton({ title, running, onRun }) {
  return (
    <button
      type="button" onClick={running ? undefined : onRun} aria-disabled={running || undefined}
      aria-label={running ? `Testing ${title}` : `Test ${title}`}
      style={{
        height: 26, padding: '0 11px', flex: 'none', display: 'inline-flex', alignItems: 'center', gap: 5,
        border: '1px solid var(--border-strong)', borderRadius: 'var(--radius-sm)',
        background: 'var(--surface)', color: 'var(--text-body)',
        fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12, cursor: running ? 'default' : 'pointer',
        minWidth: 62, justifyContent: 'center', opacity: running ? 0.75 : 1,
      }}
    >
      {running && <Icon name="refresh-cw" size={12} style={{ animation: 'racco-spin 0.8s linear infinite' }} />}
      {running ? 'Testing' : 'Test'}
    </button>
  );
}

function HealthRow({ item, detail, extra }) {
  const { user } = useAuth();
  const confirm = useConfirm();
  const { tests, setTest } = useDesk();
  const result = tests[item.key];
  const running = result?.phase === 'running';
  const test = item.test ? TESTS[item.test] : null;
  const { tone: health, word } = judge(item, result);
  const wordColor = DOT[health][2];

  const run = async () => {
    if (!test || running) return;
    if (item.test === 'email') {
      // It really sends, so it asks first and says where it goes.
      const yes = await confirm({
        title: `Send a test email to ${user?.email || 'your address'}?`,
        description: 'This sends a real email to your own address and shows what the mail service replied.',
        confirmLabel: 'Yes, send it',
      });
      if (!yes) return;
    }
    setTest(item.key, { phase: 'running' });
    try {
      const answer = await withTimeout(test.call(), test.seconds * 1000);
      const outcome = test.read(answer, item.status);
      // A test that ran and failed is evidence the row is not healthy. One that
      // could not run (below) proves nothing either way.
      setTest(item.key, { phase: 'done', at: new Date(), ...outcome, failed: outcome.tone === 'bad' });
    } catch (err) {
      setTest(item.key, { phase: 'done', at: new Date(), tone: 'bad', title: 'Could not run the test', detail: sentenceFor(err, test.seconds) });
    }
  };

  const tone = result?.phase === 'done' ? RESULT_TONE[result.tone] : null;
  return (
    <div style={{ flex: 1, display: 'flex', alignItems: 'center', padding: '9px 14px' }}>
      <div style={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'flex-start', gap: 12 }}>
        <StatusDot tone={health} />
        <span style={{ flex: 1, minWidth: 0 }}>
          <span style={{ display: 'flex', alignItems: 'baseline', gap: 8, flexWrap: 'wrap' }}>
            <span style={{ fontWeight: 800, fontSize: 13, lineHeight: 1.3, color: 'var(--text-strong)' }}>{item.title}</span>
            <span style={{ fontWeight: 700, fontSize: 11, color: wordColor }}>{word}</span>
          </span>
          <span style={{ display: 'block', fontSize: 12, lineHeight: 1.45, color: 'var(--text-muted)', marginTop: 1, overflowWrap: 'anywhere' }}>{detail}</span>
          {extra}
          <span aria-live="polite" style={{ display: 'block' }}>
            {tone && (
              <span style={{ display: 'flex', alignItems: 'flex-start', gap: 6, marginTop: 5, fontSize: 12, lineHeight: 1.45, color: 'var(--text-body)' }}>
                <Icon name={tone.icon} size={14} style={{ color: tone.color, marginTop: 2 }} />
                <span style={{ minWidth: 0, overflowWrap: 'anywhere' }}>
                  <b style={{ fontWeight: 800, color: tone.color }}>{result.title}</b>
                  <span style={{ color: 'var(--text-muted)' }}> at {clock(result.at)}</span>
                  {result.detail ? <> &mdash; {result.detail}</> : null}
                </span>
              </span>
            )}
          </span>
        </span>
        {test && <span style={{ flex: 'none', alignSelf: 'flex-start' }}><TestButton title={item.title} running={running} onRun={run} /></span>}
      </div>
    </div>
  );
}

function upSince(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return daysAgo(iso) <= 0 ? clock(d) : `${monthDay(iso)}, ${clock(d)}`;
}

const knownCommit = (c) => !!c && c !== 'unknown';
const mono = { fontFamily: 'var(--font-mono, monospace)', fontSize: 11.5 };

// How many rows of the health card want a look, for its chip and its tab.
function healthSummary(data, tests) {
  const tones = healthRows(data).map((h) => judge(h, tests[h.key]).tone);
  const bad = tones.includes('danger');
  const flagged = tones.filter((t) => t === 'warning' || t === 'danger').length;
  return { bad, flagged };
}

function SystemHealth({ data, twoCols }) {
  const { tests } = useDesk();
  const { version } = data;
  const web = import.meta.env.VITE_WEB_COMMIT;
  const apiShort = version?.api_commit ? version.api_commit.slice(0, 7) : null;
  const rows = healthRows(data).map((h) => {
    if (h.key !== 'version') return { item: h, detail: h.detail };
    const since = version?.api_started_at ? upSince(version.api_started_at) : '';
    return {
      item: h,
      detail: (
        <>
          API <span style={mono}>{apiShort || 'unknown'}</span> &middot; Web <span style={mono}>{knownCommit(web) ? web : 'unknown'}</span>
          {since ? <> &middot; up since {since}</> : null}
        </>
      ),
      extra: halvesDiffer(version) ? (
        <span style={{ display: 'block', fontSize: 12, lineHeight: 1.45, fontWeight: 800, color: 'var(--warning-700)', marginTop: 1 }}>
          The two halves differ - one is still deploying
        </span>
      ) : null,
    };
  });
  const { bad, flagged } = healthSummary(data, tests);
  const chip = bad ? ['var(--red-50)', 'var(--red-700)'] : flagged ? ['var(--warning-50)', 'var(--warning-700)'] : ['var(--success-50)', 'var(--success-700)'];
  return (
    <>
      <CardHead icon="heart-pulse" tone={bad ? 'danger' : flagged ? 'warning' : 'success'} title="System health">
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, height: 22, padding: '0 10px', borderRadius: 'var(--radius-pill)', background: chip[0], color: chip[1], fontWeight: 800, fontSize: 11.5 }}>
          <span aria-hidden="true" style={{ width: 6, height: 6, borderRadius: '50%', background: 'currentColor' }} />
          {flagged ? `${flagged} to check` : 'All good'}
        </span>
      </CardHead>
      <div style={{ display: 'grid', gridTemplateColumns: twoCols ? 'minmax(0, 1fr) minmax(0, 1fr)' : 'minmax(0, 1fr)' }}>
        {rows.map((r, i) => (
          <div
            key={r.item.key}
            style={{
              display: 'flex', flexDirection: 'column',
              borderTop: i >= (twoCols ? 2 : 1) ? '1px solid var(--divider-row)' : 'none',
              borderLeft: twoCols && i % 2 ? '1px solid var(--divider-row)' : 'none',
            }}
          >
            <HealthRow item={r.item} detail={r.detail} extra={r.extra} />
          </div>
        ))}
      </div>
    </>
  );
}

/* ----------------------------- 3b. people & access ----------------------------- */

const SHOWN = 5;

function PersonLine({ person, tone, sub, right }) {
  const navigate = useNavigate();
  const avatarTone = tone || ROLE_META[person.role]?.avatar || 'brand';
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '4px 0', minWidth: 0 }}>
      <UserAvatar userId={person.id} name={person.name} size={26} tone={avatarTone} />
      <span style={{ flex: 1, minWidth: 0 }}>
        <button
          type="button" onClick={() => navigate(`/users?edit=${person.id}`)} title={person.name}
          style={{ display: 'block', maxWidth: '100%', border: 'none', background: 'transparent', padding: 0, textAlign: 'left', cursor: 'pointer', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12.5, lineHeight: 1.3, color: 'var(--text-strong)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}
        >
          {person.name}
        </button>
        {sub && <span style={{ display: 'block', fontSize: 11.5, lineHeight: 1.35, color: 'var(--text-muted)' }}>{sub}</span>}
      </span>
      {right}
    </div>
  );
}

function OpenLink({ person }) {
  const navigate = useNavigate();
  return (
    <button type="button" onClick={() => navigate(`/users?edit=${person.id}`)} aria-label={`Open ${person.name}'s account`} style={{ ...linkBtn, flex: 'none' }}>
      Open<Icon name="chevron-right" size={13} />
    </button>
  );
}

// A list that shows its first few and opens in place for the rest.
function Folded({ rows, render, label }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, SHOWN);
  return (
    <>
      {shown.map(render)}
      {rows.length > SHOWN && (
        <button type="button" onClick={() => setAll((v) => !v)} aria-expanded={all} style={{ ...linkBtn, marginTop: 4 }}>
          {all ? 'Show fewer' : `Show all ${rows.length} ${label}`}
        </button>
      )}
    </>
  );
}

const ROLE_CHIP = {
  Administrator: ['ISA', 'ISA'],
  Staff: ['Social worker', 'Social workers'],
  Psychologist: ['Psychologist', 'Psychologists'],
  Officer: ['RACC Officer', 'RACC Officers'],
};

function PeopleAccess({ people, cols }) {
  const roles = Object.entries(people.roles || {});
  const total = roles.reduce((s, [, n]) => s + n, 0);
  // Side by side where there is room; the left border of the first in a row is
  // pushed out of the card, which clips it.
  const section = { padding: '11px 14px', borderTop: '1px solid var(--divider)', borderLeft: '1px solid var(--divider)', marginLeft: -1, minWidth: 0 };
  const daysQuiet = (iso) => Math.max(0, Math.floor((Date.now() - new Date(iso).getTime()) / 86400000));
  return (
    <>
      <CardHead icon="users" tone="brand" title="People & access" meta={`${total} active ${plural(total, 'account', 'accounts')}`} />
      <div style={{ padding: '11px 14px', display: 'flex', gap: 6, flexWrap: 'wrap' }}>
        {roles.map(([role, n]) => (
          <span key={role} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '4px 11px', background: 'var(--ink-50)', border: '1px solid var(--border)', borderRadius: 'var(--radius-pill)', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12, lineHeight: 1, whiteSpace: 'nowrap', color: 'var(--text-body)' }}>
            <span aria-hidden="true" style={{ width: 7, height: 7, borderRadius: '50%', background: ROLE_META[role]?.color || 'var(--ink-400)', flex: 'none' }} />
            <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 13.5, color: 'var(--text-strong)' }}>{n}</span>
            {(ROLE_CHIP[role] || [role, role])[n === 1 ? 0 : 1]}
          </span>
        ))}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: cols ? 'repeat(auto-fit, minmax(230px, 1fr))' : 'minmax(0, 1fr)' }}>
      <div style={section}>
        <SubHead meta={`${people.signed_in_today.length} ${plural(people.signed_in_today.length, 'person', 'people')}`}>Signed in today</SubHead>
        {people.signed_in_today.length === 0 ? <Quiet>Nobody has signed in yet today.</Quiet> : (
          <Folded
            rows={people.signed_in_today} label="people"
            render={(p) => (
              <PersonLine
                key={p.id} person={p}
                right={<span style={{ fontWeight: 600, fontSize: 12, color: 'var(--text-muted)', fontVariantNumeric: 'tabular-nums', flex: 'none' }}>{clock(p.at)}</span>}
              />
            )}
          />
        )}
      </div>

      <div style={section}>
        <SubHead meta="no sign-in for 30+ days">Dormant</SubHead>
        {people.dormant.length === 0 ? <Quiet>Everyone has signed in within the last 30 days.</Quiet> : (
          <Folded
            rows={people.dormant} label="accounts"
            render={(p) => (
              <PersonLine
                key={p.id} person={p} tone="neutral"
                sub={p.last_sign_in
                  ? `Last sign-in ${monthDay(p.last_sign_in)} · ${daysQuiet(p.last_sign_in)} days ago`
                  : 'Has never signed in'}
                right={<OpenLink person={p} />}
              />
            )}
          />
        )}
      </div>

      <div style={section}>
        <SubHead meta={`${people.temp_passwords.length} ${plural(people.temp_passwords.length, 'account', 'accounts')}`}>Temporary password not changed</SubHead>
        {people.temp_passwords.length === 0 ? <Quiet>Everyone has chosen their own password.</Quiet> : (
          <Folded
            rows={people.temp_passwords} label="accounts"
            render={(p) => (
              <PersonLine
                key={p.id} person={p}
                sub={p.since ? `Issued ${dayWord(p.since)} · password not changed yet` : 'Issue date not recorded · password not changed yet'}
                right={<OpenLink person={p} />}
              />
            )}
          />
        )}
      </div>
      </div>
    </>
  );
}

/* ----------------------------- 4b. security log ----------------------------- */

const EVENT_TONE = {
  warn: ['var(--warning-50)', 'var(--warning-700)'],
  brand: ['var(--blue-50)', 'var(--blue-600)'],
  ok: ['var(--success-50)', 'var(--success-700)'],
  neutral: ['var(--ink-50)', 'var(--text-body)'],
};

// [icon, tone] per kind of event the server names.
const EVENT_KIND = {
  lockout: ['lock', 'warn'],
  password: ['key-round', 'neutral'],
  reset: ['key-round', 'brand'],
  recovery: ['key-round', 'warn'],
  role: ['user-cog', 'brand'],
  approval: ['user-check', 'ok'],
  decline: ['user-x', 'neutral'],
  archive: ['user-x', 'warn'],
  reactivate: ['user-check', 'ok'],
  verified: ['badge-check', 'ok'],
  created: ['user-plus', 'ok'],
  google: ['badge-check', 'neutral'],
  request: ['inbox', 'brand'],
  export: ['file-down', 'neutral'],
  email_limit: ['mail-warning', 'warn'],
  assistant_read: ['bot', 'neutral'],
  other: ['circle-dot', 'neutral'],
};

const LOG_SHOWN = 8;

function SecurityLog({ events, more }) {
  const { user } = useAuth();
  const [all, setAll] = useState(false);
  const shown = all ? events : events.slice(0, LOG_SHOWN);
  return (
    <>
      <CardHead icon="scroll-text" tone="neutral" title="Security log" meta="last 7 days" />
      <div>
        {events.length === 0 && (
          <div style={{ padding: '12px 14px' }}><Quiet>Nothing to report in the last 7 days.</Quiet></div>
        )}
        {shown.map((e, i) => {
          const [icon, tone] = EVENT_KIND[e.kind] || EVENT_KIND.other;
          const [bg, fg] = EVENT_TONE[tone];
          // Some sentences already begin with the person (an assistant read);
          // say who only where the sentence does not.
          const names = e.actor && e.text.startsWith(e.actor);
          const by = names || !e.actor || e.actor === 'System' ? '' : ` · by ${e.actor === user?.fullname ? 'you' : e.actor}`;
          return (
            <div key={`${e.at}-${i}`} style={{ display: 'flex', alignItems: 'flex-start', gap: 11, padding: '9px 14px', borderBottom: i < shown.length - 1 ? '1px solid var(--divider-row)' : 'none' }}>
              <span aria-hidden="true" style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 26, height: 26, borderRadius: 7, flex: 'none', background: bg, color: fg }}>
                <Icon name={icon} size={14} />
              </span>
              <span style={{ flex: 1, minWidth: 0 }}>
                <span style={{ display: 'block', fontSize: 12.5, lineHeight: 1.4, color: 'var(--text-body)', overflowWrap: 'anywhere' }}>
                  {names ? <><b style={{ fontWeight: 800, color: 'var(--text-strong)' }}>{e.actor}</b>{e.text.slice(e.actor.length)}</> : e.text}
                </span>
                <span style={{ display: 'block', fontSize: 11, color: 'var(--text-muted)', marginTop: 1 }}>{whenLabel(e.at)}{by}</span>
              </span>
            </div>
          );
        })}
        {/* Kinds the log cuts short (a flood of exports, say) say how many
            lines they left out, so a quiet log is not mistaken for a complete one. */}
        {more.map((m) => (
          <div key={m.kind} style={{ padding: '8px 14px', borderTop: '1px solid var(--divider-row)', fontSize: 11.5, color: 'var(--text-muted)' }}>
            &hellip; {m.text}
          </div>
        ))}
      </div>
      {events.length > LOG_SHOWN && (
        <button
          type="button" onClick={() => setAll((v) => !v)} aria-expanded={all}
          style={{ width: '100%', padding: '9px 14px', textAlign: 'center', background: 'var(--ink-25)', border: 'none', borderTop: '1px solid var(--divider)', cursor: 'pointer', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12, color: 'var(--blue-700)' }}
        >
          {all ? 'Show fewer' : `Show all ${events.length} events`}
        </button>
      )}
    </>
  );
}

/* ------------------------------- the tabs ------------------------------- */

const TABS = [
  ['health', 'Health'], ['people', 'People'], ['workload', 'Workload'], ['security', 'Security'],
];

/* The four cards as one, a tab each, so the page is not four screens of them.
 * All four stay mounted (`hidden`), so a Test's answer and "Show all" survive a
 * switch. A tab wears a badge only when something inside wants a look. */
function ConsoleTabs({ data, noSocialWorker, paneWidth }) {
  const { tests } = useDesk();
  const health = healthSummary(data, tests);
  // Picked once: a refresh must not move the person off the tab they are on.
  const [tab, setTab] = useState(() => (health.flagged ? 'health' : 'people'));
  const card = useRef(null);
  const buttons = useRef({});
  useOpenFromLink('section', 'health', () => {
    setTab('health');
    requestAnimationFrame(() => {
      card.current?.scrollIntoView({ block: 'start' });
      buttons.current.health?.focus({ preventScroll: true });
    });
  });

  const onKeyDown = (e) => {
    const at = TABS.findIndex(([k]) => k === tab);
    const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: TABS.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    const [key] = TABS[(to + TABS.length) % TABS.length];
    setTab(key);
    buttons.current[key]?.focus();
  };

  const { workload } = data;
  const temp = data.people.temp_passwords.length;
  // What the Workload card already warns about: nobody to hold a child, or no hours.
  const unheld = workload.unassigned + noSocialWorker
    + [...workload.psychologists.filter((p) => p.inactive_account), ...workload.social_workers.filter((s) => s.inactive_account)]
      .reduce((sum, p) => sum + p.active, 0);
  const noHours = workload.no_availability.length;
  // From the queue, not the log: the log keeps only the newest five lockouts.
  const lockouts = data.needs.find((q) => q.key === 'lockouts')?.count ?? 0;
  // [what is drawn, what a screen reader is told after it, red or amber]
  const badges = {
    health: health.flagged ? [health.flagged, 'to check', health.bad] : null,
    people: temp ? [temp, `temporary ${plural(temp, 'password', 'passwords')} not changed`] : null,
    workload: unheld || noHours ? [
      <Icon key="w" name="alert-triangle" size={12} />,
      // No figure for children: one with neither worker would count twice.
      [unheld && 'children with no holder',
        noHours && `${noHours} with no availability`].filter(Boolean).join(', '),
    ] : null,
    security: lockouts ? [lockouts, `${plural(lockouts, 'lockout', 'lockouts')} in the last 24 hours`] : null,
  };

  const panels = {
    health: <SystemHealth data={data} twoCols={paneWidth >= 700} />,
    people: <PeopleAccess people={data.people} cols={paneWidth >= 520} />,
    workload: <Workload plain workload={workload} noSocialWorker={noSocialWorker} twoCols={paneWidth >= 370} />,
    security: <SecurityLog events={data.security_log} more={data.security_log_more || []} />,
  };

  return (
    <div ref={card} className="racco-glass" style={cardStyle}>
      {data.recovery_key_set && (
        <div role="status" style={{ padding: '10px 14px', borderBottom: '1px solid var(--border)', background: 'var(--warning-50)', color: 'var(--warning-700)', fontSize: 12.5, lineHeight: 1.45, fontWeight: 700 }}>
          The recovery key (ISA_RECOVERY_PASSWORD) is still set on the server. Remove it now that you are back in.
        </div>
      )}
      <div className="dash-tabs" role="tablist" aria-label="System, people, workload and security" onKeyDown={onKeyDown}>
        {TABS.map(([key, label]) => (
          <button
            key={key} type="button" role="tab" id={`console-tab-${key}`} aria-controls={`console-panel-${key}`}
            aria-selected={tab === key} tabIndex={tab === key ? 0 : -1}
            ref={(el) => { buttons.current[key] = el; }}
            className="racco-btn dash-tab dash-inset" onClick={() => setTab(key)}
          >
            {label}
            {badges[key] && (
              <span className={`dash-badge${badges[key][2] ? ' is-danger' : ''}`}>
                <span aria-hidden="true" style={{ display: 'inline-flex' }}>{badges[key][0]}</span>
                <span className="racco-sr-only">{typeof badges[key][0] === 'number' ? `${badges[key][0]} ` : ''}{badges[key][1]}</span>
              </span>
            )}
          </button>
        ))}
      </div>
      {TABS.map(([key]) => (
        // A floor under the wide panels, so a short one does not pull the page up.
        <div
          key={key} role="tabpanel" id={`console-panel-${key}`} aria-labelledby={`console-tab-${key}`}
          hidden={tab !== key} tabIndex={0} className="dash-inset"
          style={paneWidth >= 700 ? { minHeight: 250 } : undefined}
        >
          {panels[key]}
        </div>
      ))}
    </div>
  );
}

/* ------------------------------- the console ------------------------------- */

export default function AdminConsole() {
  const { paneWidth } = useLayout();
  const { data, failed, refused, busy, at: checkedAt, load } = useDeskOpening();
  const error = !failed ? '' : refused ? 'Only the ISA can open the admin console.'
    : 'The admin console could not be loaded. Check your connection and try again.';
  // Nothing to show it in: the link is used up.
  useOpenFromLink('section', 'health', () => {}, !(failed && !data));
  const refresh = () => load();
  const refreshAfterWrite = () => load({ fresh: true });

  // Everything follows the pane the Dashboard actually has, not the window: the
  // left rail and the right rail both take width, and a media query cannot see
  // that. (Pane is 854 px in a 1440 window, 818 in 1100, 778 in 1366, 692 in
  // 1280 - the right rail comes in at 1180 - 772 in 820, 342 in 390.)
  //  - Up to four tiles to a row from 680, two down to 320, one below that. A
  //    tile is still about 170 px wide at 680, enough for a three-line hint.
  const tileCols = paneWidth >= 680 ? 4 : paneWidth >= 320 ? 2 : 1;
  const tight = tileCols === 2 && paneWidth < 520;

  const noSocialWorker = data?.needs.find((q) => q.key === 'no_social_worker')?.count ?? 0;
  // The assistant's own row in System health: the footer's switch reads it.
  const assistant = data?.health.find((h) => h.key === 'assistant') || null;

  return (
    <section aria-label="Admin console" style={{ display: 'flex', flexDirection: 'column', gap: 12, minWidth: 0, position: 'relative' }}>
      <DeskHeader title="Admin console" noun="console" icon="shield-check" checkedAt={checkedAt} busy={busy} failed={!!error && !!data} onRefresh={refresh} />
      <NeedsYouNow
        needs={data?.needs} groups={GROUPS} loadingText="Loading the admin console…"
        error={data ? '' : error} canRetry={!refused} busy={busy} onRetry={refresh}
        cols={tileCols} tight={tight} onChanged={refreshAfterWrite} foldClear
        footer={<ConsoleActions narrow={paneWidth < 560} assistant={assistant} onChanged={refreshAfterWrite} />}
      />
      {data ? (
        <ConsoleTabs data={data} noSocialWorker={noSocialWorker} paneWidth={paneWidth} />
      ) : !error && (
        <div aria-hidden="true"><CardSkeleton rows={5} minHeight={330} /></div>
      )}
    </section>
  );
}
