import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import api from '../api/client';
import { useAuth } from '../context/AuthContext';
import { useLayout } from '../context/LayoutContext';
import { useToast } from '../context/ToastContext';
import {
  Avatar, Button, EmptyState, Icon, iconBtn, Input, PAGE, PageHeader, Segmented, TD, TH, THEAD_ROW, TOOLBAR, TR,
} from '../ui';
import { paProgressDetail, paProgressLabel, paProgressTone, shortMoment } from '../utils/preAssessment';
import MonitoringSummary, { TILES, inTile, localDay } from './monitoring/MonitoringSummary';
import RemarkModal from './monitoring/RemarkModal';
import { saveChildList } from '../utils/childList';
import './monitoring.css';

/* One row per child, two lines at most; a narrow pane gets cards instead, so no
 * fact is lost, only moved. */

const SHORT_DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
/* "2026-12-18 9:00 AM" from the server: "Fri, Dec 18 · 9:00 AM". Always ahead, so
 * the year is said only for one far enough off to be misread. */
function nextSessionText(text) {
  const d = localDay(text);
  if (!d) return '';
  const day = `${SHORT_DAYS[d.getDay()]}, ${MONTHS[d.getMonth()]} ${d.getDate()}${d - new Date() > 180 * 864e5 ? `, ${d.getFullYear()}` : ''}`;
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
  const [failed, setFailed] = useState(false);
  const [q, setQ] = useState('');
  const [sortMode, setSortMode] = useState('recent');

  const [remarkFor, setRemarkFor] = useState(null);

  const asked = useRef(0); // only the newest request may write
  const load = useCallback(() => {
    const mine = ++asked.current;
    setFailed(false);
    return api.get('/reports/monitoring/')
      .then((r) => { if (mine === asked.current) { setRows(r.data); setLoaded(true); } })
      .catch(() => {
        if (mine !== asked.current) return;
        setFailed(true);
        toast.error('Could not load progress monitoring. Check your connection and refresh.');
      });
  }, [toast]);
  useEffect(() => { load(); }, [load]);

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
        ? String(b.last_updated || '').localeCompare(String(a.last_updated || ''))
        : 0) || (a.child_name || '').localeCompare(b.child_name || '', undefined, { sensitivity: 'base' }));
  }, [rows, wanted, tileKey, sortMode]);

  const open = (r) => {
    saveChildList(visible.map((x) => x.child_id));
    navigate(`/report/child/${r.child_id}`);
  };

  const subLine = (r) => [
    r.case_ref,
    r.case_type || null,
    !isPsych ? (r.psychologist_name || 'no psychologist') : null,
  ].filter(Boolean).join(' · ');

  const paBadge = (r) => (
    <span className="racco-mon-badge" data-tone={paProgressTone(r.pre_assessment_progress)}>{paProgressLabel(r.pre_assessment_progress)}</span>
  );
  const paEdited = (r) => {
    const p = r.pre_assessment_progress;
    const detail = paProgressDetail(p);
    const edited = p?.step_edited_at ? `edited ${shortMoment(p.step_edited_at)}` : '';
    return [detail, edited].filter(Boolean).join(' · ');
  };
  // Named, or "Not started" above "Standard Adjustment" reads as one fact.
  const paLine = (r) => [r.latest_classification && `Result: ${r.latest_classification}`, paEdited(r)].filter(Boolean).join(' · ');
  const updated = (r) => (r.last_updated ? `Updated ${shortMoment(r.last_updated)}` : '');

  const nameButton = (r) => (
    <button type="button" className="racco-mon-name" title={r.child_name}
      aria-label={`${r.child_name}, case ${r.case_ref}. Open progress report.`}
      onClick={(e) => { e.stopPropagation(); open(r); }}>{r.child_name}</button>
  );

  const remarkButton = (r, iconOnly) => {
    const label = `Add remark for ${r.child_name}`;
    const press = (e) => { e.stopPropagation(); setRemarkFor(r); };
    return iconOnly ? (
      <button type="button" className="racco-btn" style={iconBtn('var(--text-body)', 36)} title={label} aria-label={label} onClick={press}>
        <Icon name="file-pen" size={16} />
      </button>
    ) : (
      <Button variant="outline" size="sm" onClick={press} aria-label={label} className="racco-mon-add"
        iconLeft={<Icon name="file-pen" size={15} />}>Add remark</Button>
    );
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
          description={TILES.find((t) => t.key === tileKey)?.empty}
          action={<Button variant="secondary" size="sm" onClick={() => pickTile(null)}>Clear</Button>} />
      );
    }
    return <EmptyState icon={<Icon name="folder-search" size={24} />} title="No children to monitor" description="Children appear here once they are in your care." />;
  };

  const renderCard = (r) => (
    <li key={r.child_id} className="racco-mon-card" onClick={() => open(r)}>
      <div className="racco-mon-card-top">
        <Avatar name={r.child_name} size={34} />
        <div className="racco-mon-card-main">
          {nameButton(r)}
          <div className="racco-mon-sub">{subLine(r)}</div>
        </div>
        {isPsych && remarkButton(r, true)}
      </div>
      <div className="racco-mon-card-chips">
        {paBadge(r)}
        {paLine(r) && <span className="racco-mon-sub">{paLine(r)}</span>}
      </div>
      {r.latest_remark && <p className="racco-mon-clamp racco-mon-card-note" title={r.latest_remark}>{r.latest_remark}</p>}
      <div className="racco-mon-card-foot racco-mon-sub">
        <span>Next: <strong style={{ color: 'var(--text-strong)' }}>{r.next_session ? nextSessionText(r.next_session) : 'none booked'}</strong></span>
        {updated(r) && <span className="racco-mon-nowrap">{updated(r)}</span>}
      </div>
    </li>
  );

  const cards = layout.paneWidth < 760;
  const roomy = layout.paneWidth >= 1000;
  const TD15 = { ...TD, fontSize: 14, padding: '9px 12px', verticalAlign: 'middle' };
  const TH15 = { ...TH, fontSize: 12.5, padding: '10px 12px' };

  return (
    <div style={{ ...PAGE, position: 'relative' }}>
      <PageHeader title="Progress Monitoring" subtitle="One row per child · open a row for the full progress report" />

      <MonitoringSummary rows={rows} value={tileKey} onChange={pickTile} loading={!loaded} />

      <div className="racco-glass" style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', overflow: 'hidden' }}>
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
            options={[{ value: 'recent', label: 'Recently updated' }, { value: 'az', label: 'A–Z' }]}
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
          <div className="racco-mon-empty">{loaded ? emptyList() : failed ? (
            <EmptyState icon={<Icon name="alert-triangle" size={24} />} title="Could not load the children"
              description="Check your connection, then try again."
              action={<Button variant="secondary" size="sm" onClick={load}>Try again</Button>} />
          ) : <p className="racco-mon-sub" style={{ margin: 0, padding: 20 }}>Loading…</p>}</div>
        ) : cards ? (
          <ul className="racco-mon-cards" aria-label="Children">{visible.map(renderCard)}</ul>
        ) : (
          <table className="racco-mon-table">
            <colgroup>
              <col style={{ width: roomy ? '28%' : '29%' }} />
              <col style={{ width: roomy ? '21%' : '23%' }} />
              <col />
              <col style={{ width: roomy ? 195 : 180 }} />
              {isPsych && <col style={{ width: roomy ? 152 : 60 }} />}
            </colgroup>
            <thead>
              <tr style={THEAD_ROW}>
                <th scope="col" style={TH15}>Child</th>
                <th scope="col" style={TH15}>Pre-assessment</th>
                <th scope="col" style={TH15}>Latest remark</th>
                <th scope="col" style={TH15}>Next session</th>
                {isPsych && <th scope="col" style={TH15}><span className="racco-sr-only">Actions</span></th>}
              </tr>
            </thead>
            <tbody>
              {visible.map((r) => (
                <tr key={r.child_id} className="racco-mon-row" onClick={() => open(r)} style={{ ...TR, cursor: 'pointer' }}>
                  <td style={TD15}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                      {roomy && <Avatar name={r.child_name} size={34} />}
                      <div style={{ minWidth: 0 }}>
                        {nameButton(r)}
                        <div className="racco-mon-sub racco-mon-line" title={subLine(r)}>{subLine(r)}</div>
                      </div>
                    </div>
                  </td>
                  <td style={TD15}>
                    <div className="racco-mon-line">{paBadge(r)}</div>
                    {paLine(r) && <div className="racco-mon-sub racco-mon-line" title={paLine(r)}>{paLine(r)}</div>}
                  </td>
                  <td style={TD15}>
                    {r.latest_remark
                      ? <span className="racco-mon-clamp" title={r.latest_remark}>{r.latest_remark}</span>
                      : <span style={{ color: 'var(--text-faint)' }}>No remark yet</span>}
                  </td>
                  <td style={TD15}>
                    <div style={{ fontWeight: 600, color: r.next_session ? 'var(--text-strong)' : 'var(--text-faint)' }}>
                      {r.next_session ? nextSessionText(r.next_session) : 'None booked'}
                    </div>
                    {updated(r) && <div className="racco-mon-sub racco-mon-line">{updated(r)}</div>}
                  </td>
                  {isPsych && <td style={{ ...TD15, padding: '9px 10px', textAlign: 'right' }}>{remarkButton(r, !roomy)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        )}

        <div style={{ padding: '9px 12px', display: 'flex', alignItems: 'center', gap: 10, background: 'var(--ink-25)', borderTop: '1px solid var(--divider)' }}>
          <span style={{ fontWeight: 600, fontSize: 13, color: 'var(--text-muted)' }}>
            {loaded && <>Showing <strong style={{ color: 'var(--text-strong)' }}>{visible.length}</strong> of {rows.length} children</>}
          </span>
        </div>
      </div>
      {remarkFor && (
        <RemarkModal row={remarkFor} onClose={() => setRemarkFor(null)} onSaved={() => { setRemarkFor(null); load(); }} />
      )}
    </div>
  );
}
