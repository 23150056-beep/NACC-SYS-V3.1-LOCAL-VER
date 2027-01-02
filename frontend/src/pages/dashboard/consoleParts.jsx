/* eslint-disable react-refresh/only-export-components -- this file is the shared parts: the components and the constants they are built from, which change together */
import { Fragment, useEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { verifyPsychologist } from '../../api/auth';
import { useCensus } from '../../context/CensusContext';
import { useConfirm } from '../../context/ConfirmContext';
import { useToast } from '../../context/ToastContext';
import { firstError } from '../../utils/errors';
import { Button, Icon, IconChip, Skeleton } from '../../ui';
import { agencyDateText, clock, timeAgo } from '../../utils/time';

/* The parts the ISA's admin console (AdminConsole.jsx) and the RACC Officer's
 * casework desk (CaseworkDesk.jsx) share: the card and its head, the queue
 * tiles and the rows that open under them, the overview hook, the workload
 * card, the tabs that join cards into one. Lifted out of AdminConsole.jsx so the two cannot drift; the lift
 * itself changed nothing on the ISA's console; the only pixels that differ from
 * before are the RACC Officer's chip and avatar tone in People & access.
 *
 * Nothing here knows which role it is drawn for. The desk's data never carries
 * a person's email address, an account queue or a sign-in: what is drawn is
 * what the endpoint sent.
 */

/* ------------------------------ shared bits ------------------------------ */

export const cardStyle = {
  background: 'var(--surface)', border: '1px solid var(--border)',
  borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', overflow: 'hidden',
};

// level 3 sits under DeskHeader's h2; a card outside a desk passes 2.
export function CardHead({ icon, tone, title, meta, children, level = 3 }) {
  const Heading = `h${level}`;
  return (
    <div style={{ padding: '12px 14px', display: 'flex', alignItems: 'center', gap: 10, borderBottom: '1px solid var(--divider)' }}>
      {icon && <IconChip icon={icon} tone={tone} />}
      <Heading style={{ flex: 1, fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: 15, letterSpacing: '-0.01em', color: 'var(--text-strong)' }}>{title}</Heading>
      {meta && <span style={{ fontWeight: 600, fontSize: 12, color: 'var(--text-muted)' }}>{meta}</span>}
      {children}
    </div>
  );
}

export function SubHead({ children, meta }) {
  return (
    <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 8, marginBottom: 8 }}>
      <span className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)' }}>{children}</span>
      {meta && <span style={{ fontWeight: 600, fontSize: 11.5, color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>{meta}</span>}
    </div>
  );
}

export const linkBtn = {
  border: 'none', background: 'transparent', padding: 0, cursor: 'pointer',
  fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12, color: 'var(--blue-700)',
  display: 'inline-flex', alignItems: 'center', gap: 4, whiteSpace: 'nowrap',
};

export const plural = (n, one, many) => (n === 1 ? one : many);

// A line that says what the good case looks like, so an empty list reads as
// good news and not as a section that failed to load.
export function Quiet({ children }) {
  return <div style={{ fontSize: 12.5, lineHeight: 1.5, color: 'var(--text-muted)', padding: '2px 0' }}>{children}</div>;
}

// A 'YYYY-MM-DD' string is a day and an ISO string an instant; both are
// worded in the agency's zone (utils/agencyTime.js).
export const monthDay = (value) => agencyDateText(value, { month: 'short', day: 'numeric' });

/* ------------------------------ 1. header ------------------------------ */

// Ticks the component so "Last checked 3 min ago" keeps counting without
// anybody touching the page.
function useTick(ms) {
  const [, setN] = useState(0);
  useEffect(() => {
    const id = setInterval(() => setN((n) => n + 1), ms);
    return () => clearInterval(id);
  }, [ms]);
}


export function DeskHeader({ title, noun, icon, checkedAt, busy, failed, onRefresh }) {
  useTick(30000);
  // What a screen reader is told. The visible "Last checked N min ago" counts
  // up on its own, so it is not a live region (every minute would be spoken);
  // this changes only when a load starts or finishes. A refresh that failed is
  // spoken by the alert below, and a first load that failed by the error card.
  const spoken = busy ? `Checking the ${noun}.`
    : checkedAt && !failed ? `The ${noun} was checked at ${clock(new Date(checkedAt))}.` : '';
  return (
    <div className="racco-page-head racco-glass" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', padding: '4px 2px 0' }}>
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7 }}>
        <Icon name={icon} size={15} style={{ color: 'var(--blue-600)' }} />
        <h2 className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)', color: 'var(--blue-700)' }}>{title}</h2>
      </span>
      <span role="status" className="racco-sr-only">{spoken}</span>
      <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 600, fontSize: 12, color: 'var(--text-muted)' }}>
        {busy && !checkedAt ? 'Checking…' : checkedAt ? `Last checked ${timeAgo(checkedAt)}` : 'Not checked yet'}
        <span aria-hidden="true">·</span>
        {/* Not `disabled` while it loads: a disabled button loses the keyboard
            focus, and the person who pressed Enter on it is left at the top of
            the page. It stays focusable and says it is busy; the click is
            ignored (as the Test buttons do). */}
        <button type="button" onClick={busy ? undefined : onRefresh} aria-disabled={busy || undefined} aria-label={`Refresh the ${noun}`} style={{ ...linkBtn, cursor: busy ? 'default' : 'pointer', opacity: busy ? 0.7 : 1 }}>
          <Icon name="refresh-cw" size={13} style={busy ? { animation: 'racco-spin 0.8s linear infinite' } : undefined} />
          Refresh
        </button>
      </span>
      {failed && checkedAt && (
        <span role="alert" style={{ flexBasis: '100%', fontWeight: 600, fontSize: 12, color: 'var(--red-700)' }}>
          Could not refresh, so this is what was loaded {timeAgo(checkedAt)}.
        </span>
      )}
    </div>
  );
}

/* ----------------------------- 2. needs you ----------------------------- */

// What each queue is called and drawn as. Singular for one, plural otherwise;
// the numbers, the hint under them and the rows all come from the server.
export const QUEUES = {
  lockouts: { icon: 'lock', label: ['Sign-in lockout', 'Sign-in lockouts'] },
  new_accounts: { icon: 'user-plus', label: ['New account', 'New accounts'] },
  psychologists_to_verify: { icon: 'badge-check', label: ['Psychologist to verify', 'Psychologists to verify'] },
  temp_passwords: { icon: 'key-round', label: ['Temp password unchanged', 'Temp passwords unchanged'] },
  stuck_requests: { icon: 'hourglass', label: ['Psychologist request stuck', 'Psychologist requests stuck'], open: 'Open Records' },
  no_social_worker: { icon: 'user-x', label: ['No social worker yet', 'No social worker yet'], open: 'Open Records' },
  archived_holder: { icon: 'archive', label: ['Held by an unavailable account', 'Held by an unavailable account'], open: 'Open Records' },
  names_to_fix: { icon: 'type', label: ['Name to fix', 'Names to fix'] },
  duplicates: { icon: 'copy', label: ['Possible duplicate', 'Possible duplicates'], open: 'Open Records' },
};


export function QueueLabel({ children, meta }) {
  return (
    <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 8, padding: '7px 14px 6px', background: 'var(--ink-25)' }}>
      <span className="racco-eyebrow" style={{ fontSize: 'var(--text-3xs)' }}>{children}</span>
      <span style={{ fontWeight: 600, fontSize: 11.5, color: 'var(--text-muted)' }}>{meta}</span>
    </div>
  );
}

// 5 tiles in 4 columns is 3 then 2, not 4 then 1.
function rowSizes(n, cols) {
  const sizes = [];
  for (let left = n; left > 0; left -= sizes[sizes.length - 1]) {
    sizes.push(left === cols + 1 && cols > 2 ? Math.ceil(left / 2) : Math.min(cols, left));
  }
  return sizes;
}

function Tile({ queue, urgent, tight, row, open, onToggle, panelId, span }) {
  const navigate = useNavigate();
  const [hover, setHover] = useState(false);
  const meta = QUEUES[queue.key];
  const live = queue.count > 0;
  const expandable = live && queue.items.length > 0;
  // Amber is for the people-blocked queue only. The tidy-up queue keeps a
  // neutral chip, and a zero is drawn faint so it reads as "nothing to do".
  const action = urgent && live;
  const lines = tight ? 2 : 1; // phones: reserve two lines so hints line up across a row
  const label = meta.label[queue.count === 1 ? 0 : 1];
  const interactive = expandable || (live && !!queue.link);
  const chevron = interactive && (
    <Icon name={open ? 'chevron-down' : 'chevron-right'} size={17} style={{ color: hover || open ? 'var(--blue-600)' : 'var(--ink-400)', transition: 'transform var(--dur-fast) var(--ease-out)' }} />
  );
  // `row`: a tile with its line to itself reads across, at about half the height.
  const body = (
    <>
      <span style={{ display: 'flex', alignItems: 'center', gap: 10, marginRight: row ? 0 : 4 }}>
        <IconChip icon={meta.icon} tone={action ? 'warning' : 'neutral'} size={30} style={live ? undefined : { color: 'var(--text-faint)' }} />
        <span style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 30, lineHeight: 1, color: live ? 'var(--text-strong)' : 'var(--text-faint)', fontVariantNumeric: 'tabular-nums' }}>{queue.count}</span>
        {!row && <span style={{ flex: 1 }} />}
        {!row && chevron}
      </span>
      <span style={{ display: 'flex', flexDirection: 'column', gap: row ? 0 : 2, minWidth: 0, flex: row ? 1 : undefined }}>
        <span style={{ fontWeight: 800, fontSize: 13, lineHeight: '17px', minHeight: row ? undefined : 17 * lines, color: live ? 'var(--text-strong)' : 'var(--text-muted)' }}>{label}</span>
        <span style={{ fontSize: 11.5, lineHeight: '16px', minHeight: row ? undefined : 16 * lines, color: 'var(--text-muted)', overflowWrap: 'break-word', wordBreak: 'normal' }}>{queue.hint}</span>
      </span>
      {row && chevron}
    </>
  );
  // The amber bar is a border, not a box-shadow: an inline shadow would also
  // beat the focus ring (.racco-queue-tile:focus-visible), and a tile that
  // shows no focus cannot be used from the keyboard. The padding gives the
  // 3px back so the text does not move.
  const shell = {
    gridColumn: `span ${span}`,
    background: hover || open ? 'var(--ink-25)' : 'var(--surface)', border: 'none', textAlign: 'left',
    borderLeft: action ? '3px solid var(--amber-400)' : 'none',
    padding: action ? `${row ? 9 : 12}px 8px ${row ? 9 : 12}px 11px` : `${row ? 9 : 12}px 8px ${row ? 9 : 12}px 14px`,
    display: 'flex', flexDirection: row ? 'row' : 'column', alignItems: row ? 'center' : undefined, gap: row ? 14 : 7, minWidth: 0,
    fontFamily: 'var(--font-sans)', width: '100%',
  };
  if (!interactive) {
    return <div style={shell}>{body}</div>;
  }
  return (
    <button
      type="button" className="racco-queue-tile" id={`console-tile-${queue.key}`}
      onClick={() => (expandable ? onToggle() : navigate(queue.link))}
      onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}
      aria-expanded={expandable ? open : undefined}
      aria-controls={expandable ? panelId : undefined}
      aria-label={`${queue.count} ${label}. ${queue.hint}`}
      style={{ ...shell, cursor: 'pointer' }}
    >
      {body}
    </button>
  );
}

// The rows behind one tile, opened in place: directly under the row of tiles
// that holds it (two to a row on a narrow pane, so that is not always under the
// whole group), and so right after it in the tab order. Each row opens what it names; the
// queue's own link, where one screen handles the whole queue, sits beside the
// title. A row whose link is the queue's own (every access request opens the
// same list) has no button of its own: a button per row would promise to open
// that person and open the list.
function QueuePanel({ queue, id, onChanged }) {
  const navigate = useNavigate();
  const confirm = useConfirm();
  const toast = useToast();
  const [verifying, setVerifying] = useState(null);
  // The row's own id if the server sent one, else the one in its Open link.
  const userIdOf = (item) => item.user_id ?? item.id ?? /[?&]edit=(\d+)/.exec(item.link || '')?.[1];
  const verify = async (item) => {
    const userId = userIdOf(item);
    if (!userId || verifying) return;
    if (!(await confirm({
      description: `This verifies ${item.label}. Social workers can then send them cases.`,
      confirmLabel: 'Yes, verified',
    }))) return;
    setVerifying(userId);
    try {
      await verifyPsychologist(userId);
      toast.success('Psychologist verified.');
      await onChanged?.();
    } catch (err) {
      toast.error(firstError(err.response?.data, 'The psychologist could not be verified. Try again.'));
    } finally {
      setVerifying(null);
    }
  };
  const meta = QUEUES[queue.key];
  const title = meta.label[queue.count === 1 ? 0 : 1];
  // A grid item across every column: the grid's 1px gap is the rule above it.
  return (
    <div id={id} style={{ gridColumn: '1 / -1', background: 'var(--ink-25)', padding: '8px 14px 10px' }}>
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 10, marginBottom: 4 }}>
        <span style={{ fontWeight: 800, fontSize: 12.5, color: 'var(--text-strong)' }}>{title}</span>
        {queue.link && (
          <button type="button" onClick={() => navigate(queue.link)} style={linkBtn}>
            {meta.open || 'Open'}<Icon name="chevron-right" size={13} />
          </button>
        )}
      </div>
      <ul style={{ listStyle: 'none', margin: 0, padding: 0 }}>
        {queue.items.map((item, i) => (
          <li key={`${item.label}-${i}`} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '7px 0', borderTop: i ? '1px solid var(--divider-row)' : 'none' }}>
            <span style={{ flex: 1, minWidth: 0 }}>
              <span style={{ display: 'block', fontWeight: 700, fontSize: 12.5, lineHeight: 1.35, color: 'var(--text-strong)', overflowWrap: 'anywhere' }}>{item.label}</span>
              {item.sub && <span style={{ display: 'block', fontSize: 11.5, lineHeight: 1.4, color: 'var(--text-muted)' }}>{item.sub}</span>}
            </span>
            {item.link && item.link !== queue.link && (
              // The sub-line is in the name because two rows can share a label
              // (the same address locked out twice), and "Open <address>" twice
              // over cannot be told apart by a screen reader.
              <button type="button" onClick={() => navigate(item.link)} aria-label={item.sub ? `Open ${item.label}, ${item.sub}` : `Open ${item.label}`} style={{ ...linkBtn, flex: 'none' }}>
                Open<Icon name="chevron-right" size={13} />
              </button>
            )}
            {queue.key === 'psychologists_to_verify' && (
              <button type="button" onClick={() => verify(item)}
                      aria-disabled={verifying === userIdOf(item)}
                      aria-label={`Verified: ${item.label}`}
                      style={{ ...linkBtn, flex: 'none', opacity: verifying === userIdOf(item) ? 0.5 : 1 }}>
                <Icon name="badge-check" size={13} />Verified
              </button>
            )}
          </li>
        ))}
      </ul>
      {queue.count > queue.items.length && (
        <div style={{ borderTop: '1px solid var(--divider-row)', paddingTop: 7, fontSize: 11.5, color: 'var(--text-muted)' }}>
          Showing the first {queue.items.length} of {queue.count}.
        </div>
      )}
    </div>
  );
}

/* The queues at zero, under `foldClear` (both desks): a line of names instead of a tile each.
 * What the good case is stays with the name, as a title and for a screen reader. */
function ClearLine({ queues }) {
  return (
    <p className="dash-clear">
      <Icon name="check-circle" size={14} style={{ flex: 'none', marginTop: 2, color: 'var(--success-700)' }} />
      <span>
        Nothing waiting:{' '}
        {queues.map((q, i) => (
          <Fragment key={q.key}>
            <span title={q.hint}>{QUEUES[q.key].label[1]}<span className="racco-sr-only">: {q.hint}</span></span>
            {i < queues.length - 1 && ', '}
          </Fragment>
        ))}
      </span>
    </p>
  );
}

function TileSkeletons({ groups, cols, slim }) {
  return (
    <div aria-hidden="true">
      {groups.map((g, gi) => (
        <div key={g.key} style={{ borderTop: gi ? '1px solid var(--divider)' : 'none' }}>
          <QueueLabel meta="">{g.label}</QueueLabel>
          {/* `slim`: one row and the clear line, so the page moves little when the answer lands. */}
          {slim ? (
            <div style={{ borderTop: '1px solid var(--divider)' }}>
              <div style={{ padding: '10px 14px', display: 'flex', alignItems: 'center', gap: 14 }}>
                <Skeleton width={30} height={30} radius="var(--radius-control)" />
                <Skeleton width="45%" height={26} />
              </div>
              <div style={{ padding: '9px 14px', borderTop: '1px solid var(--divider)' }}><Skeleton width="70%" height={13} /></div>
            </div>
          ) : (
          <div className="racco-tiles" style={{ display: 'grid', gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`, gap: 1, background: 'var(--divider)', borderTop: '1px solid var(--divider)' }}>
            {[0, 1, 2, 3].map((i) => (
              <div key={i} style={{ background: 'var(--surface)', padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: 9 }}>
                <span style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                  <Skeleton width={30} height={30} radius="var(--radius-control)" />
                  <Skeleton width={28} height={26} />
                </span>
                <Skeleton width="70%" height={13} />
                <Skeleton width="90%" height={11} />
              </div>
            ))}
          </div>
          )}
        </div>
      ))}
    </div>
  );
}

// A refusal (403) is an answer, not a fault: asking again gets the same one, so
// the message stands alone. Any other failure may pass, so it offers a retry.
export function ConsoleError({ message, onRetry, busy, canRetry }) {
  return (
    <div role="alert" style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap', padding: '14px' }}>
      <Icon name="alert-triangle" size={17} style={{ color: 'var(--red-700)' }} />
      <span style={{ flex: 1, minWidth: 180, fontSize: 13, lineHeight: 1.5, color: 'var(--text-body)' }}>{message}</span>
      {canRetry && (
        <Button
          size="sm" variant="secondary" onClick={busy ? undefined : onRetry} aria-disabled={busy || undefined}
          style={busy ? { cursor: 'default', opacity: 0.6 } : undefined}
          iconLeft={<Icon name="refresh-cw" size={14} style={busy ? { animation: 'racco-spin 0.8s linear infinite' } : undefined} />}
        >
          Try again
        </Button>
      )}
    </div>
  );
}

export function NeedsYouNow({ needs, groups, footer, loadingText, error, canRetry, busy, onRetry, onChanged, cols, tight, foldClear }) {
  const [openKey, setOpenKey] = useState(null);
  // The list that is open is forgotten once its queue has nothing to show (it
  // emptied, or a refresh cut its rows). Left remembered, it hides while the
  // queue is empty and then opens by itself the next time the queue fills.
  useEffect(() => {
    if (!openKey || !needs) return;
    const queue = needs.find((q) => q.key === openKey);
    if (!queue || queue.count === 0 || queue.items.length === 0) setOpenKey(null);
  }, [needs, openKey]);
  // /?queue=<key> opens that tile's rows and puts the focus on it.
  const [params, setParams] = useSearchParams();
  const wanted = params.get('queue');
  // The RACC Officer's desk sits under the day's figures: scrolled before they
  // are in, the tile is pushed off screen again.
  const { loading: dayLoading } = useCensus();
  const ready = !!needs && !dayLoading;
  useEffect(() => {
    // A failed read has no tile to open; the link is still used up.
    if (!wanted || !(ready || error)) return;
    const queue = needs?.find((q) => q.key === wanted);
    if (queue && queue.count > 0) {
      if (queue.items.length > 0) setOpenKey(wanted);
      requestAnimationFrame(() => {
        const tile = document.getElementById(`console-tile-${wanted}`);
        tile?.scrollIntoView({ block: 'center' });
        tile?.focus({ preventScroll: true });
      });
    }
    const next = new URLSearchParams(params);
    next.delete('queue');
    setParams(next, { replace: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [wanted, ready, error]);
  // Escape closes the list that is open and puts the focus back on its tile.
  const closeOnEscape = (e) => {
    if (e.key !== 'Escape' || !openKey) return;
    e.preventDefault();
    const tile = document.getElementById(`console-tile-${openKey}`);
    setOpenKey(null);
    tile?.focus();
  };
  const all = needs || [];
  const waiting = all.reduce((sum, q) => sum + q.count, 0);
  const queues = all.filter((q) => q.count > 0).length;
  const meta = !needs ? '' : waiting === 0 ? 'All clear' : `${waiting} ${plural(waiting, 'item', 'items')} in ${queues} ${plural(queues, 'queue', 'queues')}`;

  return (
    <div className="racco-glass" style={cardStyle}>
      <CardHead icon="bell-ring" tone="warning" title="Needs you now" meta={meta} />
      {needs ? groups.map((g, gi) => {
        const queuesHere = g.keys.map((k) => all.find((q) => q.key === k)).filter(Boolean);
        const items = queuesHere.reduce((sum, q) => sum + q.count, 0);
        const opened = queuesHere.find((q) => q.key === openKey && q.count > 0 && q.items.length > 0);
        // The panel goes in after the last tile of the row the opened tile is in.
        // Rows are filled, never left with a grey gap: a lone last tile takes
        // one from the row before it, and each row shares the width.
        const tiles = foldClear ? queuesHere.filter((q) => q.count > 0) : queuesHere;
        const clear = foldClear ? queuesHere.filter((q) => q.count === 0) : [];
        const sizes = rowSizes(tiles.length, cols);
        const rowOf = sizes.flatMap((size, r) => Array(size).fill(r));
        const openedRow = opened ? rowOf[tiles.indexOf(opened)] : -1;
        return (
          <div key={g.key} onKeyDown={closeOnEscape} style={{ borderTop: gi ? '1px solid var(--divider)' : 'none' }}>
            <QueueLabel meta={`${items} ${plural(items, 'item', 'items')}`}>{g.label}</QueueLabel>
            {tiles.length > 0 && <div className="racco-tiles" style={{ display: 'grid', gridTemplateColumns: 'repeat(12, minmax(0, 1fr))', gap: 1, background: 'var(--divider)', borderTop: '1px solid var(--divider)' }}>
              {tiles.flatMap((q, i) => {
                const tile = (
                  <Tile
                    key={q.key} queue={q} urgent={g.urgent || !!g.amber?.includes(q.key)} tight={tight}
                    open={opened?.key === q.key} panelId={`console-queue-${q.key}`}
                    onToggle={() => setOpenKey((k) => (k === q.key ? null : q.key))}
                    span={12 / sizes[rowOf[i]]}
                    row={!!foldClear && (sizes[rowOf[i]] === 1 || (sizes[rowOf[i]] === 2 && cols >= 4))}
                  />
                );
                const endsOpenedRow = opened && rowOf[i] === openedRow && rowOf[i + 1] !== openedRow;
                return endsOpenedRow
                  ? [tile, <QueuePanel key={`panel-${opened.key}`} queue={opened} id={`console-queue-${opened.key}`} onChanged={onChanged} />]
                  : [tile];
              })}
            </div>}
            {clear.length > 0 && <ClearLine queues={clear} />}
          </div>
        );
      }) : error ? (
        <ConsoleError message={error} onRetry={onRetry} busy={busy} canRetry={canRetry} />
      ) : (
        <>
          <TileSkeletons groups={groups} cols={cols} slim={foldClear} />
          <span role="status" style={{ position: 'absolute', width: 1, height: 1, overflow: 'hidden', clip: 'rect(0 0 0 0)' }}>{loadingText}</span>
        </>
      )}
      {/* The actions sit directly under the queues they act on, as the card's
          footer band (ConsoleActions.jsx for the ISA, DeskActions in CaseworkDesk.jsx for the
          casework desk). Not while the first answer is awaited: the placeholder
          tiles are shorter than the real ones, so the band would slide tens of
          pixels down under the pointer as they arrived, and a press aimed at one
          button would land on another thing. It is drawn once there are tiles,
          and when the load failed - that is exactly when "Add user" and
          "Settings" are still wanted. */}
      {(needs || error) && footer}
    </div>
  );
}


/* ----------------------------- 4a. workload ----------------------------- */

export const AMBER_FROM = 5; // the rail's rule for a psychologist: amber from 5 children

// Fill colours: a solid for children held, the same hue paler for requests
// still waiting on an answer. Amber when the caseload reaches AMBER_FROM.
export const FILL = {
  blue: ['var(--blue-600)', 'var(--blue-200)'],
  amber: ['var(--amber-500)', 'var(--amber-200)'],
};

// `suffix` follows the name and is never cut: when a long name has to be
// shortened it is the name that gives way, not "(inactive)".
export function LoadRow({ label, suffix, value, parts, scale, track, note }) {
  const total = parts.reduce((sum, x) => sum + x.n, 0);
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }} title={note}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, fontFamily: 'var(--font-sans)', fontWeight: 600, fontSize: 12.5, color: 'var(--text-body)' }}>
        <span style={{ minWidth: 0, display: 'flex', alignItems: 'baseline', whiteSpace: 'nowrap' }}>
          <span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}>{label}</span>
          {suffix ? <span style={{ flex: 'none' }}>{suffix}</span> : null}
        </span>
        <span className="racco-mono" style={{ color: 'var(--text-strong)', flex: 'none' }}>{value}</span>
      </div>
      <div role="img" aria-label={note} style={{ height: 6, borderRadius: 'var(--radius-pill)', background: track || 'var(--divider)', overflow: 'hidden' }}>
        <div style={{ display: 'flex', height: '100%', width: `${Math.min(100, (total / scale) * 100)}%`, borderRadius: 'var(--radius-pill)', overflow: 'hidden' }}>
          {parts.map((x, i) => x.n > 0 && <div key={i} style={{ flex: `${x.n} 0 0`, background: x.color }} />)}
        </div>
      </div>
    </div>
  );
}

export function KeyItem({ swatch, children }) {
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
      <span aria-hidden="true" style={{ width: 14, height: 6, borderRadius: 3, background: swatch, flex: 'none' }} />
      {children}
    </span>
  );
}

export function Strip({ icon, tone, children }) {
  const warn = tone === 'warning';
  return (
    <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start', padding: '9px 14px', background: warn ? 'var(--warning-50)' : 'var(--ink-25)', borderTop: `1px solid ${warn ? 'var(--warning-100)' : 'var(--divider)'}` }}>
      <Icon name={icon} size={15} style={{ color: warn ? 'var(--warning-600)' : 'var(--text-faint)', marginTop: 1, flex: 'none' }} />
      <span style={{ fontSize: 12, lineHeight: 1.5, color: 'var(--text-body)' }}>{children}</span>
    </div>
  );
}

const joinNames = (names) => (names.length <= 1 ? names.join('') : `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`);

function leaveRange(start, end) {
  return start === end ? monthDay(start) : `${monthDay(start)}–${monthDay(end)}`;
}

// `plain`: inside another card (the console's tabs), so it draws no panel of its own.
export function Workload({ workload, noSocialWorker, twoCols, plain }) {
  const noHours = new Set(workload.no_availability.map((p) => p.id));
  const held = workload.psychologists.reduce((sum, p) => sum + p.active, 0) + workload.unassigned;
  const biggest = Math.max(0, ...workload.psychologists.map((p) => p.active + p.pending), ...workload.social_workers.map((s) => s.active), workload.unassigned, noSocialWorker);
  // One scale for BOTH columns, so a bar of 9 and a bar of 17 are drawn at
  // their real proportion.
  const scale = Math.max(20, biggest);
  const leave = workload.on_leave;
  return (
    <div className={plain ? undefined : 'racco-glass'} style={{ ...(plain ? null : cardStyle), display: 'flex', flexDirection: 'column' }}>
      <CardHead icon="gauge" tone="brand" title="Workload" meta={`${held} ${plural(held, 'child', 'children')} in care`} />
      <div style={{ flex: 1, padding: '12px 14px', display: 'grid', gridTemplateColumns: twoCols ? 'minmax(0, 1fr) minmax(0, 1fr)' : 'minmax(0, 1fr)', gap: twoCols ? 18 : 16, alignContent: 'start' }}>
        <div>
          <SubHead>Psychologists</SubHead>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 9, minWidth: 0 }}>
            {workload.psychologists.length === 0 && <Quiet>No active psychologists.</Quiet>}
            {workload.psychologists.map((p) => {
              const [solid, pale] = FILL[p.active >= AMBER_FROM || p.inactive_account ? 'amber' : 'blue'];
              return (
                <LoadRow
                  key={p.id}
                  label={p.name}
                  suffix={p.inactive_account ? '\u00a0(inactive)' : noHours.has(p.id)
                    ? <Icon name="calendar-x" size={12} style={{ color: 'var(--warning-700)', marginLeft: 5, verticalAlign: '-1px' }} />
                    : null}
                  value={p.pending ? <>{p.active}<span style={{ color: 'var(--text-muted)' }}> +{p.pending}</span></> : p.active}
                  parts={[{ n: p.active, color: solid }, { n: p.pending, color: pale }]}
                  track={p.inactive_account ? 'var(--amber-100)' : undefined}
                  scale={scale}
                  note={p.inactive_account
                    ? `${p.name}: ${p.active} ${plural(p.active, 'child', 'children')} with no active holder`
                    : `${p.name}: ${p.active} ${plural(p.active, 'child', 'children')}${p.pending ? `, ${p.pending} ${plural(p.pending, 'request', 'requests')} waiting for an answer` : ''}${noHours.has(p.id) ? ', no availability posted' : ''}`}
                />
              );
            })}
            {workload.unassigned > 0 && (
              <LoadRow
                label="No psychologist yet" value={workload.unassigned} scale={scale}
                parts={[{ n: workload.unassigned, color: FILL.amber[0] }]} track="var(--amber-100)"
                note={`${workload.unassigned} active ${plural(workload.unassigned, 'child', 'children')} with no psychologist`}
              />
            )}
          </div>
        </div>
        <div>
          <SubHead>Social workers</SubHead>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 9, minWidth: 0 }}>
            {workload.social_workers.length === 0 && noSocialWorker === 0 && <Quiet>No social workers.</Quiet>}
            {workload.social_workers.map((s) => {
              // The desk's rows say `may_hold`: an active account that is no
              // longer a social worker still holds what it held, and the desk is
              // where it is moved. The console's rows carry no such field.
              const notWorker = !s.inactive_account && s.may_hold === false;
              const stranded = s.inactive_account || notWorker;
              return (
                <LoadRow
                  key={s.id} label={s.name} suffix={s.inactive_account ? '\u00a0(inactive)' : notWorker ? '\u00a0(not a social worker)' : null} value={s.active} scale={scale}
                  parts={[{ n: s.active, color: stranded ? FILL.amber[0] : FILL.blue[0] }]}
                  track={stranded ? 'var(--amber-100)' : undefined}
                  note={stranded ? `${s.name}: ${s.active} ${plural(s.active, 'child', 'children')} with no active holder` : `${s.name}: ${s.active} ${plural(s.active, 'child', 'children')}`}
                />
              );
            })}
            {noSocialWorker > 0 && (
              <LoadRow
                label="No social worker yet" value={noSocialWorker} scale={scale}
                parts={[{ n: noSocialWorker, color: FILL.amber[0] }]} track="var(--amber-100)"
                note={`${noSocialWorker} active ${plural(noSocialWorker, 'child', 'children')} with no social worker`}
              />
            )}
          </div>
        </div>
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 14px', padding: '8px 14px', borderTop: '1px solid var(--divider)', background: 'var(--ink-25)', fontSize: 11.5, lineHeight: 1.4, fontWeight: 600, color: 'var(--text-muted)' }}>
        <KeyItem swatch={FILL.blue[0]}>Children held</KeyItem>
        <KeyItem swatch={FILL.blue[1]}>Asked, not yet answered</KeyItem>
        <KeyItem swatch={FILL.amber[0]}>{AMBER_FROM}+ children or no holder</KeyItem>
      </div>
      {workload.no_availability.length > 0 && (
        <Strip icon="alert-triangle" tone="warning">
          <b style={{ fontWeight: 800 }}>{workload.no_availability.length} {plural(workload.no_availability.length, 'psychologist has', 'psychologists have')} no availability left</b>
          {' '}&mdash; can&rsquo;t be booked ({joinNames(workload.no_availability.map((p) => p.name))}).
        </Strip>
      )}
      {leave.length > 0 && (
        <Strip icon="calendar-off">
          On leave in the next 7 days:{' '}
          {leave.map((l, i) => (
            <Fragment key={`${l.id}-${l.start}`}>
              {i > 0 && ', '}
              <b style={{ fontWeight: 800 }}>{l.name}</b> ({leaveRange(l.start, l.end)})
            </Fragment>
          ))}.
        </Strip>
      )}
      {workload.no_availability.length === 0 && leave.length === 0 && (
        <Strip icon="check-circle">Every psychologist has availability posted, and nobody is on leave in the next 7 days.</Strip>
      )}
    </div>
  );
}

/* ------------------------------- the tabs ------------------------------- */

// What the Workload card already warns about: nobody to hold a child, or no
// hours. The desk's rows say `may_hold`; the console's carry no such field.
export function workloadBadge(workload, noSocialWorker) {
  const unheld = workload.unassigned + noSocialWorker
    + [...workload.psychologists, ...workload.social_workers]
      .filter((p) => p.inactive_account || p.may_hold === false)
      .reduce((sum, p) => sum + p.active, 0);
  const noHours = workload.no_availability.length;
  return unheld || noHours ? [
    <Icon key="w" name="alert-triangle" size={12} />,
    // No figure for children: one with neither worker would count twice.
    [unheld && 'children with no holder',
      noHours && `${noHours} with no availability`].filter(Boolean).join(', '),
  ] : null;
}

/* Several cards as one, a tab each. Every panel stays mounted (`hidden`), so
 * what was done inside one survives a switch. `tabs` is [[key, label]];
 * `badges[key]` is [what is drawn, what a screen reader is told after it, red
 * or amber]; `prefix` makes the ids; `buttons` is a ref for a caller that
 * moves the focus itself. */
export function DeskTabs({ tabs, prefix, label, tab, onTab, panels, badges = {}, minHeight, cardRef, buttons, above }) {
  const own = useRef({});
  const refs = buttons || own;
  const onKeyDown = (e) => {
    const at = tabs.findIndex(([k]) => k === tab);
    const to = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: tabs.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    const [key] = tabs[(to + tabs.length) % tabs.length];
    onTab(key);
    refs.current[key]?.focus();
  };
  return (
    <div ref={cardRef} className="racco-glass" style={cardStyle}>
      {above}
      <div className="dash-tabs" role="tablist" aria-label={label} onKeyDown={onKeyDown}>
        {tabs.map(([key, name]) => (
          <button
            key={key} type="button" role="tab" id={`${prefix}-tab-${key}`} aria-controls={`${prefix}-panel-${key}`}
            aria-selected={tab === key} tabIndex={tab === key ? 0 : -1}
            ref={(el) => { refs.current[key] = el; }}
            className="racco-btn dash-tab dash-inset" onClick={() => onTab(key)}
          >
            {name}
            {badges[key] && (
              <span className={`dash-badge${badges[key][2] ? ' is-danger' : ''}`}>
                <span aria-hidden="true" style={{ display: 'inline-flex' }}>{badges[key][0]}</span>
                <span className="racco-sr-only">{typeof badges[key][0] === 'number' ? `${badges[key][0]} ` : ''}{badges[key][1]}</span>
              </span>
            )}
          </button>
        ))}
      </div>
      {tabs.map(([key]) => (
        <div
          key={key} role="tabpanel" id={`${prefix}-panel-${key}`} aria-labelledby={`${prefix}-tab-${key}`}
          hidden={tab !== key} tabIndex={0} className="dash-inset"
          style={minHeight ? { minHeight } : undefined}
        >
          {panels[key]}
        </div>
      ))}
    </div>
  );
}

/* ------------------------------- loading ------------------------------- */

// What the card under "Needs you now" will be, so the page below it (the
// figures, the team, the care gaps) does not start out at the top of the screen
// and then jump down when the answer lands. The height is what the card
// measures with a normal day's data, not a promise.
export function CardSkeleton({ rows, minHeight }) {
  return (
    <div className="racco-glass" style={{ ...cardStyle, minHeight }}>
      <div style={{ padding: '12px 14px', display: 'flex', alignItems: 'center', gap: 10, borderBottom: '1px solid var(--divider)' }}>
        <Skeleton width={30} height={30} radius="var(--radius-control)" />
        <Skeleton width={130} height={14} />
      </div>
      <div style={{ padding: '14px', display: 'flex', flexDirection: 'column', gap: 18 }}>
        {Array.from({ length: rows }, (_, i) => (
          <div key={i} style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
            <Skeleton width={`${34 + ((i * 11) % 26)}%`} height={12} />
            <Skeleton width={`${62 + ((i * 7) % 30)}%`} height={11} />
          </div>
        ))}
      </div>
    </div>
  );
}
