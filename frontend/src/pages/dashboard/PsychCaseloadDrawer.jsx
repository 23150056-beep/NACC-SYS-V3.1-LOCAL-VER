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

/* Move a psychologist's children: ask another psychologist to take all of one
 * psychologist's active children in one step (POST
 * /api/children/reassign-psychologist/, children/caseload.py). It only ASKS:
 * each child joins the new psychologist's records when they accept it. Used by
 * the ISA's console footer (ConsoleActions.jsx) and the RACC Officer's casework
 * desk (CaseworkDesk.jsx), as the transfer drawer is.
 */

const plural = (n, one, many) => (n === 1 ? one : many);
const num = (n) => n.toLocaleString('en-US');

// A case number is drawn on one line, as the transfer drawer does.
function KeepRefs({ children: text }) {
  return String(text).split(/(\bC-\d+\b)/).map((part, i) => (
    i % 2 ? <span key={i} style={{ whiteSpace: 'nowrap' }}>{part}</span> : part
  ));
}

// The most one request takes (children/transfer.py MAX_RECORDS).
const MAX_CHILDREN = 1000;
const firstBatch = (rows) => rows.slice(0, MAX_CHILDREN);

export function PsychCaseloadDrawer({ onClose, onAsked, initialFrom }) {
  const confirm = useConfirm();
  const { refresh: refreshChildren } = useChildren();
  const [once] = useSingleFlight();
  const [saving, setSaving] = useState(false);
  // null while loading; { offerable, children } once both lists are in.
  const [lists, setLists] = useState(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [ticked, setTicked] = useState(() => new Set());
  const [carry, setCarry] = useState(true);
  const [problem, setProblem] = useState('');
  const allBox = useRef(null);
  const alertBox = useRef(null);

  // Read each time the drawer opens, so a child or an account that changed
  // since the page loaded is not offered. The counts are counted from the very
  // list the checklist shows.
  const fetchLists = useCallback(async () => {
    const [offerable, children] = await Promise.all([
      api.get('/psychologists/'),
      api.get('/children/'),
    ]);
    return { offerable: offerable.data, children: children.data };
  }, []);
  const load = useCallback(() => {
    setLists(null);
    setLoadFailed(false);
    fetchLists().then(setLists).catch(() => setLoadFailed(true));
  }, [fetchLists]);
  useEffect(() => { load(); }, [load]);

  // Active children by the psychologist who holds them.
  const byHolder = useMemo(() => {
    const map = new Map();
    for (const c of lists?.children || []) {
      if (c.status !== 'active' || !c.psychologist) continue;
      if (!map.has(c.psychologist)) map.set(c.psychologist, { name: c.psychologist_name || 'Unnamed account', rows: [] });
      map.get(c.psychologist).rows.push(c);
    }
    for (const h of map.values()) h.rows.sort((a, b) => a.id - b.id);
    return map;
  }, [lists]);
  const offerableIds = useMemo(() => new Set((lists?.offerable || []).map((p) => p.id)), [lists]);
  // Anyone holding an active child may be moved FROM; one who cannot be asked
  // to take cases (deactivated, or not verified yet) comes first, since that is
  // the usual reason to be here.
  const holders = useMemo(
    () => [...byHolder.entries()]
      .map(([id, h]) => ({ id, name: h.name, rows: h.rows, available: offerableIds.has(id) }))
      .sort((a, b) => a.available - b.available || b.rows.length - a.rows.length || a.name.localeCompare(b.name)),
    [byHolder, offerableIds],
  );
  const receivers = useMemo(
    () => (lists?.offerable || []).filter((p) => String(p.id) !== from)
      .sort((a, b) => a.name.localeCompare(b.name)),
    [lists, from],
  );
  const fromHolder = holders.find((h) => String(h.id) === from);
  const toUser = (lists?.offerable || []).find((p) => String(p.id) === to);
  const records = fromHolder?.rows || [];
  const chosen = records.filter((c) => ticked.has(c.id));
  const all = records.length > 0 && chosen.length === Math.min(records.length, MAX_CHILDREN);
  const capped = records.length > MAX_CHILDREN;

  useEffect(() => {
    if (allBox.current) allBox.current.indeterminate = chosen.length > 0 && !all;
  }, [chosen.length, all]);

  // The refusal is drawn at the top of the scrolling box; bring it into view.
  useEffect(() => {
    if (problem) alertBox.current?.scrollIntoView({ block: 'nearest' });
  }, [problem]);

  const pickFrom = (value) => {
    setFrom(value);
    setProblem('');
    if (value === to) setTo('');
    setTicked(new Set(firstBatch(byHolder.get(Number(value))?.rows || []).map((c) => c.id)));
  };
  // A link may name whose children to move; picked once the lists are in.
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
    else if (next.size < MAX_CHILDREN) next.add(id);
    return next;
  });
  const toggleAll = () => setTicked(all ? new Set() : new Set(firstBatch(records).map((c) => c.id)));

  // After a refusal the lists are read again: what was ticked stays ticked where
  // the child is still the holder's, and the holder is dropped if none are left.
  const reload = async () => {
    try {
      const fresh = await fetchLists();
      setLists(fresh);
      const still = new Set();
      for (const c of fresh.children) {
        if (c.status === 'active' && String(c.psychologist) === from) still.add(c.id);
      }
      setTicked((now) => new Set([...now].filter((id) => still.has(id))));
      if (still.size === 0) { setFrom(''); setTo(''); }
      else if (!fresh.offerable.some((p) => String(p.id) === to)) setTo('');
    } catch {
      setLoadFailed(true);
    }
  };

  const ask = () => once(async () => {
    if (!fromHolder || !toUser || chosen.length === 0) return;
    const n = chosen.length;
    const ok = await confirm({
      title: `Ask ${toUser.name} to take ${num(n)} ${plural(n, 'child', 'children')}?`,
      description: `${toUser.name} will be asked about ${plural(n, 'this child', 'each of these children')} and must accept ${plural(n, 'it', 'each one')}. Until then ${plural(n, 'the child stays', 'they stay')} with ${fromHolder.name}.`,
      confirmLabel: 'Yes, ask',
    });
    if (!ok) return;
    setProblem('');
    setSaving(true);
    let done;
    try {
      ({ data: done } = await api.post('/children/reassign-psychologist/', {
        from_psychologist: fromHolder.id,
        to_psychologist: toUser.id,
        children: chosen.map((c) => c.id),
        carry_history: carry,
      }));
    } catch (err) {
      if (err.response) {
        setProblem(firstError(err.response.data, 'The children could not be asked about. Nobody was asked.'));
      } else {
        setProblem('Could not reach the server, so it is not known whether the request went. The list has been read again - check it before trying once more.');
      }
      // A stale list (409), a psychologist who cannot be asked any more (400) or
      // a lost answer: what is on screen may be wrong, so it is read again.
      if (!err.response || err.response.status === 409 || err.response.status === 400) await reload();
      return;
    } finally {
      setSaving(false);
    }
    refreshChildren().catch(() => {});
    await onAsked(done, fromHolder.name);
  });

  const ready = !!fromHolder && !!toUser && chosen.length > 0;
  return (
    <Drawer
      open onClose={onClose} dismissible={!saving} width={500}
      title="Move a psychologist's children"
      subtitle="Ask another psychologist to take them"
      footer={<>
        <Button type="button" variant="ghost" onClick={saving ? undefined : onClose} aria-disabled={saving || undefined}>Cancel</Button>
        <Button
          type="button" variant="primary" style={{ flex: 1, ...(saving ? { cursor: 'default', opacity: 0.7 } : null) }}
          disabled={!ready} aria-disabled={saving || undefined} onClick={saving ? undefined : ask}
          iconLeft={<Icon name={saving ? 'refresh-cw' : 'arrow-right-left'} size={16} style={saving ? { animation: 'racco-spin 0.8s linear infinite' } : undefined} />}
        >
          {saving ? 'Asking…' : ready ? `Ask to take ${num(chosen.length)} ${plural(chosen.length, 'child', 'children')}` : 'Ask to take these children'}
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
            <span>The psychologists and their children could not be loaded. Nothing has been changed.</span>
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
          No psychologist has an active child, so there is nothing to move.
        </div>
      ) : (
        <>
          <div style={{ fontSize: 12.5, lineHeight: 1.55, color: 'var(--text-muted)' }}>
            This only asks. Each child joins the new psychologist&apos;s records when they accept it,
            and stays with the one who has them until then. Closed cases are not included.
          </div>
          <FormField label="From">
            <Select value={from} onChange={(e) => pickFrom(e.target.value)} disabled={saving}>
              <option value="">Choose a psychologist…</option>
              {holders.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}{!h.available ? ' (inactive)' : ''} — {num(h.rows.length)} {plural(h.rows.length, 'child', 'children')}
                </option>
              ))}
            </Select>
          </FormField>
          <FormField label="To" hint="Only active, verified psychologists can be asked.">
            <Select value={to} onChange={(e) => { setTo(e.target.value); setProblem(''); }} disabled={saving || !from}>
              <option value="">{from ? 'Choose a psychologist…' : 'Choose who they move from first'}</option>
              {receivers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </FormField>
          <div>
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: 9, fontWeight: 700, fontSize: 13, color: 'var(--text-strong)', cursor: saving ? 'default' : 'pointer' }}>
              <input type="checkbox" checked={carry} onChange={(e) => setCarry(e.target.checked)} disabled={saving} style={{ accentColor: 'var(--blue-600)', width: 15, height: 15 }} />
              Let the new psychologist see the earlier notes
            </label>
            <div style={{ marginTop: 4, marginLeft: 24, fontSize: 12, lineHeight: 1.5, color: 'var(--text-muted)' }}>
              Untick it and they start each child with a clean page.
            </div>
          </div>

          {fromHolder && (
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
                      <input type="checkbox" checked={ticked.has(c.id)} onChange={() => toggle(c.id)} disabled={saving || (!ticked.has(c.id) && chosen.length >= MAX_CHILDREN)} style={{ accentColor: 'var(--blue-600)', width: 15, height: 15 }} />
                      <span className="racco-mono" style={{ flex: 'none', fontWeight: 700, fontSize: 12, color: 'var(--text-muted)' }}>{caseRef(c.id)}</span>
                      <span style={{ flex: 1, minWidth: 0, fontWeight: 600, fontSize: 13, color: 'var(--text-strong)', overflowWrap: 'anywhere' }}>{c.fullname}</span>
                    </label>
                  </li>
                ))}
              </ul>
              {capped && (
                <div style={{ marginTop: 8, fontSize: 12, lineHeight: 1.5, color: 'var(--text-muted)' }}>
                  {fromHolder.name} has {num(records.length)} active children and one request takes at most {num(MAX_CHILDREN)}, so the first {num(MAX_CHILDREN)} are ticked. Ask about them, then open this again for the rest.
                </div>
              )}
            </div>
          )}
        </>
      )}
    </Drawer>
  );
}

/* What happens once the server has taken the request (the drawer's `onAsked`):
 * read the desk again and say what happened where it will be read. The caller
 * closes the drawer first. */
export function usePsychCaseloadDone(onChanged) {
  const notice = useNotice();
  const { refresh: refreshActivity } = useActivity();
  return async (done) => {
    onChanged();
    refreshActivity();
    const name = done.to.name;
    const waiting = done.already_waiting > 0
      ? ` ${num(done.already_waiting)} ${plural(done.already_waiting, 'was', 'were')} already waiting for ${name}'s answer.`
      : '';
    if (done.asked === 0) {
      await notice({
        title: 'Already asked',
        description: `${done.already_waiting === 1 ? 'The child was' : `All ${num(done.already_waiting)} children were`} already waiting for ${name}'s answer. Nothing new was sent.`,
        details: [['Asked', name], ['Already waiting', num(done.already_waiting)]],
      });
      return;
    }
    await notice({
      title: 'Request sent',
      description: `Asked ${name} to take ${num(done.asked)} ${plural(done.asked, 'child', 'children')}. Each one joins their records when they accept it.${waiting}`,
      details: [['Asked', name], ['Children asked', num(done.asked)], ...(done.already_waiting > 0 ? [['Already waiting', num(done.already_waiting)]] : [])],
    });
  };
}
