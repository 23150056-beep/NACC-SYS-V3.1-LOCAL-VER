import { useMemo, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useLayout } from '../context/LayoutContext';
import { useCensus } from '../context/CensusContext';
import { useActivity } from '../context/ActivityContext';
import { Icon } from '../ui';
import { ACTION_META, eventDestination, eventText } from '../utils/activity';
import { PURPOSE_LABEL, scheduleName } from '../utils/child';
import { preAssessmentCounts } from '../utils/preAssessment';
import { clock, clockRange, shortRange, timeAgo } from '../utils/time';
import DayTimeline from '../pages/dashboard/DayTimeline';
import { SESSION_STATE, useNow, withStates } from '../pages/dashboard/daySessions';
import '../pages/dashboard/dashboard.css';

/* Ambient context: the numbers, the day and the stream, in a third column.
 *
 * Contextual on purpose. It appears on the four screens where knowing "what
 * is the shape of the caseload right now" helps you read what is in front of
 * you, and it is absent from the table-heavy screens — Records, Monitoring,
 * Reports, Users — which need every pixel of width for their columns. Nothing
 * here is only here: the census is on the Dashboard, the day is on the
 * Calendar, the stream is behind the bell.
 */

// `wide`: in the Dashboard's main column, where the header matches the
// Dashboard's own cards (CardHead) instead of the rail's smaller one.
function RailCard({ icon, title, meta, children, footer, wide = false }) {
  return (
    <div className="racco-glass" style={{ flex: 'none', background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', overflow: 'hidden' }}>
      <div style={{ padding: wide ? '12px 14px' : '11px 13px', borderBottom: '1px solid var(--divider)', display: 'flex', alignItems: 'center', gap: wide ? 10 : 8 }}>
        <Icon name={icon} size={wide ? 18 : 17} style={{ color: 'var(--blue-600)' }} />
        <span style={{ flex: 1, fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: wide ? 15 : 13, ...(wide ? { letterSpacing: '-0.01em' } : null), color: 'var(--text-strong)' }}>{title}</span>
        {meta}
      </div>
      {children}
      {footer}
    </div>
  );
}

/* Exported one by one as well as stacked.
 *
 * Below 1180px there is no third column, and the Dashboard lays these out
 * itself: the census figures up with its other numbers, today's schedule and
 * the activity stream along the bottom. Without that, a 1024px tablet lost
 * today's schedule and the activity stream from the app entirely — the rail
 * is meant to be contextual, not the only copy. */
function useRailData() {
  const { user } = useAuth();
  const { stats } = useCensus();
  const role = user?.role_name || 'Staff';
  const gaps = stats.care_gaps || [];
  return {
    role,
    isPsych: role === 'Psychologist',
    census: stats.census || {},
    gaps,
    today: stats.today_schedule || [],
    availability: stats.availability_today || [],
  };
}

// `wide`: laid out in the Dashboard's main column rather than the rail, where
// four figures side by side read better than a two-by-two block.
export function CensusCard({ wide = false }) {
  const navigate = useNavigate();
  const { isPsych, census, gaps, today } = useRailData();
  const { paneWidth } = useLayout();
  const { pathname } = useLocation();
  const reminded = new Set(gaps.map((g) => g.child_id)).size;
  const gapHint = `for ${reminded} ${reminded === 1 ? 'child' : 'children'}`;
  const byPa = census.by_pre_assessment || {};
  const pa = preAssessmentCounts(byPa);
  const reNote = pa.reassessing ? ` · ${pa.reassessing} re-assessing` : '';
  // Red only while there is something to be reminded of.
  const gapColor = gaps.length ? 'var(--red-700)' : 'var(--text-muted)';

  /* Four numbers, and each one is a link to the screen that explains it —
   * a count you cannot act on is decoration. */
  const railStats = isPsych ? [
    { label: 'My active', value: census.active ?? 0, hint: 'children assigned', color: 'var(--success-700)', to: '/children' },
    // Not finished = not started + in progress + re-assessing, as Monitoring counts it (owner, 15 Nov 2026; 18 Dec 2026).
    { label: 'In Pre-Assessment', value: pa.notFinished, hint: `${pa.finished} completed${reNote}`, color: 'var(--blue-600)', to: '/monitoring' },
    { label: 'Today', value: today.length, hint: 'appointments', color: 'var(--text-body)', to: '/schedule' },
    { label: 'Reminders', value: gaps.length, hint: gapHint, color: gapColor, to: '/' },
  ] : [
    { label: 'Active', value: census.active ?? 0, hint: 'children in care', color: 'var(--success-700)', to: '/children' },
    // A live re-assessment (the child is already Completed) counts as in progress, as Monitoring shows it.
    { label: 'Pre-assessed', value: byPa.completed ?? 0, hint: `${pa.inProgress} in progress`, color: 'var(--blue-600)', to: '/monitoring' },
    { label: 'Archived', value: census.inactive ?? 0, hint: 'terminated cases', color: 'var(--text-body)', to: '/children?status=inactive' },
    { label: 'Reminders', value: gaps.length, hint: gapHint, color: gapColor, to: '/' },
  ];

  // On the Dashboard the reminders are further down the same page.
  const open = (to) => {
    const card = to === '/' && pathname === '/' && document.getElementById('dash-reminders');
    if (!card) { navigate(to); return; }
    card.scrollIntoView({ block: 'start' });
    card.focus({ preventScroll: true });
  };

  return (
    <RailCard icon="line-chart" title={isPsych ? 'My caseload' : 'Census at a glance'} wide={wide}>
      <div className="racco-tiles" style={{ display: 'grid', gridTemplateColumns: wide && paneWidth >= 600 ? 'repeat(4, minmax(0, 1fr))' : 'repeat(2, minmax(0, 1fr))', gap: 1, background: 'var(--divider)' }}>
        {railStats.map((s) => (
          <button
            key={s.label} type="button" className="dash-inset" onClick={() => open(s.to)}
            style={{ background: 'var(--surface)', padding: wide ? '13px 14px' : '11px 13px', display: 'flex', flexDirection: 'column', gap: 2, border: 'none', cursor: 'pointer', textAlign: 'left', fontFamily: 'var(--font-sans)' }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--ink-25)'; }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'var(--surface)'; }}
          >
            <span style={{ fontWeight: 800, fontSize: 'var(--text-3xs)', letterSpacing: '0.08em', textTransform: 'uppercase', color: 'var(--text-muted)' }}>{s.label}</span>
            <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: wide ? 32 : 24, lineHeight: wide ? 1 : 1.15, color: s.color, fontVariantNumeric: 'tabular-nums' }}>{s.value}</span>
            <span style={{ fontSize: wide ? 12 : 10.5, color: 'var(--text-faint)' }}>{s.hint}</span>
          </button>
        ))}
      </div>
    </RailCard>
  );
}

/* Who is seeing children today, under the day's appointments.
 *
 * It was every window run together as one paragraph - "VINCENT ADRIAN CACDAC
 * 8:00 AM-12:00 PM · Hinata 8:00 AM-12:00 PM · ..." - fourteen lines of it for
 * seven people, the loudest thing in the rail (owner, 30 Sep 2026: "messy and
 * hard to ignore"). Now it is one quiet line saying how many are on duty,
 * opened on request into a list: the name on the left, their windows on the
 * right in short 12-hour form, one under another, so the hours stay in one
 * column however long the name. Folded by default; the choice is kept on the device. */
const DUTY_KEY = 'nacc-on-duty-open';

function OnDutyToday({ availability }) {
  const [open, setOpen] = useState(() => {
    try { return localStorage.getItem(DUTY_KEY) === 'true'; } catch { return false; }
  });
  const toggle = () => setOpen((v) => {
    try { localStorage.setItem(DUTY_KEY, String(!v)); } catch { /* private browsing */ }
    return !v;
  });
  const people = useMemo(() => {
    const by = new Map();
    availability.forEach((b) => { by.set(b.psychologist, [...(by.get(b.psychologist) || []), b]); });
    return [...by.entries()]
      .map(([name, windows]) => ({ name, windows: windows.sort((a, b) => String(a.start).localeCompare(String(b.start))) }))
      .sort((a, b) => String(a.name).localeCompare(String(b.name)));
  }, [availability]);
  return (
    <div style={{ background: 'var(--ink-25)', borderTop: '1px solid var(--divider)' }}>
      <button
        type="button" className="dash-inset" onClick={toggle} aria-expanded={open} aria-controls="on-duty-list"
        style={{ width: '100%', display: 'flex', alignItems: 'center', gap: 7, padding: '8px 13px', border: 'none', background: 'transparent', cursor: 'pointer', fontFamily: 'var(--font-sans)', textAlign: 'left' }}
      >
        <Icon name="clock" size={13} style={{ color: 'var(--success-600)', flex: 'none' }} />
        <span style={{ flex: 1, minWidth: 0, fontWeight: 600, fontSize: 11.5, color: 'var(--text-body)' }}>
          {people.length} psychologist{people.length === 1 ? '' : 's'} on duty
        </span>
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 2, fontWeight: 700, fontSize: 11, color: 'var(--blue-700)', flex: 'none' }}>
          {open ? 'Hide' : 'Hours'}
          <Icon name={open ? 'chevron-up' : 'chevron-down'} size={13} />
        </span>
      </button>
      {open && (
        <ul id="on-duty-list" style={{ listStyle: 'none', margin: 0, padding: '0 13px 9px' }}>
          {people.map((p, i) => (
            <li key={p.name} style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) auto', alignItems: 'start', columnGap: 10, padding: '5px 0', borderTop: i ? '1px solid var(--divider-row)' : 'none', fontSize: 11.5, lineHeight: 1.4 }}>
              <span style={{ fontWeight: 600, color: 'var(--text-strong)', overflowWrap: 'anywhere' }}>{p.name}</span>
              <span title={p.windows.map((b) => clockRange(b.start, b.end)).join(', ')}
                style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', fontWeight: 700, color: 'var(--success-700)', whiteSpace: 'nowrap' }}>
                {p.windows.map((b) => <span key={`${b.start}-${b.end}`}>{shortRange(b.start, b.end)}</span>)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// `wide`: as CensusCard - sized to match the Dashboard's own cards.
export function TodayCard({ wide = false }) {
  const navigate = useNavigate();
  const { isPsych, today, availability } = useRailData();
  const now = useNow();
  const sessions = withStates(today, now);
  return (
    <RailCard
      icon="calendar-check"
      title={wide ? "Today's appointments" : (isPsych ? 'My day' : 'Today')}
      wide={wide}
      meta={<span style={{ fontWeight: 600, fontSize: 11, color: 'var(--text-muted)' }}>{today.length} appt{today.length === 1 ? '' : 's'}</span>}
      footer={availability.length > 0 && <OnDutyToday availability={availability} />}
    >
      {sessions.length > 0 && <DayTimeline sessions={sessions} now={now} />}
      {sessions.length === 0 ? (
        <p style={{ padding: wide ? '16px 14px' : '16px 13px', fontSize: wide ? 12.5 : 12, color: 'var(--text-muted)' }}>Nothing booked today.</p>
      ) : sessions.map((a) => {
        const t = SESSION_STATE[a.state];
        const past = a.state === 'done' || a.state === 'missed';
        return (
          <button
            key={a.id} type="button" className="dash-inset" onClick={() => navigate(`/schedule?appointment=${a.id}`)}
            style={{ width: '100%', display: 'flex', gap: 11, padding: wide ? '10px 14px' : '9px 13px', borderBottom: '1px solid var(--divider-row)', border: 'none', background: 'transparent', cursor: 'pointer', textAlign: 'left', fontFamily: 'var(--font-sans)' }}
            onMouseEnter={(e) => { e.currentTarget.style.background = 'var(--blue-50)'; }}
            onMouseLeave={(e) => { e.currentTarget.style.background = 'transparent'; }}
          >
            <span className="racco-mono" style={{ width: wide ? 72 : 62, flex: 'none', whiteSpace: 'nowrap', fontWeight: 600, fontSize: wide ? 13 : 12, color: past ? 'var(--text-faint)' : 'var(--text-body)', paddingTop: 1 }}>{clock(a.time)}</span>
            <span style={{ flex: 1, minWidth: 0, borderLeft: `2px solid ${t.tone}`, paddingLeft: 10 }}>
              <span style={{ display: 'block', fontWeight: 700, fontSize: wide ? 13.5 : 12.5, color: 'var(--text-strong)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{scheduleName(a)}</span>
              <span style={{ display: 'block', fontSize: wide ? 12 : 11, color: 'var(--text-muted)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                {PURPOSE_LABEL[a.purpose] || a.purpose}{!isPsych && a.psychologist ? ` · ${a.psychologist}` : ''}
              </span>
            </span>
            <span style={{ fontWeight: 800, fontSize: wide ? 11 : 10, color: t.tone, flex: 'none', paddingTop: 2 }}>{t.label}</span>
          </button>
        );
      })}
    </RailCard>
  );
}

export function ActivityCard() {
  const navigate = useNavigate();
  const { role } = useRailData();
  const { events } = useActivity();
  return (
    <RailCard
      icon="history"
      title="Activity"
      meta={<span style={{ fontWeight: 700, fontSize: 10, letterSpacing: '0.06em', textTransform: 'uppercase', color: 'var(--text-strong)' }}>live</span>}
      footer={(
        <button
          type="button" className="dash-inset" onClick={() => navigate('/activity')}
          style={{ width: '100%', padding: '9px 13px', textAlign: 'center', background: 'var(--ink-25)', border: 'none', borderTop: '1px solid var(--divider)', cursor: 'pointer', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12, color: 'var(--blue-600)' }}
        >
          View full audit trail
        </button>
      )}
    >
      {events.length === 0 ? (
        <p style={{ padding: '16px 13px', fontSize: 12, color: 'var(--text-muted)' }}>Nothing has happened yet today.</p>
      ) : events.slice(0, 6).map((e, i) => {
        const meta = ACTION_META[e.action] || ACTION_META.created;
        return (
          <button
            key={e.id ?? i} type="button" className="dash-inset" onClick={() => navigate(eventDestination(e, role))}
            style={{ width: '100%', display: 'flex', gap: 10, padding: '9px 13px', borderBottom: '1px solid var(--divider-row)', border: 'none', background: 'transparent', cursor: 'pointer', textAlign: 'left', fontFamily: 'var(--font-sans)' }}
            onMouseEnter={(el) => { el.currentTarget.style.background = 'var(--blue-50)'; }}
            onMouseLeave={(el) => { el.currentTarget.style.background = 'transparent'; }}
          >
            <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 24, height: 24, borderRadius: 7, flex: 'none', background: meta.bg, color: meta.color }}>
              <Icon name={meta.icon} size={13} />
            </span>
            <span style={{ flex: 1, minWidth: 0 }}>
              <span style={{ display: 'block', fontWeight: 600, fontSize: 12, lineHeight: 1.4, color: 'var(--text-strong)' }}>{eventText(e)}</span>
              <span style={{ display: 'block', fontSize: 10.5, color: 'var(--text-faint)', marginTop: 1 }}>{e.actor_label} · {timeAgo(e.created_at)}</span>
            </span>
          </button>
        );
      })}
    </RailCard>
  );
}

export function RailCards() {
  const { pathname } = useLocation();
  const { role } = useRailData();
  // On a social worker's Dashboard, Census and Today sit in the main column
  // (owner, 28 Oct 2026), so the rail does not repeat them.
  if (pathname === '/' && role === 'Staff') return <ActivityCard />;
  return (
    <>
      <CensusCard />
      <TodayCard />
      <ActivityCard />
    </>
  );
}

export default function RightRail() {
  const layout = useLayout();
  return (
    <aside
      className="racco-scroll racco-bleed"
      aria-label="At a glance"
      style={{ width: layout.rightRailWidth, flex: 'none', display: 'flex', flexDirection: 'column', gap: 12, overflowY: 'auto' }}
    >
      <RailCards />
    </aside>
  );
}
