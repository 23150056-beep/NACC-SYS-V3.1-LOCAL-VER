import { useEffect, useRef, useState } from 'react';
import api from '../api/client';
import { useToast } from '../context/ToastContext';
import { useAssistant } from '../context/AssistantContext';
import {
  Badge, Button, Card, Icon, LiveStatus, MiniBar, Note, PAGE, PageHeader, Segmented, StatCard,
  TD, TH, THEAD_ROW, TR,
} from '../ui';
import { sendFeedback, censusNarrative } from '../api/assistant';

const RANGES = [
  { value: 'weekly', label: 'Weekly' },
  { value: 'monthly', label: 'Monthly' },
  { value: 'yearly', label: 'Annual' },
];
const EMPTY = { total: 0, children: 0, by_case_type: {}, per_psychologist: [], trend: [], terminations_by_reason: {}, pending_pre_assessments: 0, caseload_per_psychologist: [], nacc_service_users: { age_groups: [], case_categories: [] }, attendance: { sessions: 0, completed: 0, no_show: 0, unrecorded: 0, upcoming: 0, cancelled: 0, took_place: 0, no_show_rate: null }, first_session_wait: { seen: 0, median_days: null, longest_days: null, before_record: 0, waiting: 0, longest_waiting_days: null }, pre_assessment_duration: { completed: 0, median_days: null, longest_days: null, no_completion_date: 0, completed_before_start: 0, open: 0 } };

const days = (n) => `${n} ${n === 1 ? 'day' : 'days'}`;

// A median in days with what it leaves out beside it, never instead of it,
// and the rule printed underneath: a figure whose definition nobody can see
// invites the wrong reading. Rows about nobody are left off, as on the
// attendance card. Shared by the wait and the pre-assessment cards, whose
// definitions live in clinical/reports.py beside the assistant's.
function MedianDaysCard({ eyebrow, title, median, caption, facts, rule, empty }) {
  const shown = facts.filter(([, v]) => v !== null);
  return (
    <Card eyebrow={eyebrow} title={title} padding="14px 16px">
      {empty
        ? <p style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>{empty}</p>
        : (
          <>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
              <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 30, lineHeight: 1, color: 'var(--text-strong)' }}>
                {median === null ? '—' : days(median)}
              </span>
              <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>{caption}</span>
            </div>
            {shown.length > 0 && (
              <dl style={{ display: 'grid', gridTemplateColumns: 'auto 1fr', gap: '6px 12px', margin: 0, fontSize: 12.5 }}>
                {shown.map(([label, v]) => (
                  <div key={label} style={{ display: 'contents' }}>
                    <dt style={{ fontWeight: 700, color: 'var(--text-strong)' }}>{label}</dt>
                    <dd style={{ margin: 0, color: 'var(--text-strong)', fontVariantNumeric: 'tabular-nums' }}>{v}</dd>
                  </div>
                ))}
              </dl>
            )}
            <p style={{ fontSize: 12, lineHeight: 1.5, color: 'var(--text-muted)', marginTop: 12 }}>{rule}</p>
          </>
        )}
    </Card>
  );
}

export default function AgencySummary() {
  const toast = useToast();
  // False on a hosted deployment, where the server refuses the narrative.
  const { drafting } = useAssistant();
  const [range, setRange] = useState('monthly');
  const [data, setData] = useState(null);
  // Which range `data` was fetched for: a draft is written from the figures on
  // screen, so it waits until they are the chosen period's.
  const [dataRange, setDataRange] = useState(null);
  const [narrative, setNarrative] = useState(null); // { text, jobId }
  const [narrativeBusy, setNarrativeBusy] = useState(false);
  // The server's sentence when it refused a draft (422); it stays until the next try.
  const [narrativeRefusal, setNarrativeRefusal] = useState('');
  // The server's sentence when it answered 503 (switched off, runtime down): kept
  // on the card, with the button grey and this as its reason, for the visit.
  const [narrativeOff, setNarrativeOff] = useState('');
  // The answer to "was it useful": null, 'useful' or 'not_useful'. One answer per
  // draft - the usage metrics count each draft once.
  const [verdict, setVerdict] = useState(null);
  // The draft request that is out. A new period ends its wait and its answer is
  // dropped (the server still finishes it and logs the job).
  const narrativeFlight = useRef(null);
  const [note, setNote] = useState(''); // the page's polite announcement

  useEffect(() => {
    let live = true;
    api.get(`/reports/summary/?range=${range}`)
      .then((r) => { if (live) { setData(r.data); setDataRange(range); } })
      .catch(() => { if (live) { setData(EMPTY); setDataRange(range); } });
    return () => { live = false; };
  }, [range]);

  // A narrative describes one period. Choosing another clears it - the old words
  // under a new heading would be read as that period's - and ends any request
  // still out for the old one.
  const chooseRange = (next) => {
    if (next === range) return;
    narrativeFlight.current?.abort();
    narrativeFlight.current = null;
    setNarrative(null);
    setNarrativeRefusal('');
    setNarrativeBusy(false);
    setVerdict(null);
    setNote('');
    setRange(next);
  };
  useEffect(() => () => narrativeFlight.current?.abort(), []);

  const downloadCsv = async () => {
    try {
      const res = await api.get(`/reports/summary/?range=${range}&export=csv`, { responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a'); a.href = url; a.download = `agency-summary-${range}.csv`; a.click();
      URL.revokeObjectURL(url);
    } catch { toast.error('Could not export the summary.'); }
  };

  const d = data || EMPTY;
  const trend = (d.trend || []).map((t) => ({ bucket: t.bucket, count: t.count }));
  const trendMax = Math.max(1, ...trend.map((t) => t.count));
  const caseMix = Object.entries(d.by_case_type || {}).sort((a, b) => b[1] - a[1]);
  const caseMixMax = Math.max(1, ...caseMix.map(([, v]) => v));
  const terminations = Object.entries(d.terminations_by_reason || {}).sort((a, b) => b[1] - a[1]);
  const att = d.attendance || EMPTY.attendance;
  // Not-yet-recorded and upcoming only when there are any: a row of zeros
  // about sessions that do not exist is noise on a governance screen.
  const attRows = [['Completed', att.completed], ['No-show', att.no_show],
    ['Not yet recorded', att.unrecorded], ['Upcoming', att.upcoming]]
    .filter(([label, v]) => v > 0 || label === 'Completed' || label === 'No-show');
  const attMax = Math.max(1, ...attRows.map(([, v]) => v));
  const termMax = Math.max(1, ...terminations.map(([, v]) => v));
  const wait = d.first_session_wait || EMPTY.first_session_wait;
  const dur = d.pre_assessment_duration || EMPTY.pre_assessment_duration;
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
  // Two different gaps in the record, so two rows rather than one sum.
  const durGaps = [
    dur.no_completion_date
      ? `${dur.no_completion_date} ${dur.no_completion_date === 1 ? 'has' : 'have'} no completion date` : null,
    dur.completed_before_start
      ? `${dur.completed_before_start} ${dur.completed_before_start === 1 ? 'was completed before its' : 'were completed before their'} start date` : null,
  ];

  const writeNarrative = async () => {
    if (narrativeFlight.current) return;
    const controller = new AbortController();
    narrativeFlight.current = controller;
    setNarrativeBusy(true);
    setNarrativeRefusal('');
    setVerdict(null);
    setNote('Writing the narrative… this can take up to a minute.');
    try {
      // Only finished figures — the model restates these and computes nothing.
      const { draft, job_id } = await censusNarrative({
        period: range,
        completed_pre_assessments: d.total,
        children_seen: d.children,
        pending_pre_assessments: d.pending_pre_assessments,
        ...Object.fromEntries(
          Object.entries(d.by_case_type || {}).map(([k, v]) => [`case_type_${k}`, v])),
      }, { signal: controller.signal });
      setNarrative({ text: draft, jobId: job_id });
      setNote('Narrative drafted. Review it before it goes in any report.');
    } catch (err) {
      // Ended by choosing another period (or leaving): nothing to report.
      if (controller.signal.aborted) return;
      const detail = err.response?.data?.detail;
      if (err.response?.status === 422 && detail) {
        // 422 is a draft that stated something the figures do not hold: it is not
        // shown, and the server's one sentence says so and what to do. Kept on the
        // card rather than in a toast, which is gone before it can be read twice.
        setNarrativeRefusal(detail);
        setNote('');
      } else if (err.response?.status === 503) {
        // A normal state, not a fault: the sentence stays on the card, the button
        // stays grey, and no alert is raised.
        const sentence = typeof detail === 'string' && detail ? detail : 'The assistant is unavailable right now.';
        setNarrativeOff(sentence);
        setNote(sentence);
      } else {
        const sentence = typeof detail === 'string' && detail ? detail : 'Could not write the narrative.';
        setNarrativeRefusal(sentence);
        setNote('');
        toast.error(sentence);
      }
    } finally {
      if (narrativeFlight.current === controller) {
        narrativeFlight.current = null;
        setNarrativeBusy(false);
      }
    }
  };

  // "Useful" and "Not useful" are said back, in words, and recorded once. "Not
  // useful" also discards the draft, so the buttons it was pressed on go; the
  // keyboard goes to the button that drafts another.
  const answer = (outcome) => {
    if (!narrative || verdict) return;
    sendFeedback(narrative.jobId, outcome === 'useful' ? 'accepted' : 'discarded').catch(() => {});
    setVerdict(outcome);
    // "Useful" is said by the status beside the buttons, which is on screen and
    // announced at once; "Not useful" removes that status with the draft, so the
    // page says it.
    if (outcome === 'not_useful') {
      setNarrative(null);
      setNote('Narrative discarded - marked not useful.');
      requestAnimationFrame(() => document.getElementById('narrative-draft-btn')?.focus());
    }
  };

  const psychNames = [...new Set([
    ...(d.per_psychologist || []).map((p) => p.name),
    ...(d.caseload_per_psychologist || []).map((p) => p.name),
  ])];

  return (
    <div style={PAGE} className="racco-print-area">
      <LiveStatus text={note} />
      <PageHeader
        title="Agency Summary"
        subtitle={`${RANGES.find((r) => r.value === range)?.label || range} · RACCO I`}
      >
        <span className="racco-no-print" style={{ display: 'inline-flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <Segmented options={RANGES} value={range} onChange={chooseRange} label="Summary range" />
          <Button variant="secondary" onClick={downloadCsv} iconLeft={<Icon name="download" size={17} />}>Export CSV</Button>
          <Button variant="secondary" onClick={() => window.print()} iconLeft={<Icon name="printer" size={17} />}>Print</Button>
        </span>
      </PageHeader>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 12 }}>
        <StatCard label="Completed pre-assessments" value={d.total} tone="brand" icon={<Icon name="clipboard-check" size={18} />} hint="closed in this period" />
        <StatCard label="Children seen" value={d.children} tone="success" icon={<Icon name="users" size={18} />} hint="distinct children" />
        <StatCard label="Pending pre-assessments" value={d.pending_pre_assessments} tone="amber" icon={<Icon name="hourglass" size={18} />} hint="active children, not finished yet" />
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 12 }}>
        <Card title="Completed sessions over time" padding="14px 16px">
          {trend.length === 0 ? (
            <p style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No sessions in this period.</p>
          ) : (
            <>
              {/* Plain bars rather than a charting library: this is one series
                  of six to nine integers, and the count is printed on each bar
                  — a tooltip nobody can read on paper was doing the same job. */}
              <div style={{ display: 'flex', alignItems: 'flex-end', gap: 8, height: 180, borderBottom: '1px solid var(--border)' }}>
                {trend.map((t) => (
                  <div key={t.bucket} style={{ flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'flex-end', alignItems: 'center', height: '100%' }}>
                    <span className="racco-mono" style={{ fontSize: 10.5, fontWeight: 600, color: 'var(--text-muted)', marginBottom: 3 }}>{t.count}</span>
                    <div style={{ width: '100%', background: 'var(--blue-600)', borderRadius: '5px 5px 0 0', height: `${Math.round((t.count / trendMax) * 92)}%` }} />
                  </div>
                ))}
              </div>
              <div style={{ display: 'flex', gap: 8, paddingTop: 6 }}>
                {trend.map((t) => (
                  <span key={t.bucket} style={{ flex: 1, textAlign: 'center', fontWeight: 600, fontSize: 10.5, color: 'var(--text-muted)' }}>{t.bucket}</span>
                ))}
              </div>
            </>
          )}
        </Card>

        <Card title="Active case mix" padding="14px 16px">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 11 }}>
            {caseMix.length === 0
              ? <p style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No active cases.</p>
              : caseMix.map(([k, v]) => <MiniBar key={k} label={k} value={v} pct={`${Math.round((v / caseMixMax) * 100)}%`} />)}
          </div>
        </Card>
      </div>

      {/* The whole card, not just its button: hiding only the button would
          leave "No narrative drafted yet." with no way to draft one. */}
      {drafting && (
        <Card
          title="Narrative summary"
          actions={(
            <Button id="narrative-draft-btn" variant="secondary" size="sm" onClick={writeNarrative}
                    disabled={narrativeBusy || dataRange !== range || !!narrativeOff} className="racco-no-print"
                    aria-describedby={narrativeOff ? 'narrative-off' : undefined}>
              {narrativeBusy ? 'Writing…' : narrative ? 'Re-draft' : 'Draft narrative'}
            </Button>
          )}
          padding="0"
        >
          <div style={{ padding: '14px 16px', display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ display: 'flex', gap: 11, padding: '10px 12px', background: 'var(--ink-50)', borderLeft: '3px solid var(--border-strong)', borderRadius: '0 8px 8px 0' }}>
              <Icon name="file-pen" size={17} style={{ color: 'var(--text-muted)', flex: 'none', marginTop: 1 }} />
              <p style={{ fontStyle: 'italic', fontSize: 11.5, lineHeight: 1.55, color: 'var(--text-muted)' }}>
                Drafted from the figures above. Every number is computed by the system; the assistant only writes the
                prose around them. Review before it goes in any report.
              </p>
            </div>
            {narrativeOff && (
              // Why the button is grey, in the server's words.
              <Note tone="warning" icon="alert-triangle" style={{ borderRadius: 8 }}>
                <span id="narrative-off">Narrative unavailable: {narrativeOff}</span>
              </Note>
            )}
            {narrativeRefusal && (
              <Note tone="warning" icon="alert-triangle" style={{ borderRadius: 8 }}>
                <span role="alert">{narrativeRefusal}</span>
              </Note>
            )}
            {narrative ? (
              <>
                <p style={{ whiteSpace: 'pre-wrap', fontSize: 13.5, lineHeight: 1.7, color: 'var(--text-body)' }}>{narrative.text}</p>
                <div className="racco-no-print" style={{ display: 'flex', alignItems: 'center', gap: 8, justifyContent: 'flex-end' }}>
                  <span style={{ flex: 1, fontWeight: 600, fontSize: 11.5, color: 'var(--text-faint)' }}>
                    {verdict ? null : 'Your answer trains nothing — it is counted so the feature can be judged.'}
                    {/* Always in the tree, empty until an answer is given, so that
                        what it then says is both seen and announced. */}
                    <span role="status" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: 'var(--success-700)' }}>
                      {verdict === 'useful' && (
                        <><Icon name="check-circle-2" size={15} aria-hidden="true" />Thank you - marked useful.</>
                      )}
                    </span>
                  </span>
                  {/* aria-disabled, not disabled, once answered: the key stays where it is. */}
                  <Button
                    variant="secondary" size="sm" aria-disabled={verdict ? true : undefined}
                    onClick={() => answer('not_useful')}
                  >
                    Not useful
                  </Button>
                  <Button
                    variant="secondary" size="sm" aria-disabled={verdict ? true : undefined}
                    aria-pressed={verdict === 'useful'}
                    style={{ background: 'var(--success-50)', borderColor: 'var(--success-100)', color: 'var(--success-700)', ...(verdict ? { opacity: 0.7 } : {}) }}
                    onClick={() => answer('useful')}
                  >
                    {verdict === 'useful' ? 'Marked useful' : 'Useful'}
                  </Button>
                </div>
              </>
            ) : (
              <p style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No narrative drafted yet.</p>
            )}
          </div>
        </Card>
      )}

      <Card eyebrow="NACC-SAMD reporting" title="Service users (current)" padding="0">
        {/* A table that can scroll sideways is a region the keyboard can reach and
            scroll (axe: scrollable-region-focusable); it overflows once the side
            rails take their share of a 1280px window. */}
        <div className="racco-scroll" style={{ overflowX: 'auto' }} role="region" aria-label="Service users by age group and sex" tabIndex={0}>
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead><tr style={THEAD_ROW}>
              {['Age group', 'Male', 'Female', 'Total'].map((h) => <th key={h} scope="col" style={TH}>{h}</th>)}
            </tr></thead>
            <tbody>
              {(d.nacc_service_users?.age_groups || []).length === 0
                ? <tr><td colSpan={4} style={{ padding: 16, color: 'var(--text-faint)', fontSize: 12.5 }}>No active children.</td></tr>
                : d.nacc_service_users.age_groups.map((g) => (
                  <tr key={g.label} style={TR}>
                    <td style={{ ...TD, fontWeight: 700, color: 'var(--text-strong)' }}>{g.label}</td>
                    <td style={TD}>{g.male}</td>
                    <td style={TD}>{g.female}</td>
                    <td className="racco-mono" style={{ ...TD, fontWeight: 700, color: 'var(--blue-600)' }}>{g.total}</td>
                  </tr>
                ))}
            </tbody>
          </table>
        </div>
        <div style={{ padding: '12px 15px', borderTop: '1px solid var(--divider)' }}>
          <div className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)', marginBottom: 8 }}>By case category</div>
          {(d.nacc_service_users?.case_categories || []).length === 0 ? (
            <p style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No active children.</p>
          ) : (
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {d.nacc_service_users.case_categories.map((c) => <Badge key={c.label} tone="neutral" size="sm">{c.label} · {c.count}</Badge>)}
            </div>
          )}
        </div>
        <Note icon="stamp">
          Mirrors the Service Users block of the NACC certification form (NACC-SAMD-GF-000, June 2025).
        </Note>
      </Card>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: 12 }}>
        {/* Attendance, by the one definition in clinical/reports.py that the
            assistant's statistics use too — so "what's our no-show rate?"
            and this card cannot disagree. The rule is printed on the card:
            a rate whose denominator nobody can see invites the wrong reading. */}
        <Card eyebrow="All sessions on record" title="Attendance" padding="14px 16px">
          {att.sessions === 0 && att.cancelled === 0
            ? <p style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No sessions on record.</p>
            : (
              <>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, flexWrap: 'wrap', marginBottom: 12 }}>
                  <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 30, lineHeight: 1, color: 'var(--text-strong)' }}>
                    {att.no_show_rate === null ? '—' : `${att.no_show_rate}%`}
                  </span>
                  <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                    no-show rate · {att.no_show} of {att.took_place} {att.took_place === 1 ? 'session' : 'sessions'} that took place
                  </span>
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 11 }}>
                  {attRows.map(([label, v]) => (
                    <MiniBar key={label} label={label} value={v} pct={`${Math.round((v / attMax) * 100)}%`} color="var(--blue-500)" />
                  ))}
                </div>
                <p style={{ fontSize: 12, lineHeight: 1.5, color: 'var(--text-muted)', marginTop: 12 }}>
                  The rate counts sessions whose time has passed and that were recorded as completed or no-show.
                  {' '}Cancelled sessions ({att.cancelled}) and past sessions nobody has recorded yet are left out.
                </p>
              </>
            )}
        </Card>

        <MedianDaysCard
          eyebrow="All children on record" title="Wait for a first session"
          median={wait.median_days}
          caption={`median wait · ${plural(wait.seen, 'child', 'children')} seen`}
          empty={wait.seen === 0 && wait.waiting === 0 && wait.before_record === 0
            ? 'No child has been seen or is waiting.' : null}
          facts={[
            ['Longest wait', wait.longest_days === null ? null : days(wait.longest_days)],
            ['Still waiting now', wait.waiting === 0 ? null
              : `${plural(wait.waiting, 'child', 'children')} · longest ${days(wait.longest_waiting_days)} so far`],
            ['Not counted', wait.before_record === 0 ? null
              : `${wait.before_record} whose first session is dated before their record`],
          ]}
          rule={'Counted from the day a child’s record was created here to their first session recorded as completed. '
            + 'Children still waiting are not in the median, and neither is a first session dated before the record existed.'}
        />

        <MedianDaysCard
          eyebrow="All pre-assessments on record" title="Time in pre-assessment"
          median={dur.median_days}
          caption={`median · ${plural(dur.completed, 'pre-assessment', 'pre-assessments')} completed`}
          empty={dur.completed === 0 && dur.open === 0 && dur.no_completion_date === 0 && dur.completed_before_start === 0
            ? 'No pre-assessment has been started.' : null}
          facts={[
            ['Longest', dur.longest_days === null ? null : days(dur.longest_days)],
            ['Still open', dur.open === 0 ? null : `${dur.open} · counted once completed`],
            ['Not counted', durGaps[0]],
            [durGaps[0] ? 'Also not counted' : 'Not counted', durGaps[1]],
          ]}
          rule="Counted from a pre-assessment’s start date to the day it was completed. Pending and in-progress ones are left out until they are completed."
        />

        <Card title="Terminations by reason" padding="14px 16px">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 11 }}>
            {terminations.length === 0
              ? <p style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No terminations in this period.</p>
              : terminations.map(([k, v]) => (
                <MiniBar key={k} label={k} value={v} pct={`${Math.round((v / termMax) * 100)}%`} color="var(--amber-500)" />
              ))}
          </div>
        </Card>

        <Card eyebrow="Clinical team" title="Activity &amp; caseload" padding="0">
          <div className="racco-scroll" style={{ overflowX: 'auto' }} role="region" aria-label="Completed pre-assessments and active caseload by psychologist" tabIndex={0}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead><tr style={THEAD_ROW}>
                {['Psychologist', 'Pre-assessments', 'Active caseload'].map((h) => <th key={h} scope="col" style={TH}>{h}</th>)}
              </tr></thead>
              <tbody>
                {psychNames.length === 0
                  ? <tr><td colSpan={3} style={{ padding: 16, color: 'var(--text-faint)', fontSize: 12.5 }}>No activity in this period.</td></tr>
                  : psychNames.map((name) => (
                    <tr key={name} style={TR}>
                      <td style={{ ...TD, fontWeight: 700, color: 'var(--text-strong)' }}>{name}</td>
                      <td className="racco-mono" style={TD}>{(d.per_psychologist || []).find((p) => p.name === name)?.count || 0}</td>
                      <td className="racco-mono" style={TD}>{(d.caseload_per_psychologist || []).find((p) => p.name === name)?.caseload || 0}</td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </div>
  );
}
