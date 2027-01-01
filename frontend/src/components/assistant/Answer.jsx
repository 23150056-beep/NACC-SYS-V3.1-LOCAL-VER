import { Link, useNavigate } from 'react-router-dom';
import { Badge, roleLabel } from '../../ui';
import { gapButton, gapMeta, gapTarget } from '../../config/careGaps';
import { agencyDateText, clock, clockRange } from '../../utils/time';
import BriefFacts from '../BriefFacts';

/* What the assistant answered, drawn from the plain data the server sent.
 *
 * Nothing rendered here is model prose - every name, date and count came out of
 * the database under the caller's own scope. That is what makes an invented
 * child name impossible rather than merely unlikely.
 *
 * Lists are lists (ul/li) so a screen reader says how many rows there are, and
 * a child's name is a link to the record wherever the payload carries the id.
 * `onNavigate` runs before any link is followed: below 640px the panel covers
 * the page, so it has to get out of the way of where the link goes. */

const NO_LIST = { listStyle: 'none', margin: 0, padding: 0 };
const NAME_LINK = { fontWeight: 700, color: 'var(--text-strong)' };

export function Line({ children, muted = false }) {
  return (
    <div style={{
      fontSize: 14,
      lineHeight: 1.55,
      color: muted ? 'var(--text-muted)' : 'var(--text-body)',
      padding: '2px 0',
    }}>{children}</div>
  );
}

function Pill({ children }) {
  return (
    <span style={{
      marginLeft: 6, padding: '1px 6px', borderRadius: 'var(--radius-pill)',
      fontSize: 12, fontWeight: 700, textTransform: 'capitalize',
      background: 'var(--ink-50)', color: 'var(--text-muted)',
    }}>{children}</span>
  );
}

function ChildLink({ id, name, onNavigate, style = NAME_LINK }) {
  if (!id) return <strong>{name}</strong>;
  return <Link to={`/report/child/${id}`} onClick={onNavigate} style={style}>{name}</Link>;
}

function Items({ children }) {
  return <ul className="as-list" style={NO_LIST}>{children}</ul>;
}

function Row({ children }) {
  return <li style={{ padding: '2px 0' }}><Line>{children}</Line></li>;
}

function Breakdown({ result, onNavigate }) {
  // get_statistics. A plain total is a figure, styled like the headcount
  // answer so every "how many" reads as the same kind of answer. A breakdown
  // is a table with a thin bar per row: the table carries every value and is
  // what a screen reader gets; the bars are decorative and only help the eye
  // compare. One hue for one series, --blue-500 because it passes the palette
  // checks against this surface where --brand's darker step does not.
  const rows = result.rows || [];
  const max = Math.max(1, ...rows.map((r) => r.count));
  // A figure, when the server sends one, is what the question asked for when
  // that is not a count - "how long do children wait?" is in days.
  const figure = result.figure || { value: result.total, label: result.subject };
  return (
    <div>
      {rows.length === 0 ? (
        <div style={{ display: 'flex', alignItems: 'baseline', gap: 8, flexWrap: 'wrap', marginBottom: 4 }}>
          <span style={{
            fontFamily: 'var(--font-display)', fontSize: 26,
            fontWeight: 700, color: 'var(--text-strong)', lineHeight: 1.1,
          }}>{figure.value}</span>
          <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>{figure.label}</span>
        </div>
      ) : (
        <table className="as-bars">
          {/* Drawn as the answer's heading; kept here to name the table. */}
          <caption className="racco-sr-only">{result.title}</caption>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label}>
                <th scope="row" style={{
                  textAlign: 'left', fontWeight: 400, color: 'var(--text-strong)',
                  padding: '3px 8px 3px 0', verticalAlign: 'middle', wordBreak: 'break-word',
                }}>{r.label}</th>
                <td aria-hidden="true" style={{ width: '38%', padding: '3px 0', verticalAlign: 'middle' }}>
                  {r.count > 0 && (
                    <div style={{
                      height: 10, minWidth: 2, width: `${(100 * r.count) / max}%`,
                      background: 'var(--blue-500)', borderRadius: 5,
                    }} />
                  )}
                </td>
                <td style={{
                  textAlign: 'right', padding: '3px 0 3px 8px', verticalAlign: 'middle',
                  color: 'var(--text-strong)', fontVariantNumeric: 'tabular-nums',
                  whiteSpace: 'nowrap',
                }}>{r.count}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {result.note && <Line muted>{result.note}</Line>}
      {/* The screen this number comes from, when the reader can open it - the
          check on a number that looks wrong is one click away. */}
      {result.screen && (
        <div style={{ marginTop: 6 }}>
          <Link to={result.screen.path} onClick={onNavigate} style={{
            fontSize: 12, fontWeight: 600, color: 'var(--brand)',
          }}>Open {result.screen.label}</Link>
        </div>
      )}
    </div>
  );
}

// "2026-12-28" or an ISO moment -> "Mon 28 Dec", on the agency's day.
const dayLabel = (value) => agencyDateText(value, { weekday: 'short', day: 'numeric', month: 'short' });

function byDay(items, dayOf) {
  const days = new Map();
  for (const item of items) {
    const day = dayOf(item);
    if (!days.has(day)) days.set(day, []);
    days.get(day).push(item);
  }
  return [...days.entries()];
}

// A cut-off list must never read as the whole one.
function Cut({ result, shown, rest }) {
  return result.total > shown
    ? <Line muted>Showing {shown} of {result.total}.{rest ? ` ${rest}` : ''}</Line>
    : null;
}

function Availability({ result }) {
  if (!result.items.length) return <Line muted>No free slots in that period.</Line>;
  return (
    <>
      {byDay(result.items, (s) => s.date).map(([date, list]) => (
        <section key={date} className="as-day">
          <h4>{dayLabel(date)}</h4>
          <ul style={NO_LIST}>
            {list.map((s, i) => (
              <li key={i} className="as-slot">
                <strong>{s.psychologist}</strong>
                <span>{clockRange(s.start, s.end)}</span>
                {/* Places left, not just "free": a window with one place is a
                    different answer from a window with four. */}
                <span className="as-pill">{s.remaining} left</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
      <Cut result={result} shown={result.items.length} />
    </>
  );
}

function PeopleCount({ result }) {
  // Colleagues, not children. Rendered like the child count so the two read as
  // the same kind of answer - the bug this tool fixes was one being served as
  // the other.
  return (
    <div style={{ display: 'flex', alignItems: 'baseline', gap: 8 }}>
      <span style={{
        fontFamily: 'var(--font-display)', fontSize: 26,
        fontWeight: 700, color: 'var(--text-strong)', lineHeight: 1.1,
      }}>{result.count}</span>
      <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>
        {result.role === 'anyone' ? 'active accounts' : `active ${roleLabel(result.role)} accounts`}
      </span>
    </div>
  );
}

function Appointments({ result, onNavigate }) {
  if (!result.items.length) {
    // "Nothing scheduled" is the wrong sentence for "who did I see
    // yesterday?" - nothing was scheduled is not nothing happened.
    const past = ['yesterday', 'last_week', 'last_month', 'last_year'].includes(result.when);
    return <Line muted>{past ? 'Nothing recorded.' : 'Nothing scheduled.'}</Line>;
  }
  // Staff and administrators hold no sessions, so they get the agency's
  // calendar - said out loud, with whose session each row is, because the same
  // question answers differently for a psychologist.
  const agency = result.scope === 'agency';
  // An older answer has only `when`, "Wed 30 Sep, 2:00 PM".
  const dayOf = (a) => (a.start ? dayLabel(a.start) : String(a.when).split(', ')[0]);
  const timeOf = (a) => (a.start ? clock(a.start) : String(a.when).split(', ')[1]);
  return (
    <>
      {agency && <Line muted>Across the agency:</Line>}
      {byDay(result.items, dayOf).map(([day, list]) => (
        <section key={day} className="as-day">
          <h4>{day}</h4>
          <ul style={NO_LIST}>
            {list.map((a, i) => (
              <li key={a.id ?? i} className="as-appt">
                <strong className="as-appt-time">
                  {a.id ? (
                    <Link to={`/schedule?appointment=${a.id}`} onClick={onNavigate}
                          aria-label={`Open the ${timeOf(a)} session`}>{timeOf(a)}</Link>
                  ) : timeOf(a)}
                </strong>
                <div>
                  <ChildLink id={a.child_id} name={a.child} onNavigate={onNavigate} />
                  <div className="as-sub">
                    {a.purpose}{agency && a.psychologist ? ` · ${a.psychologist}` : ''}
                  </div>
                  {a.status && a.status !== 'scheduled' && <Pill>{a.status.replace('_', ' ')}</Pill>}
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
      <Cut result={result} shown={result.items.length} rest="Open the Calendar to see the rest." />
    </>
  );
}

function Children({ result, onNavigate }) {
  if (result.items.length) {
    return (
      <>
      <Items>
        {result.items.map((c) => (
          <li key={c.id} style={{ padding: '3px 0' }}>
            <Line>
              <ChildLink id={c.id} name={c.name} onNavigate={onNavigate} />
            </Line>
            {/* The problem that matched, so the list can be read without
                opening every record. */}
            {c.problems?.length > 0 && (
              <div style={{ fontSize: 12.5, lineHeight: 1.5, color: 'var(--text-muted)' }}>
                {c.problems.join(' · ')}
              </div>
            )}
          </li>
        ))}
      </Items>
      <Cut result={result} shown={result.items.length} rest="Open Records to see the rest." />
      </>
    );
  }
  // No match. The tool says what "none" means for the question that was asked
  // - this branch renders more than one tool's list, and the concern search's
  // sentence answered "which children have no psychologist?" with "no open
  // concern matches that wording". What the agency records arrives as buttons
  // under the answer, which search for exactly that without the model.
  return (
    <>
      <Line muted>{result.empty || 'No open concern matches that wording.'}</Line>
      {result.available?.length > 0 && (
        <Line muted>These concerns are recorded in your caseload. Choose one to search for it.</Line>
      )}
    </>
  );
}

function CareGaps({ result, role, onNavigate }) {
  // A social worker's answer brings its own empty sentence: their rules are
  // not about anything being overdue.
  if (!result.groups.length) return <div className="as-card"><Line muted>{result.empty || 'Nobody is overdue.'}</Line></div>;
  return (
    <>
      <ul className="as-cards">
        {result.groups.map((group) => (
          <li key={group.child_id ?? group.child} className="as-card">
            <Line><ChildLink id={group.child_id} name={group.child} onNavigate={onNavigate} /></Line>
            <ul style={NO_LIST}>
              {group.gaps.map((g) => {
                const meta = gapMeta(g.type, g.severity, role);
                return (
                  <li key={g.type} className="as-gap">
                    {/* The sentence the Dashboard shows, not the internal slug. */}
                    <span>{g.message || g.type}</span>
                    {group.child_id && (
                      <Link to={gapTarget({ ...g, child_id: group.child_id }, role)} onClick={onNavigate}
                            className="as-open" aria-label={`${gapButton(meta, g.type, role)}: ${group.child}`}>
                        {gapButton(meta, g.type, role)}
                      </Link>
                    )}
                  </li>
                );
              })}
            </ul>
          </li>
        ))}
      </ul>
      {/* The ISA's list is the whole agency. A cut-off list must never read as
          the whole list. */}
      {result.total > result.groups.length && (
        <Line muted>
          Showing {result.groups.length} of {result.total} children
          ({result.gap_total} things to do in all). The Dashboard lists the rest.
        </Line>
      )}
      {result.total <= result.groups.length && result.gap_total > 1 && (
        <Line muted>{result.gap_total} things to do across {result.total} {result.total === 1 ? 'child' : 'children'}.</Line>
      )}
    </>
  );
}

function Summary({ result, onNavigate }) {
  const navigate = useNavigate();
  const go = (to) => { onNavigate?.(); navigate(to); };
  if (result.match === 'none') {
    return (
      <Line muted>
        {result.name ? <>No child of yours matches “{result.name}”.</> : 'That child is not in your records.'}
      </Line>
    );
  }
  if (result.match === 'several') {
    return (
      <>
        {/* `near`: a guess from part of the name, so never answered as if
            it were the child asked for. */}
        <Line muted>
          {result.near
            ? `No child of yours is named “${result.name}”. Did you mean:`
            : 'Several children match - which one?'}
        </Line>
        <Items>
          {result.items.map((c) => (
            <Row key={c.id}>
              <ChildLink id={c.id} name={c.name} onNavigate={onNavigate} />
              {c.ref && <span className="racco-mono" style={{ color: 'var(--text-muted)' }}> · {c.ref}</span>}
            </Row>
          ))}
        </Items>
      </>
    );
  }
  const { child, facts, link } = result;
  return (
    <>
      <Line>
        <strong>{child.name}</strong>
        <span style={{ color: 'var(--text-muted)' }}> · {child.status}</span>
        {link && (
          <>
            <span style={{ color: 'var(--text-muted)' }}> · </span>
            <Link to={link.path} onClick={onNavigate}
                  style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--brand)' }}>{link.label}</Link>
          </>
        )}
      </Line>
      {/* The facts the brief panel opens with: the same dict, the same scope
          and the same carry-history rules, with the record's social worker's
          next steps. */}
      <div style={{ marginTop: 8 }}>
        <BriefFacts facts={facts} onGo={go} badgeSize="md"
                    onOpenOverview={() => go(`/report/child/${child.id}?tab=overview`)} />
      </div>
      {result.remarks?.length > 0 && (
        <div style={{ marginTop: 10 }}>
          <div className="racco-eyebrow">Latest case notes</div>
          <Items>
            {result.remarks.map((r, i) => (
              <li key={i}><Line muted>{r.date}: {r.text}</Line></li>
            ))}
          </Items>
        </div>
      )}
    </>
  );
}

function Flags({ result, onNavigate }) {
  if (!result.items.length) return <div className="as-card"><Line muted>No flagged self-reports.</Line></div>;
  return (
    <>
      <Items>
        {result.items.map((f, i) => (
          <li key={i} className="as-flag">
            <div style={{ fontWeight: 700, fontSize: 13 }}>
              <ChildLink id={f.child_id} name={f.child} onNavigate={onNavigate} />
              {f.reviewed && <Badge tone="neutral" style={{ marginLeft: 6 }}>reviewed</Badge>}
            </div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
              {f.question}
            </div>
            {/* The child's own words, quoted. A flag without them is not
                something anyone can act on. */}
            <div style={{ fontSize: 13, marginTop: 4, fontStyle: 'italic' }}>
              “{f.answer}”
            </div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 4 }}>
              {f.date}
            </div>
          </li>
        ))}
      </Items>
      {/* Never let a truncated list read as the whole list - these are
          children reporting distress. */}
      {result.total > result.items.length && (
        <Line muted>
          Showing {result.items.length} of {result.total}. Open Progress
          Monitoring to read the rest.
        </Line>
      )}
    </>
  );
}

// **x** marks the name of a button or screen.
const bold = (text) => text.split(/\*\*(.+?)\*\*/).map((part, i) => (
  // eslint-disable-next-line react/no-array-index-key
  i % 2 ? <strong key={i}>{part}</strong> : part
));

// `childId` is the record that is open; it never leaves the browser.
function Howto({ result, onNavigate, childId }) {
  const navigate = useNavigate();
  const { lead, who, topic } = result;
  if (who || !topic) return <Line>{bold(who || lead || '')}</Line>;
  const { link } = topic;
  const forChild = Boolean(childId && link?.child_to);
  const to = link && (forChild ? link.child_to.replace('{child}', childId) : link.to);
  return (
    <div className="as-howto">
      {lead && <p>{lead}</p>}
      <h4>{topic.title}</h4>
      <ol>{topic.steps.map((step) => <li key={step}>{bold(step)}</li>)}</ol>
      {topic.note && <p className="as-sub">{bold(topic.note)}</p>}
      {link && (
        <button type="button" className="as-go" onClick={() => { onNavigate?.(); navigate(to); }}>
          {(forChild && link.child_label) || link.label}
        </button>
      )}
    </div>
  );
}

// The line above an answer, beside its filter. null where the body says it.
export function headingOf(result) {
  const n = result?.total ?? result?.items?.length ?? 0;
  const of = (one, many) => (n ? `${n} ${n === 1 ? one : many}` : null);
  switch (result?.kind) {
    case 'appointments': return of('session', 'sessions');
    case 'availability': return of('open time', 'open times');
    case 'children':
    case 'care_gaps': return of('child', 'children');
    case 'self_report_flags': return of('self-report', 'self-reports');
    case 'breakdown': return result.rows?.length ? result.title : null;
    default: return null;
  }
}

function body({ result, onNavigate, childId }) {
  switch (result?.kind) {
    case 'breakdown': return <Breakdown result={result} onNavigate={onNavigate} />;
    case 'availability': return <Availability result={result} />;
    case 'people_count': return <PeopleCount result={result} />;
    case 'appointments': return <Appointments result={result} onNavigate={onNavigate} />;
    case 'children': return <Children result={result} onNavigate={onNavigate} />;
    case 'summary': return <Summary result={result} onNavigate={onNavigate} />;
    case 'message': return <Line muted>{result.text}</Line>;
    case 'howto': return <Howto result={result} onNavigate={onNavigate} childId={childId} />;
    case 'ask': return <Line>{result.text}</Line>;
    default: return null;
  }
}

export default function Answer(props) {
  // These two draw their own cards, one per child and one per flag.
  const { kind } = props.result || {};
  if (kind === 'care_gaps') return <CareGaps {...props} />;
  if (kind === 'self_report_flags') return <Flags {...props} />;
  return <div className="as-card">{body(props)}</div>;
}
