import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import api from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useLayout } from '../context/LayoutContext';
import { useToast } from '../context/ToastContext';
import {
  Avatar, Button, EmptyState, Icon, Input, PAGE, PageHeader, Segmented, TD, TH, THEAD_ROW, TOOLBAR, TR,
} from '../ui';
import { paProgressDetail, paProgressLabel, paProgressTone, shortMoment } from '../utils/preAssessment';
import MonitoringSummary, { TILES, inTile, localDay } from './monitoring/MonitoringSummary';
import './monitoring.css';

/* One row per child. Four plain columns at a readable size; whatever a narrow
 * window cannot hold becomes a card, so no fact is lost, only moved. */

const SHORT_DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const plainDay = (d, now = new Date()) => `${MONTHS[d.getMonth()]} ${d.getDate()}${d.getFullYear() === now.getFullYear() ? '' : `, ${d.getFullYear()}`}`;

/* A date with no time ("2026-12-03"): "today", "yesterday" or "Dec 3". Built
 * from the local day, so a UTC reading cannot shift it. */
function dayWord(text, now = new Date()) {
  const d = localDay(text);
  if (!d) return '';
  const days = Math.round((new Date(now.getFullYear(), now.getMonth(), now.getDate()) - d) / 86400000);
  if (days === 0) return 'today';
  if (days === 1) return 'yesterday';
  return plainDay(d, now);
}

/* "2026-12-18 9:00 AM" from the server: "Fri, Dec 18 · 9:00 AM". */
function nextSessionText(text) {
  const d = localDay(text);
  if (!d) return '';
  const day = `${SHORT_DAYS[d.getDay()]}, ${plainDay(d)}`;
  const time = String(text).slice(10).trim();
  return time ? `${day} · ${time}` : day;
}

export default function Monitoring() {
  const navigate = useNavigate();
  const layout = useLayout();
  const toast = useToast();
  const { user } = useAuth();
  const isPsych = user?.role_name === 'Psychologist';
  const [searchParams, setSearchParams] = useSearchParams();
  const [rows, setRows] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [q, setQ] = useState('');
  const [sortMode, setSortMode] = useState('az');

  useEffect(() => {
    api.get('/reports/monitoring/').then((r) => setRows(r.data))
      .catch(() => toast.error('Could not load progress monitoring. Check your connection and refresh.'))
      .finally(() => setLoaded(true));
  }, [toast]);

  // A tile filter lives in the address as ?view=, so a link reproduces the view.
  const viewParam = searchParams.get('view');
  const tileKey = TILES.some((t) => t.key === viewParam && t.key !== 'all') ? viewParam : null;
  const tileLabel = TILES.find((t) => t.key === tileKey)?.label;
  const pickTile = (key) => {
    const next = new URLSearchParams(searchParams);
    if (key) next.set('view', key); else next.delete('view');
    setSearchParams(next, { replace: true });
  };

  const fold = (t) => String(t || '').normalize('NFC').toLowerCase().replace(/\s+/g, ' ').trim();
  const wanted = fold(q);
  const visible = useMemo(() => {
    const now = new Date();
    return rows
      .filter((r) => fold(r.child_name).includes(wanted) || fold(r.case_ref).includes(wanted))
      .filter((r) => !tileKey || inTile(tileKey, r, now))
      .sort((a, b) => (sortMode === 'recent'
        ? String(b.last_activity || '').localeCompare(String(a.last_activity || ''))
        : 0) || (a.child_name || '').localeCompare(b.child_name || '', undefined, { sensitivity: 'base' }));
  }, [rows, wanted, tileKey, sortMode]);

  const open = (r) => navigate(`/report/child/${r.child_id}`);

  const subLine = (r) => [
    r.case_ref,
    r.case_type || null,
    !isPsych ? (r.psychologist_name || 'no psychologist') : null,
    r.last_activity ? `updated ${dayWord(r.last_activity)}` : null,
  ].filter(Boolean).join(' · ');

  const classBadge = (r) => (r.latest_classification ? (
    <span className="racco-mon-badge" data-tone={(r.latest_classification || '').startsWith('Borderline') ? 'amber' : 'brand'}>
      {r.latest_classification}
    </span>
  ) : null);

  const paBadge = (r) => (
    <span className="racco-mon-badge" data-tone={paProgressTone(r.pre_assessment_progress)}>{paProgressLabel(r.pre_assessment_progress)}</span>
  );
  const paEdited = (r) => {
    const p = r.pre_assessment_progress;
    const detail = paProgressDetail(p);
    const edited = p?.step_edited_at ? `edited ${shortMoment(p.step_edited_at)}` : '';
    return [detail, edited].filter(Boolean).join(' · ');
  };

  const emptyList = () => {
    if (wanted) {
      return (
        <EmptyState icon={<Icon name="folder-search" size={24} />} title={`Nobody matches “${q.trim()}”`}
          description="Check the spelling, or try the case number, like C-0042."
          action={<Button variant="secondary" size="sm" onClick={() => setQ('')}>Clear search</Button>} />
      );
    }
    if (tileKey) {
      return (
        <EmptyState icon={<Icon name="folder-search" size={24} />} title={`Nobody is in “${tileLabel}”`}
          description="Everyone is accounted for in this group right now."
          action={<Button variant="secondary" size="sm" onClick={() => pickTile(null)}>Clear</Button>} />
      );
    }
    return <EmptyState icon={<Icon name="folder-search" size={24} />} title="No children to monitor" description="Children appear here once they are in your care." />;
  };

  const renderCard = (r) => (
    <li key={r.child_id} className="racco-mon-card" onClick={() => open(r)}>
      <div className="racco-mon-card-top">
        <Avatar name={r.child_name} size={36} />
        <div className="racco-mon-card-main">
          <button type="button" className="racco-mon-name" aria-label={`${r.child_name}, case ${r.case_ref}. Open progress report.`}
            onClick={(e) => { e.stopPropagation(); open(r); }}>{r.child_name}</button>
          <div className="racco-mon-sub">{subLine(r)}</div>
        </div>
      </div>
      <div className="racco-mon-card-chips">
        {paBadge(r)}
        {classBadge(r)}
      </div>
      {paEdited(r) && <div className="racco-mon-sub" style={{ marginTop: 6 }}>Pre-assessment {paEdited(r)}</div>}
      {r.latest_remark && <p className="racco-mon-clamp racco-mon-card-note" title={r.latest_remark}>{r.latest_remark}</p>}
      <div className="racco-mon-sub" style={{ marginTop: 6 }}>
        Next session: <strong style={{ color: 'var(--text-strong)' }}>{r.next_session ? nextSessionText(r.next_session) : 'none booked'}</strong>
      </div>
    </li>
  );

  const phone = layout.width < 640;
  const TD15 = { ...TD, fontSize: 14, padding: '12px 14px', verticalAlign: 'top' };

  return (
    <div style={{ ...PAGE, position: 'relative' }}>
      <PageHeader title="Progress Monitoring" subtitle="One row per child · open a row for the full progress report" />

      <MonitoringSummary rows={rows} value={tileKey} onChange={pickTile} loading={!loaded} />

      <div style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', overflow: 'hidden' }}>
        <div className="racco-mon-toolbar" style={TOOLBAR}>
          <div className="racco-mon-search">
            <Input
              size="md" style={{ width: 320 }} fullWidth={false}
              placeholder="Search by name or case number" value={q} onChange={(e) => setQ(e.target.value)}
              leading={<Icon name="search" size={17} />} aria-label="Search children by name or case number"
              trailing={q ? (
                <button type="button" className="racco-mon-clear" aria-label="Clear search" onClick={() => setQ('')}
                  style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 24, height: 24, padding: 0, border: 'none', background: 'transparent', borderRadius: '50%', color: 'var(--text-muted)', cursor: 'pointer' }}>
                  <Icon name="x" size={15} />
                </button>
              ) : null}
            />
          </div>
          <span style={{ flex: 1 }} />
          <Segmented
            label="Sort"
            value={sortMode} onChange={setSortMode}
            options={[{ value: 'az', label: 'A–Z' }, { value: 'recent', label: 'Recently updated' }]}
          />
        </div>

        {tileKey && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '8px 14px', fontSize: 14, color: 'var(--text-body)', borderBottom: '1px solid var(--divider)' }}>
            <span>Showing: <strong style={{ color: 'var(--text-strong)' }}>{tileLabel}</strong></span>
            <button type="button" className="racco-mon-clear" onClick={() => pickTile(null)}
              style={{ border: 'none', background: 'none', padding: '2px 4px', color: 'var(--blue-700)', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 14, cursor: 'pointer' }}>Clear</button>
          </div>
        )}

        {visible.length === 0 ? (
          <div className="racco-mon-empty">{loaded ? emptyList() : null}</div>
        ) : phone ? (
          <ul className="racco-mon-cards" aria-label="Children">{visible.map(renderCard)}</ul>
        ) : (
          <div className="racco-scroll" style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontFamily: 'var(--font-sans)' }}>
              <thead>
                <tr style={THEAD_ROW}>
                  <th scope="col" style={{ ...TH, fontSize: 12.5, padding: '10px 14px' }}>Child</th>
                  <th scope="col" style={{ ...TH, fontSize: 12.5, padding: '10px 14px' }}>Pre-assessment</th>
                  <th scope="col" style={{ ...TH, fontSize: 12.5, padding: '10px 14px', minWidth: 220 }}>Latest remark</th>
                  <th scope="col" style={{ ...TH, fontSize: 12.5, padding: '10px 14px' }}>Next session</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((r) => (
                  <tr
                    key={r.child_id} className="racco-mon-row" onClick={() => open(r)}
                    style={{ ...TR, cursor: 'pointer', transition: 'background var(--dur-fast) var(--ease-out)' }}
                  >
                    <td style={{ ...TD15, minWidth: 260 }}>
                      <div style={{ display: 'flex', alignItems: 'flex-start', gap: 12 }}>
                        <Avatar name={r.child_name} size={36} />
                        <div style={{ minWidth: 0 }}>
                          <button type="button" className="racco-mon-name" aria-label={`${r.child_name}, case ${r.case_ref}. Open progress report.`}
                            onClick={(e) => { e.stopPropagation(); open(r); }}>{r.child_name}</button>
                          <div className="racco-mon-sub">{subLine(r)}</div>
                          {r.latest_classification && <div style={{ marginTop: 4 }}>{classBadge(r)}</div>}
                        </div>
                      </div>
                    </td>
                    <td style={TD15}>
                      {paBadge(r)}
                      {paEdited(r) && <div className="racco-mon-sub" style={{ marginTop: 4 }}>{paEdited(r)}</div>}
                    </td>
                    <td style={{ ...TD15, maxWidth: 340 }}>
                      {r.latest_remark
                        ? <span className="racco-mon-clamp" title={r.latest_remark}>{r.latest_remark}</span>
                        : <span style={{ color: 'var(--text-faint)' }}>No remark yet</span>}
                    </td>
                    <td style={{ ...TD15, whiteSpace: 'nowrap', fontWeight: 600, color: r.next_session ? 'var(--text-strong)' : 'var(--text-faint)' }}>
                      {r.next_session ? nextSessionText(r.next_session) : 'None booked'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div style={{ padding: '9px 12px', display: 'flex', alignItems: 'center', gap: 10, background: 'var(--ink-25)', borderTop: '1px solid var(--divider)' }}>
          <span style={{ fontWeight: 600, fontSize: 13, color: 'var(--text-muted)' }}>
            Showing <strong style={{ color: 'var(--text-strong)' }}>{visible.length}</strong> of {rows.length} children
          </span>
        </div>
      </div>
    </div>
  );
}
