import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useCensus } from '../context/CensusContext';
import { useLayout } from '../context/LayoutContext';
import { Alert, Icon, IconChip, MiniBar, PAGE, Segmented } from '../ui';
import { ActivityCard, CensusCard, TodayCard } from '../components/RightRail';
import AssignmentRequests from '../components/AssignmentRequests';
import AdminConsole from './dashboard/AdminConsole';
import CaseworkDesk from './dashboard/CaseworkDesk';
import { CardHead, cardStyle } from './dashboard/consoleParts';
import { OVERSEES_CASEWORK } from '../config/roles';
import { agencyDateText, agencyParts } from '../utils/time';
import { preAssessmentCounts } from '../utils/preAssessment';
import { caseRef, initialsOf } from '../utils/child';
import { gapMeta, gapTarget } from '../config/careGaps';

/* One prioritised stream, not eleven equal tiles.
 *
 * The old dashboard laid every source of information out at the same size, so
 * "four children need a decision today" sat beside a mini calendar with the
 * same visual weight. This reads top to bottom: the figures, which is what
 * staff and the others open it for (the owner, 24 Sep 2026 - they used to be
 * at the bottom), then the team's, then what needs a decision, then the
 * longer-range chart.
 *
 * The day's schedule, the live census figures and the activity stream are not
 * here — they are the right rail, which stays put while this column scrolls.
 * When the window is too narrow for a third column they come back in along the
 * bottom, so nothing is ever simply missing.
 */

const RANGES = [
  { value: 'weekly', label: 'Weekly' },
  { value: 'monthly', label: 'Monthly' },
  { value: 'quarterly', label: 'Quarterly' },
  { value: 'yearly', label: 'Annual' },
];

const GAP_CHIP = {
  danger: ['var(--red-50)', 'var(--red-700)'],
  warning: ['var(--warning-50)', 'var(--warning-700)'],
  info: ['var(--blue-50)', 'var(--blue-700)'],
};

function greeting() {
  const h = agencyParts(new Date()).hour;
  if (h < 12) return 'Good morning';
  if (h < 18) return 'Good afternoon';
  return 'Good evening';
}

export default function Dashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const layout = useLayout();
  const { stats, range, setRange, loaded, failed } = useCensus();

  const role = user?.role_name || 'Staff';
  const isPsych = role === 'Psychologist';
  const isStaff = role === 'Staff';
  const name = user?.fullname || user?.username || '';
  const firstName = name.split(' ')[0] || 'there';

  const census = stats.census || {};
  const paCounts = preAssessmentCounts(census.by_pre_assessment);
  const gaps = stats.care_gaps || [];
  const caseMix = Object.entries(census.by_case_type || {}).sort((a, b) => b[1] - a[1]);
  const mixMax = caseMix.length ? caseMix[0][1] : 1;
  const trend = stats.intake_vs_termination || [];
  const trendMax = Math.max(1, ...trend.map((b) => Math.max(b.intake, b.terminations)));
  const perPsych = stats.per_psychologist || [];
  const perPsychMax = Math.max(1, ...perPsych.map((p) => p.count ?? 0));
  // The `|| []` stays INSIDE the callback: outside it, a missing key builds a
  // fresh array every render and the memo never holds.
  const caseload = useMemo(
    () => Object.fromEntries(
      (stats.pre_assessed_per_psychologist || []).map((c) => [c.name, c.count]),
    ),
    [stats.pre_assessed_per_psychologist],
  );

  const dueToday = gaps.filter((g) => g.severity === 'danger').length;
  // The card shows the first few; the rest open in place rather than sending
  // the reader to Monitoring, which lists children and not these gaps.
  const GAP_PREVIEW = 4;
  const [allGaps, setAllGaps] = useState(false);
  const shownGaps = allGaps ? gaps : gaps.slice(0, GAP_PREVIEW);

  /* Quick actions. Every one of these OPENS something — the form, the booking
   * drawer, the upload drawer, the queue.
   *
   * That is the whole rule, and it is what keeps the row from being redundant.
   * A button that only navigates is a link, and every destination in this app
   * is already two clicks away in the rail on the left and the tab strip
   * above — so a row of links here would be a third copy of the same
   * navigation, wearing verbs. "Agency summary" and "Enter a result" were
   * exactly that and are gone; the rest now carry the deep link that finishes
   * the job (see utils/links.js).
   *
   * Nothing here opens the assistant either: the bubble that does is on this
   * same screen, bottom right, 60px across with a live dot on it. */
  const actions = isPsych ? [
    { label: 'Start pre-assessment', icon: 'clipboard-list', to: '/pre-assessment', primary: true },
    { label: 'Add my availability', icon: 'clock', to: '/schedule?availability=1' },
    { label: 'Upload report', icon: 'upload', to: '/reports?upload=1' },
  ] : [
    { label: 'Add record', icon: 'user-plus', to: '/children?openCreate=1', primary: true },
    { label: 'Book appointment', icon: 'calendar-plus', to: '/schedule?book=1' },
    { label: 'Add case referral', icon: 'upload', to: '/reports?upload=1' },
  ];

  const today = agencyDateText(new Date(), {
    weekday: 'long', day: 'numeric', month: 'long', year: 'numeric',
  });

  return (
    <div style={PAGE}>
      {/* A banner rather than a toast: every number below it is a zero that
          does not mean zero, and that is worth saying for as long as it is
          true instead of for three seconds. */}
      {failed && (
        <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>
          {loaded
            ? 'These figures could not be refreshed, so what is below may be out of date. Check your connection and refresh.'
            : 'These figures could not be loaded, so everything below reads as zero. Check your connection and refresh.'}
        </Alert>
      )}
      {user?.verification_pending && (
        <Alert tone="warning" icon={<Icon name="shield-alert" size={18} />}>
          The ISA has not verified your account yet. Until then, social
          workers cannot send you cases.
        </Alert>
      )}
      {/* Greeting + the things you came here to do. */}
      <div className="racco-glass" style={{ ...cardStyle, padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: 11 }}>
        <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
          <h1 style={{ fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: 16, lineHeight: 1.2, letterSpacing: '-0.01em', color: 'var(--text-strong)' }}>
            {greeting()}, {firstName}
          </h1>
          <span style={{ fontWeight: 600, fontSize: 12, color: 'var(--text-muted)' }}>{today}</span>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {actions.map((a) => (
            // Hand-built, so it takes the Button's focus-ring class by name: the
            // inline box-shadow below would otherwise hide where the keyboard is.
            <button
              key={a.label} type="button" onClick={() => navigate(a.to)} className="racco-btn"
              style={{
                display: 'inline-flex', alignItems: 'center', gap: 8, height: 38, padding: '0 15px',
                border: `1px solid ${a.primary ? 'var(--blue-600)' : 'var(--border-strong)'}`,
                borderRadius: 'var(--radius-control)',
                background: a.primary ? 'var(--blue-600)' : 'var(--surface)',
                color: a.primary ? '#fff' : 'var(--text-body)',
                fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 13.5,
                cursor: 'pointer', whiteSpace: 'nowrap',
                boxShadow: a.primary ? 'var(--shadow-brand)' : 'none',
              }}
            >
              <Icon name={a.icon} size={18} />{a.label}
            </button>
          ))}
        </div>
      </div>

      {/* The ISA's console: who is waiting on them, what is broken, who has
          access. It carries "Review access" and the other account actions, so
          the quick-action row above does not. It is mounted for the
          administrator alone, so nobody else ever asks the server for it. The
          RACC Officer, who oversees casework without being IT, gets the casework
          desk in its place: the records queues, the workload and Transfer. */}
      {role === 'Administrator' ? <AdminConsole /> : OVERSEES_CASEWORK.includes(role) && <CaseworkDesk />}

      {/* Children a psychologist has been asked to take. Above the figures:
          it is the one thing on this page waiting on them personally, and
          the child is in none of their other screens until they answer. */}
      {isPsych && <AssignmentRequests />}

      {/* The numbers first: staff and the others come here for the figures,
          and they were at the bottom (the owner, 24 Sep 2026). Without a third
          column the rail's census figures lead them. */}
      {/* A social worker's Census sits where the pre-assessment card is, below
          (owner, 28 Oct 2026), so it is not also led with here. */}
      {!layout.rightRailOn && !isStaff && <CensusCard wide />}

      {/* The figures. Highlighted the way care gaps are, in the brand colour
          rather than red: a header band and a border, and the numbers larger
          than anything else on the page. */}
      {/* A social worker gets the Census at a glance in this place instead
          (owner, 28 Oct 2026); everyone else keeps the pre-assessment card. */}
      {isStaff ? <CensusCard wide /> : (
      <div className="racco-glass" style={{ ...cardStyle, border: '1px solid var(--blue-200)' }}>
        <div style={{ background: 'var(--blue-50)' }}>
          <CardHead level={2} icon="hourglass" tone="warning" title="Pre-assessments waiting on someone" meta={`${paCounts.notFinished} open`} />
        </div>
        <div className="racco-tiles" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: 1, background: 'var(--divider)' }}>
          {[
            { label: 'Not yet started', n: Number(census.by_pre_assessment?.not_started) || 0, hint: 'Active children with no pre-assessment started', fg: 'var(--red-700)' },
            { label: 'In progress', n: paCounts.inProgress, hint: 'Started or being re-assessed, not finished', fg: 'var(--warning-700)' },
            /* "In Pre-Assessment" (owner, 15 Nov 2026; it was "In counseling",
               then "Pre-assessed"): every active child whose pre-assessment is
               not finished (not started + in progress + re-assessing, as
               Monitoring counts it), with the finished count in the hint. */
            { label: 'In Pre-Assessment', n: paCounts.notFinished, hint: `Not finished yet · ${paCounts.finished} completed${paCounts.reassessing ? ` · ${paCounts.reassessing} re-assessing` : ''}`, fg: 'var(--blue-700)' },
          ].map((b) => (
            <div key={b.label} style={{ background: 'var(--surface)', padding: '13px 14px', display: 'flex', flexDirection: 'column', gap: 5 }}>
              <span style={{ fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: 'var(--text-3xs)', letterSpacing: '0.08em', textTransform: 'uppercase', color: b.fg }}>{b.label}</span>
              <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 32, lineHeight: 1, color: 'var(--text-strong)', fontVariantNumeric: 'tabular-nums' }}>{b.n}</span>
              <span style={{ fontSize: 12, lineHeight: 1.45, color: 'var(--text-muted)' }}>{b.hint}</span>
            </div>
          ))}
        </div>
      </div>
      )}

      {/* The team. A psychologist has no business reading their colleagues'
          throughput, so this is the one block they do not get. */}
      {/* A social worker gets Today's appointments here instead (owner,
          28 Oct 2026). */}
      {isStaff && <TodayCard wide />}
      {!isPsych && !isStaff && perPsych.length > 0 && (
        <div className="racco-glass" style={cardStyle}>
          <CardHead level={2} title="Clinical team this range" meta="completed pre-assessments" />
          <div style={{ padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: 10 }}>
            {perPsych.map((p) => (
              <div key={p.name} style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 30, height: 30, borderRadius: '50%', flex: 'none', background: 'var(--ink-50)', color: 'var(--text-body)', fontFamily: 'var(--font-display)', fontWeight: 700, fontSize: 11 }}>
                  {initialsOf(p.name)}
                </span>
                <span style={{ width: 170, flex: 'none', fontWeight: 700, fontSize: 13, color: 'var(--text-strong)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{p.name}</span>
                <span style={{ flex: 1, minWidth: 40, height: 8, borderRadius: 'var(--radius-pill)', background: 'var(--divider)', overflow: 'hidden' }}>
                  <span style={{ display: 'block', height: '100%', borderRadius: 'var(--radius-pill)', background: 'var(--blue-600)', width: `${Math.round(((p.count ?? 0) / perPsychMax) * 100)}%` }} />
                </span>
                <span className="racco-mono" style={{ fontWeight: 600, fontSize: 13, color: 'var(--text-strong)', width: 28, textAlign: 'right', flex: 'none' }}>{p.count ?? 0}</span>
                <span style={{ fontWeight: 600, fontSize: 11.5, color: 'var(--text-muted)', width: 96, textAlign: 'right', flex: 'none' }}>
                  {caseload[p.name] != null ? `${caseload[p.name]} pre-assessed` : '—'}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Care gaps. Bordered in red, because it is the only block on the page
          asking for a decision today - straight after the figures, above the
          chart, so it is still read before anything is scrolled past. */}
      {gaps.length > 0 && (
        <div className="racco-glass" style={{ ...cardStyle, border: '1px solid var(--red-200)' }}>
          <div style={{ padding: '11px 14px', display: 'flex', alignItems: 'center', gap: 10, background: 'var(--red-50)', borderBottom: '1px solid var(--red-100)' }}>
            <IconChip icon="siren" tone="danger" style={{ background: 'var(--red-100)' }} />
            <span style={{ flex: 1, minWidth: 0 }}>
              <span style={{ display: 'block', fontWeight: 800, fontSize: 14, color: 'var(--text-strong)' }}>
                {dueToday > 0
                  ? `${dueToday} case${dueToday === 1 ? '' : 's'} need${dueToday === 1 ? 's' : ''} a decision today`
                  : `${gaps.length} case${gaps.length === 1 ? '' : 's'} need${gaps.length === 1 ? 's' : ''} following up`}
              </span>
              <span style={{ display: 'block', fontSize: 12, color: 'var(--text-muted)' }}>
                Deterministic care-gap rules over dates and case state &mdash; no model involved.
              </span>
            </span>
            {gaps.length > GAP_PREVIEW && (
              <button
                type="button" onClick={() => setAllGaps((v) => !v)} aria-expanded={allGaps}
                style={{ height: 32, padding: '0 13px', border: '1px solid var(--border-strong)', borderRadius: 'var(--radius-sm)', background: 'var(--surface)', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12.5, color: 'var(--text-body)', cursor: 'pointer', flex: 'none' }}
              >
                {allGaps ? 'Show fewer' : `Show all ${gaps.length}`}
              </button>
            )}
          </div>
          {shownGaps.map((g, i) => {
            const meta = gapMeta(g.type, g.severity, role);
            const [chipBg, chipFg] = GAP_CHIP[meta.tone] || GAP_CHIP.info;
            return (
              <div
                key={`${g.child_id}-${g.type}-${i}`}
                style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 14px', borderBottom: i < shownGaps.length - 1 ? '1px solid var(--divider-row)' : 'none' }}
              >
                <button
                  type="button" onClick={() => navigate(`/report/child/${g.child_id}`)}
                  style={{ flex: 1, minWidth: 0, display: 'flex', alignItems: 'center', gap: 12, border: 'none', background: 'transparent', cursor: 'pointer', textAlign: 'left', padding: 0, fontFamily: 'var(--font-sans)' }}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 32, height: 32, borderRadius: '50%', flex: 'none', background: 'var(--blue-100)', color: 'var(--blue-700)', fontFamily: 'var(--font-display)', fontWeight: 700, fontSize: 11.5 }}>
                    {initialsOf(g.child_name)}
                  </span>
                  <span style={{ flex: 1, minWidth: 0 }}>
                    <span style={{ display: 'block', fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)' }}>{g.child_name}</span>
                    <span style={{ display: 'block', fontSize: 12.5, color: 'var(--text-body)' }}>{g.message}</span>
                  </span>
                </button>
                <span style={{ display: 'inline-flex', alignItems: 'center', height: 22, padding: '0 10px', borderRadius: 'var(--radius-pill)', background: chipBg, color: chipFg, fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: 11, flex: 'none' }}>
                  {meta.chip}
                </span>
                <span className="racco-mono" style={{ fontWeight: 600, fontSize: 11.5, color: 'var(--text-faint)', flex: 'none', width: 56, textAlign: 'right' }}>
                  {caseRef(g.child_id)}
                </span>
                <button
                  type="button"
                  onClick={() => navigate(gapTarget(g, role))}
                  style={{ height: 30, padding: '0 12px', border: '1px solid var(--blue-200)', borderRadius: 'var(--radius-sm)', background: 'var(--surface)', color: 'var(--blue-700)', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12, cursor: 'pointer', flex: 'none' }}
                >
                  {meta.action}
                </button>
              </div>
            );
          })}
        </div>
      )}

      {/* Census. */}
      <div className="racco-glass" style={cardStyle}>
        <div style={{ padding: '12px 14px 0', display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
          <div>
            <div className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)', marginBottom: 3 }}>Census</div>
            <h2 style={{ fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: 16, lineHeight: 1.2, letterSpacing: '-0.01em', color: 'var(--text-strong)' }}>Intake vs. termination</h2>
          </div>
          <Segmented options={RANGES} value={range} onChange={setRange} label="Census range" />
        </div>
        <div style={{ padding: 14, display: 'flex', gap: 18, flexWrap: 'wrap' }}>
          <div style={{ flex: '1 1 320px', minWidth: 0 }}>
            {trend.length === 0 ? (
              <p style={{ fontSize: 12.5, color: 'var(--text-muted)', padding: '40px 0' }}>No intake or termination recorded in this range.</p>
            ) : (
              <>
                <div style={{ display: 'flex', alignItems: 'flex-end', gap: 10, height: 150, borderBottom: '1px solid var(--border)', padding: '0 4px' }}>
                  {trend.map((b) => (
                    <div key={b.bucket} style={{ flex: 1, display: 'flex', alignItems: 'flex-end', justifyContent: 'center', gap: 4, height: '100%' }}>
                      <div title={`${b.intake} intake`} style={{ width: 18, background: 'var(--blue-600)', borderRadius: '4px 4px 0 0', height: `${Math.round((b.intake / trendMax) * 100)}%` }} />
                      <div title={`${b.terminations} terminations`} style={{ width: 18, background: 'var(--amber-500)', borderRadius: '4px 4px 0 0', height: `${Math.round((b.terminations / trendMax) * 100)}%` }} />
                    </div>
                  ))}
                </div>
                <div style={{ display: 'flex', gap: 10, padding: '5px 4px 0' }}>
                  {trend.map((b) => (
                    <span key={b.bucket} style={{ flex: 1, textAlign: 'center', fontWeight: 600, fontSize: 11, color: 'var(--text-muted)' }}>{b.bucket}</span>
                  ))}
                </div>
                <div style={{ display: 'flex', gap: 16, paddingTop: 10 }}>
                  {[['Intake', 'var(--blue-600)'], ['Terminations', 'var(--amber-500)']].map(([label, c]) => (
                    <span key={label} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 11.5, color: 'var(--text-body)' }}>
                      <span style={{ width: 10, height: 10, borderRadius: 3, background: c }} />{label}
                    </span>
                  ))}
                </div>
              </>
            )}
          </div>
          <div style={{ flex: '0 1 210px', minWidth: 180, paddingLeft: 18, borderLeft: '1px solid var(--divider)', display: 'flex', flexDirection: 'column', gap: 9 }}>
            <span className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)' }}>Active case mix</span>
            {caseMix.length === 0
              ? <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No active cases.</span>
              : caseMix.map(([label, n]) => (
                <MiniBar key={label} label={label} value={n} pct={`${Math.round((n / mixMax) * 100)}%`} />
              ))}
          </div>
        </div>
      </div>

      {/* No third column at this width, so the rail's cards come back in
          here: its census figures up with the other numbers, the day and the
          activity stream down here. The same components, not a second copy. */}
      {!layout.rightRailOn && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: 12, alignItems: 'start' }}>
          {!isStaff && <TodayCard />}
          <ActivityCard />
        </div>
      )}
    </div>
  );
}
