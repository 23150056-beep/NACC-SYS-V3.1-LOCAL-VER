/* eslint-disable react-refresh/only-export-components -- the drawer and the hook that carries its success path live together on purpose */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import api from '../../api/client';
import { useActivity } from '../../context/ActivityContext';
import { useConfirm, useNotice } from '../../context/ConfirmContext';
import { useChildren } from '../../context/ChildrenContext';
import { Alert, Button, Drawer, FormField, Icon, Select, Skeleton } from '../../ui';
import { caseRef } from '../../utils/child';
import { firstError } from '../../utils/errors';
import { useSingleFlight } from '../../utils/singleFlight';

/* Transfer records: a social worker's active records to another, many at a
 * time (POST /api/children/transfer/, children/transfer.py). Used by the ISA's
 * console footer (ConsoleActions.jsx) and the RACC Officer's casework desk
 * (DeskActions in CaseworkDesk.jsx): one drawer, one success path, so the two cannot be told
 * different things. The drawer reads its own lists on open
 * (GET /social-workers/ and GET /children/, which both roles may read), so it
 * needs nothing from the console that opened it.
 */

const plural = (n, one, many) => (n === 1 ? one : many);
// Every count the drawer prints reads the same way (1,200, not 1200): the closed
// select, the checklist's header, the button and the dialogs said it two ways.
const num = (n) => n.toLocaleString('en-US');

// A case number is read out whole, and a line that runs out breaks it at its
// hyphen ("C-" at the end of one line, "0010" at the start of the next). Each one
// is drawn on a single line. Only what is shown is wrapped: the text, and what
// goes to the server, still say "C-0010" with an ordinary hyphen.
function KeepRefs({ children: text }) {
  return String(text).split(/(\bC-\d+\b)/).map((part, i) => (
    i % 2 ? <span key={i} style={{ whiteSpace: 'nowrap' }}>{part}</span> : part
  ));
}

// Case numbers a sentence names before it says "and 12 more".
const NAMED = 12;
// The most one move takes (children/transfer.py MAX_RECORDS): the server refuses
// more, so the checklist never offers it.
const MAX_RECORDS = 1000;
const firstBatch = (rows) => rows.slice(0, MAX_RECORDS);

export function TransferDrawer({ onClose, onMoved, initialFrom }) {
  const confirm = useConfirm();
  // The drawer reads its own list on purpose; this only tells the shared copy
  // that holders changed.
  const { refresh: refreshChildren } = useChildren();
  // `once` stops a second press from starting a second confirmation and a second
  // request; `saving` is only what the screen shows, and is true from the moment
  // the request goes out - not while the confirmation is up, when it would read
  // "Moving…" and lock every field before anybody had said yes.
  const [once] = useSingleFlight();
  const [saving, setSaving] = useState(false);
  // null while loading; { users, children } once both lists are in.
  const [lists, setLists] = useState(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [ticked, setTicked] = useState(() => new Set());
  const [problem, setProblem] = useState('');
  const allBox = useRef(null);
  const alertBox = useRef(null);

  // Both lists come from the same two requests the Users and Records screens
  // make, fetched each time the drawer opens so a record or an account that
  // changed since the console loaded is not offered. The counts beside each name
  // are counted from the very list the checklist shows, so they cannot disagree.
  const fetchLists = useCallback(async () => {
    const [users, children] = await Promise.all([
      // Who may hold a record, from the one list every screen reads
      // (GET /social-workers/, never the user directory: the RACC Officer
      // uses this drawer too and is not sent to IT's list).
      api.get('/social-workers/'),
      api.get('/children/'),
    ]);
    return { users: users.data, children: children.data };
  }, []);
  const load = useCallback(() => {
    setLists(null);
    setLoadFailed(false);
    fetchLists().then(setLists).catch(() => setLoadFailed(true));
  }, [fetchLists]);
  useEffect(() => { load(); }, [load]);

  const socialWorkers = useMemo(
    () => (lists?.users || []).filter((u) => u.may_hold),
    [lists],
  );
  // Active records by holder.
  const byHolder = useMemo(() => {
    const map = new Map();
    for (const c of lists?.children || []) {
      if (c.status !== 'active' || !c.social_worker) continue;
      if (!map.has(c.social_worker)) map.set(c.social_worker, []);
      map.get(c.social_worker).push(c);
    }
    for (const rows of map.values()) rows.sort((a, b) => a.id - b.id);
    return map;
  }, [lists]);
  // Who can be moved FROM: anybody holding an active record, whatever their role
  // or status - a social worker promoted or changed to another role still holds
  // what they held, and the server's Transfer accepts them. Only social workers
  // are ever offered in To. An account that can no longer sign in comes first,
  // since that is the usual reason to be here.
  const holderPool = useMemo(
    () => (lists?.users || []).filter((u) => u.may_hold || byHolder.has(u.id)),
    [lists, byHolder],
  );
  const holders = useMemo(
    () => holderPool.filter((u) => byHolder.has(u.id))
      .sort((a, b) => a.active - b.active
        || byHolder.get(b.id).length - byHolder.get(a.id).length
        || a.name.localeCompare(b.name)),
    [holderPool, byHolder],
  );
  const receivers = useMemo(
    () => socialWorkers.filter((u) => u.active && String(u.id) !== from)
      .sort((a, b) => a.name.localeCompare(b.name)),
    [socialWorkers, from],
  );
  const records = byHolder.get(Number(from)) || [];
  const fromUser = holderPool.find((u) => String(u.id) === from);
  const toUser = socialWorkers.find((u) => String(u.id) === to);
  const chosen = records.filter((c) => ticked.has(c.id));
  // "All" is everything one move can take: the whole list, or its first 1,000.
  const all = records.length > 0 && chosen.length === Math.min(records.length, MAX_RECORDS);
  const capped = records.length > MAX_RECORDS;

  useEffect(() => {
    if (allBox.current) allBox.current.indeterminate = chosen.length > 0 && !all;
  }, [chosen.length, all]);

  // The checklist can be long and scrolled, and the refusal is drawn at the top
  // of the same scrolling box, so it would be out of sight: a record that could
  // not be moved looked like nothing having happened. Bring it into view.
  useEffect(() => {
    if (problem) alertBox.current?.scrollIntoView({ block: 'nearest' });
  }, [problem]);

  const pickFrom = (value) => {
    setFrom(value);
    setProblem('');
    if (value === to) setTo('');
    setTicked(new Set(firstBatch(byHolder.get(Number(value)) || []).map((c) => c.id)));
  };
  // A link may name whose records to move; picked once the lists are in.
  const linked = useRef(initialFrom);
  useEffect(() => {
    if (!lists) return;
    if (holders.some((h) => String(h.id) === linked.current)) pickFrom(linked.current);
    linked.current = null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lists]);
  const toggle = (id) => setTicked((now) => {
    const next = new Set(now);
    if (next.has(id)) next.delete(id);
    else if (next.size < MAX_RECORDS) next.add(id);
    return next;
  });
  const toggleAll = () => setTicked(all ? new Set() : new Set(firstBatch(records).map((c) => c.id)));

  // After a refusal the list is read again: what was ticked stays ticked where
  // the record is still the holder's to move, and the holder is dropped if they
  // have nothing left.
  const reload = async () => {
    try {
      const fresh = await fetchLists();
      setLists(fresh);
      const still = new Set();
      for (const c of fresh.children) {
        if (c.status === 'active' && String(c.social_worker) === from) still.add(c.id);
      }
      setTicked((now) => new Set([...now].filter((id) => still.has(id))));
      if (still.size === 0) { setFrom(''); setTo(''); }
      // The one they were going to may have been deactivated in the meantime.
      else if (!fresh.users.some((u) => String(u.id) === to && u.may_hold)) setTo('');
    } catch {
      setLoadFailed(true);
    }
  };

  const move = () => once(async () => {
    if (!fromUser || !toUser || chosen.length === 0) return;
    const n = chosen.length;
    const ok = await confirm({
      title: `Move ${num(n)} ${plural(n, 'record', 'records')} from ${fromUser.name} to ${toUser.name}?`,
      description: 'Only who holds the records changes. Each keeps its psychologist and its appointments. The move is written to the audit trail.',
      confirmLabel: `Yes, move ${plural(n, 'it', 'them')}`,
    });
    if (!ok) return;
    setProblem('');
    setSaving(true);
    let done;
    try {
      ({ data: done } = await api.post('/children/transfer/', {
        from_social_worker: fromUser.id,
        to_social_worker: toUser.id,
        children: chosen.map((c) => c.id),
      }));
    } catch (err) {
      if (err.response) {
        setProblem(firstError(err.response.data, 'The records could not be moved. Nothing was changed.'));
      } else {
        setProblem('Could not reach the server, so it is not known whether the records moved. The list has been read again - check it before trying once more.');
      }
      // A stale list (409), an account that cannot take part any more (400: the
      // one they were going to was deactivated since the drawer opened) or a lost
      // answer: either way what is on screen may be wrong now, so it is fetched
      // again rather than trusted. Anything else - a 500, say - taught us nothing
      // about the lists.
      if (!err.response || err.response.status === 409 || err.response.status === 400) await reload();
      return;
    } finally {
      setSaving(false);
    }
    refreshChildren().catch(() => {});
    await onMoved(done, fromUser.name);
  });

  const ready = !!fromUser && !!toUser && chosen.length > 0;
  return (
    <Drawer
      open onClose={onClose} dismissible={!saving} width={500}
      title="Transfer records"
      subtitle="From one social worker to another"
      footer={<>
        <Button type="button" variant="ghost" onClick={saving ? undefined : onClose} aria-disabled={saving || undefined}>Cancel</Button>
        <Button
          type="button" variant="primary" style={{ flex: 1, ...(saving ? { cursor: 'default', opacity: 0.7 } : null) }}
          disabled={!ready} aria-disabled={saving || undefined} onClick={saving ? undefined : move}
          iconLeft={<Icon name={saving ? 'refresh-cw' : 'arrow-right-left'} size={16} style={saving ? { animation: 'racco-spin 0.8s linear infinite' } : undefined} />}
        >
          {saving ? 'Moving…' : chosen.length > 0 ? `Move ${num(chosen.length)} ${plural(chosen.length, 'record', 'records')}` : 'Move records'}
        </Button>
      </>}
    >
      {problem && (
        <div ref={alertBox}>
          <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}><span role="alert"><KeepRefs>{problem}</KeepRefs></span></Alert>
        </div>
      )}

      {loadFailed ? (
        <Alert tone="danger" icon={<Icon name="wifi-off" size={18} />}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10, alignItems: 'flex-start' }}>
            <span>The social workers and their records could not be loaded. Nothing has been changed.</span>
            <Button size="sm" variant="secondary" onClick={load} iconLeft={<Icon name="refresh-cw" size={15} />}>Try again</Button>
          </div>
        </Alert>
      ) : lists === null ? (
        <div aria-hidden="true" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <Skeleton width="30%" height={12} />
          <Skeleton width="100%" height={42} radius="var(--radius-md)" />
          <Skeleton width="30%" height={12} />
          <Skeleton width="100%" height={42} radius="var(--radius-md)" />
        </div>
      ) : holders.length === 0 ? (
        <div style={{ fontSize: 13, lineHeight: 1.55, color: 'var(--text-muted)' }}>
          No social worker holds an active record, so there is nothing to move.
        </div>
      ) : (
        <>
          <div style={{ fontSize: 12.5, lineHeight: 1.55, color: 'var(--text-muted)' }}>
            Only who holds a record changes. Its psychologist and appointments stay with it.
            Closed records are not moved.
          </div>
          <FormField label="From" hint={fromUser && !fromUser.active ? 'This account is deactivated, so nobody can open these records until they are moved.' : null}>
            <Select value={from} onChange={(e) => pickFrom(e.target.value)} disabled={saving}>
              <option value="">Choose a social worker…</option>
              {holders.map((u) => {
                const n = byHolder.get(u.id).length;
                // "active" is left out of the option: at 320px the closed select
                // is about 26 characters wide, and a longer line cut the count
                // itself. The note above says closed records are not moved, and
                // the checklist counts the same records.
                return (
                  <option key={u.id} value={u.id}>
                    {u.name}{!u.active ? ' (inactive)' : !u.may_hold ? ' (not a social worker)' : ''} — {num(n)} {plural(n, 'record', 'records')}
                  </option>
                );
              })}
            </Select>
          </FormField>
          <FormField label="To" hint="Only active social workers can take records.">
            <Select value={to} onChange={(e) => { setTo(e.target.value); setProblem(''); }} disabled={saving || !from}>
              <option value="">{from ? 'Choose a social worker…' : 'Choose who they move from first'}</option>
              {receivers.map((u) => <option key={u.id} value={u.id}>{u.name}</option>)}
            </Select>
          </FormField>

          {fromUser && (
            <div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 12px', background: 'var(--ink-25)', border: '1px solid var(--border)', borderRadius: 'var(--radius-md) var(--radius-md) 0 0' }}>
                <label style={{ display: 'inline-flex', alignItems: 'center', gap: 9, fontFamily: 'var(--font-sans)', fontWeight: 800, fontSize: 12.5, color: 'var(--text-strong)', cursor: 'pointer' }}>
                  <input ref={allBox} type="checkbox" checked={all} onChange={toggleAll} disabled={saving} style={{ accentColor: 'var(--blue-600)', width: 15, height: 15 }} />
                  Select all / none
                </label>
                <span style={{ flex: 1 }} />
                <span aria-live="polite" style={{ fontWeight: 600, fontSize: 11.5, color: 'var(--text-muted)' }}>
                  {num(chosen.length)} of {num(records.length)} selected
                </span>
              </div>
              <ul style={{ listStyle: 'none', margin: 0, padding: 0, border: '1px solid var(--border)', borderTop: 'none', borderRadius: '0 0 var(--radius-md) var(--radius-md)' }}>
                {records.map((c, i) => (
                  <li key={c.id} style={{ borderTop: i ? '1px solid var(--divider-row)' : 'none' }}>
                    <label style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 12px', cursor: saving ? 'default' : 'pointer' }}>
                      <input type="checkbox" checked={ticked.has(c.id)} onChange={() => toggle(c.id)} disabled={saving || (!ticked.has(c.id) && chosen.length >= MAX_RECORDS)} style={{ accentColor: 'var(--blue-600)', width: 15, height: 15 }} />
                      <span className="racco-mono" style={{ flex: 'none', fontWeight: 700, fontSize: 12, color: 'var(--text-muted)' }}>{caseRef(c.id)}</span>
                      <span style={{ flex: 1, minWidth: 0, fontWeight: 600, fontSize: 13, color: 'var(--text-strong)', overflowWrap: 'anywhere' }}>{c.fullname}</span>
                    </label>
                  </li>
                ))}
              </ul>
              {capped && (
                <div style={{ marginTop: 8, fontSize: 12, lineHeight: 1.5, color: 'var(--text-muted)' }}>
                  {fromUser.name} holds {num(records.length)} active records and one move takes at most {num(MAX_RECORDS)}, so the first {num(MAX_RECORDS)} are ticked. Move them, then open this again for the rest.
                </div>
              )}
            </div>
          )}
        </>
      )}
    </Drawer>
  );
}


/* What happens once the server has moved the records (the drawer's `onMoved`):
 * read the desk again (the archived-holder tile and the workload change), and
 * say what happened where it will be read. The caller closes the drawer first. */
export function useTransferDone(onChanged) {
  const notice = useNotice();
  const { refresh: refreshActivity } = useActivity();
  return async (done, fromName) => {
    onChanged();
    // The move is in the audit trail now; the bell and the rail read it from there.
    refreshActivity();
    const refs = done.children.map((c) => c.ref);
    const shown = refs.length > NAMED ? `${refs.slice(0, NAMED).join(', ')} and ${refs.length - NAMED} more` : refs.join(', ');
    // Each case number stays on one line (KeepRefs).
    const records = <KeepRefs>{shown}</KeepRefs>;
    await notice({
      title: 'Records moved',
      description: `${num(done.moved)} ${plural(done.moved, 'record', 'records')} moved from ${fromName} to ${done.to.name}. ${plural(done.moved, 'It is', 'They are')} in ${done.to.name}'s Records now, and keep${plural(done.moved, 's', '')} ${plural(done.moved, 'its', 'their')} psychologist and appointments.`,
      details: [['From', fromName], ['To', done.to.name], ['Records', records]],
    });
  };
}
