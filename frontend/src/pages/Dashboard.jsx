import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../context/AuthContext';
import { useCensus } from '../context/CensusContext';
import { useLayout } from '../context/LayoutContext';
import { Alert, Icon, MiniBar, PAGE, Segmented } from '../ui';
import { ActivityCard, CensusCard, TodayCard } from '../components/RightRail';
import AssignmentRequests from '../components/AssignmentRequests';
import AdminConsole from './dashboard/AdminConsole';
import MarkSessions from './dashboard/MarkSessions';
import Reminders from './dashboard/Reminders';
import CaseworkDesk from './dashboard/CaseworkDesk';
import { CardHead, cardStyle } from './dashboard/consoleParts';
import { OVERSEES_CASEWORK } from '../config/roles';
import { agencyDateText, agencyParts, timeAgo } from '../utils/time';
import { preAssessmentCounts } from '../utils/preAssessment';
import './dashboard/dashboard.css';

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

function greeting() {
  const h = agencyParts(new Date()).hour;
  if (h < 12) return 'Good morning';
  if (h < 18) return 'Good afternoon';
  return 'Good evening';
}

// The server's buckets ("2026-07", "2026-Q3", "2026-W51") in words. Its weeks
// start on Sunday, and week 0 is the days before the year's first one.
function bucketLabel(bucket) {
  const [year, part] = String(bucket).split('-');
  if (!part) return year;
  if (part[0] === 'Q') return `${part} ${year}`;
  if (part[0] !== 'W') return agencyDateText(`${bucket}-01`, { month: 'short', year: 'numeric' });
  const week = Number(part.slice(1));
  const firstSunday = 1 + ((7 - new Date(Date.UTC(+year, 0, 1)).getUTCDay()) % 7);
  const day = week ? firstSunday + (week - 1) * 7 : 1;
  return agencyDateText(new Date(Date.UTC(+year, 0, day)).toISOString().slice(0, 10), { month: 'short', day: 'numeric' });
}

// "Updated 2 min ago", counting on without a live region.
function Updated({ at, failed }) {
  const [, setN] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setN((n) => n + 1), 30000);
    return () => clearInterval(id);
  }, []);
  if (!at) return null;
  return <> · {failed ? 'Not updated since' : 'Updated'} {timeAgo(at)}</>;
}

export default function Dashboard() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const layout = useLayout();
  const { stats, range, setRange, loaded, failed, updatedAt } = useCensus();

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

  // The ISA's figures and clinical team share a line where there is room.
  const isIsa = role === 'Administrator';
  const paired = isIsa && layout.paneWidth >= 740 && perPsych.length > 0;
  // The RACC Officer's card is flatter, and one line when nothing is open.
  // Only a loaded census may say so. Its number sits beside the label, so three
  // columns wait for a wider pane.
  const isOfficer = role === 'Officer';
  const paColumns = !paired && layout.paneWidth >= (isOfficer ? 680 : 500);
  const paClear = isOfficer && loaded && !failed && paCounts.notFinished === 0;
  const paRow = isOfficer || !paColumns;

  // The figures. A social worker gets the Census at a glance in this place
  // (owner, 28 Oct 2026); everyone else the pre-assessment card.
  const paCard = (
    <div className="racco-glass" style={{ ...cardStyle, border: '1px solid var(--blue-200)' }}>
      <div style={{ background: 'var(--blue-50)' }}>
        <CardHead level={2} icon="hourglass" tone="warning" title="Pre-assessments waiting on someone" meta={`${paCounts.notFinished} open`} />
      </div>
      {paClear ? (
        <p className="dash-clear">
          <Icon name="check-circle" size={14} style={{ flex: 'none', marginTop: 2, color: 'var(--success-700)' }} />
          <span>
            Nothing waiting: {paCounts.finished === 0 ? 'there are no active children.'
              : paCounts.finished === 1 ? '1 child has finished their pre-assessment.'
                : `${paCounts.finished} children have finished their pre-assessment.`}
          </span>
        </p>
      ) : <div className="racco-tiles" style={{ display: 'grid', gridTemplateColumns: paColumns ? 'repeat(3, minmax(0, 1fr))' : 'minmax(0, 1fr)', gap: 1, background: 'var(--divider)' }}>
        {[
          { label: 'Not yet started', n: Number(census.by_pre_assessment?.not_started) || 0, hint: 'Active children with no pre-assessment started', fg: 'var(--red-700)' },
          { label: 'In progress', n: paCounts.inProgress, hint: 'Started or being re-assessed, not finished', fg: 'var(--warning-700)' },
          /* "In Pre-Assessment" (owner, 15 Nov 2026; it was "In counseling",
             then "Pre-assessed"): every active child whose pre-assessment is
             not finished (not started + in progress + re-assessing, as
             Monitoring counts it), with the finished count in the hint. */
          { label: 'In Pre-Assessment', n: paCounts.notFinished, hint: `Not finished yet · ${paCounts.finished} completed${paCounts.reassessing ? ` · ${paCounts.reassessing} re-assessing` : ''}`, fg: 'var(--blue-700)' },
        ].map((b) => (
          <div key={b.label} className={`dash-figure${paRow ? ' is-row' : ''}`}>
            <span style={{ fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: 'var(--text-3xs)', letterSpacing: '0.08em', textTransform: 'uppercase', color: b.n ? b.fg : 'var(--text-muted)' }}>{b.label}</span>
            <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 32, lineHeight: 1, color: 'var(--text-strong)', fontVariantNumeric: 'tabular-nums' }}>{b.n}</span>
            <span style={{ fontSize: 12, lineHeight: 1.45, color: 'var(--text-muted)' }}>{b.hint}</span>
          </div>
        ))}
      </div>}
    </div>
  );
  const figures = (
    <>
      {!layout.rightRailOn && !isStaff && <CensusCard wide />}
      {isStaff ? <CensusCard wide /> : !isIsa && paCard}
    </>
  );
  // With no third column the day sits right after the figures, not at the foot.
  const day = (isStaff || !layout.rightRailOn) && <TodayCard wide />;
  const reminders = <Reminders gaps={gaps} role={role} />;
  // `plain`: a panel of the Officer's desk tabs, which draws the card itself
  // and sits under the desk's own h2.
  const teamCard = !isPsych && !isStaff && perPsych.length > 0 && ((plain) => (
    <div className={plain ? 'dash-list' : 'racco-glass dash-list'} style={plain ? undefined : cardStyle}>
      <CardHead level={plain ? 3 : 2} title="Clinical team" meta="all time" />
      <table className="dash-team">
        <thead>
          <tr>
            <th scope="col">Psychologist</th>
            <th scope="col" className="dash-bar"><span className="racco-sr-only">Share</span></th>
            <th scope="col">Pre-assessments done</th>
            <th scope="col">Children in care, pre-assessed</th>
          </tr>
        </thead>
        <tbody>
          {perPsych.map((p) => (
            <tr key={p.name}>
              <td>{p.name}</td>
              <td className="dash-bar" aria-hidden="true">
                <span><span style={{ width: `${Math.round(((p.count ?? 0) / perPsychMax) * 100)}%` }} /></span>
              </td>
              <td>{p.count ?? 0}</td>
              <td>{caseload[p.name] ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  ));
  const team = teamCard && teamCard(false);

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
    weekday: 'long', day: 'numeric', month: 'short', year: 'numeric',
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
      <div className="racco-glass dash-head" style={cardStyle}>
        <div>
          <h1 tabIndex={-1}>{greeting()}, {firstName}</h1>
          <div className="dash-head-sub">{today}<Updated at={updatedAt} failed={failed} /></div>
        </div>
        <div className="dash-actions">
          {actions.map((a) => (
            // Hand-built, so it takes the Button's focus-ring class by name.
            <button
              key={a.label} type="button" onClick={() => navigate(a.to)}
              className={`racco-btn dash-action${a.primary ? ' is-primary' : ''}`}
            >
              <Icon name={a.icon} size={18} />{a.label}
            </button>
          ))}
        </div>
      </div>

      {/* Who comes first after the figures. The ISA's console (who is waiting,
          what is broken, who has access) leads theirs; the RACC Officer's
          urgent children come before the desk's long lists; a psychologist's
          unanswered requests lead theirs. */}
      {role === 'Administrator' && <AdminConsole />}
      {isPsych && <AssignmentRequests />}
      {figures}
      {isPsych && <>{day}<MarkSessions /></>}
      {isIsa && (
        <>
          {day}
          {paired ? <div className="dash-pair">{paCard}{team}</div> : <>{paCard}{team}</>}
          {reminders}
        </>
      )}
      {isStaff && <>{day}{reminders}</>}
      {isPsych && reminders}
      {role === 'Officer' && (
        <>
          {reminders}
          {day}
          {OVERSEES_CASEWORK.includes(role) && <CaseworkDesk team={teamCard} />}
        </>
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
                <div style={{ display: 'flex', alignItems: 'flex-end', gap: 10, height: 166, borderBottom: '1px solid var(--border)', padding: '18px 4px 0' }}>
                  {trend.map((b) => (
                    <div key={b.bucket} role="img" aria-label={`${bucketLabel(b.bucket)}: ${b.intake} intake, ${b.terminations} terminations`} style={{ flex: 1, display: 'flex', alignItems: 'flex-end', justifyContent: 'center', gap: 4, height: '100%' }}>
                      <div className="dash-col" data-n={b.intake || ''} title={`${b.intake} intake`} style={{ width: 18, background: 'var(--blue-600)', borderRadius: '4px 4px 0 0', height: `${Math.round((b.intake / trendMax) * 100)}%` }} />
                      <div className="dash-col" data-n={b.terminations || ''} title={`${b.terminations} terminations`} style={{ width: 18, background: 'var(--amber-500)', borderRadius: '4px 4px 0 0', height: `${Math.round((b.terminations / trendMax) * 100)}%` }} />
                    </div>
                  ))}
                </div>
                <div style={{ display: 'flex', gap: 10, padding: '5px 4px 0' }}>
                  {trend.map((b) => (
                    <span key={b.bucket} style={{ flex: 1, textAlign: 'center', fontWeight: 600, fontSize: 11, color: 'var(--text-muted)', wordSpacing: layout.paneWidth < 500 ? '10em' : undefined }} aria-hidden="true">{bucketLabel(b.bucket)}</span>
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
          <div style={{ flex: layout.paneWidth >= 620 ? '0 1 210px' : '1 1 100%', minWidth: 180, ...(layout.paneWidth >= 620 ? { paddingLeft: 18, borderLeft: '1px solid var(--divider)' } : { paddingTop: 12, borderTop: '1px solid var(--divider)' }), display: 'flex', flexDirection: 'column', gap: 9 }}>
            <span className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)' }}>Active case mix</span>
            {caseMix.length === 0
              ? <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No active cases.</span>
              : caseMix.map(([label, n]) => (
                <MiniBar key={label} label={label} value={n} pct={`${Math.round((n / mixMax) * 100)}%`} />
              ))}
          </div>
        </div>
      </div>

      {/* No third column at this width, so the rail's cards come back in: its
          figures and the day up with the rest, the activity stream here. */}
      {!layout.rightRailOn && <ActivityCard />}
    </div>
  );
}
