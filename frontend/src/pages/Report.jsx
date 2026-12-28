import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api from '../api/client';
import { caseRef } from '../utils/child';
import { shortDate } from '../utils/time';
import { useLayout } from '../context/LayoutContext';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';
import {
  Avatar, Button, EmptyState, Icon, iconBtn, IconChip, Input, Note, PAGE, PageHeader, TOOLBAR,
} from '../ui';
import { useOpenFromLink } from '../utils/links';
import ReportViewer from '../components/ReportViewer';
import { reportTypeLabel } from '../config/caseData';
import { KEEPS_RECORDS } from '../config/roles';
import ReportCheckNote from '../components/ReportCheckNote';
import ReportSeenBy from '../components/ReportSeenBy';
import UploadDrawer from '../components/UploadDrawer';
import CaseReferralList from '../components/CaseReferralList';
import { hasCheckNote } from '../utils/reportCheck';
import { loadAll } from '../utils/load';
import './report.css';

/* The three kinds of file this screen holds. The big tiles ARE the tab
 * switcher: each says in a plain sentence what is behind it. */
const KINDS = [
  { id: 'results', label: 'Results', hint: 'Scores and classifications a psychologist typed in' },
  { id: 'files', label: 'Reports', hint: 'Psychological reports uploaded as files' },
  { id: 'case-referrals', label: 'Referrals', hint: 'The official case referral filed at intake' },
];

function KindTiles({ active, onChange, counts }) {
  const refs = useRef({});
  const move = (e, i) => {
    const to = { ArrowRight: (i + 1) % KINDS.length, ArrowLeft: (i + KINDS.length - 1) % KINDS.length, Home: 0, End: KINDS.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    onChange(KINDS[to].id);
    refs.current[KINDS[to].id]?.focus();
  };
  return (
    <div role="tablist" aria-label="What to show" className="racco-rep-tiles racco-tiles racco-glass racco-no-print">
      {KINDS.map((k, i) => {
        const on = k.id === active;
        return (
          <button
            key={k.id} ref={(el) => { refs.current[k.id] = el; }} type="button" role="tab" id={`rep-tab-${k.id}`}
            aria-selected={on} aria-controls="rep-panel" tabIndex={on ? 0 : -1}
            className="racco-queue-tile racco-rep-tile" data-on={on}
            onClick={() => onChange(k.id)} onKeyDown={(e) => move(e, i)}
          >
            <span className="racco-rep-tile-n">{counts[k.id]}</span>
            <span className="racco-rep-tile-label">{k.label}</span>
            <span className="racco-rep-tile-hint">{k.hint}</span>
          </button>
        );
      })}
    </div>
  );
}
import { useChildren } from '../context/ChildrenContext';


// Files and referrals carry created_at only, so "newest" is newest filed.
const stamped = (e) => e.updated_at || e.created_at || e.date || '';
// A child is found by name or by case number, composed and case-folded.
const fold = (t) => String(t || '').normalize('NFC').toLowerCase().replace(/\s+/g, ' ').trim();
const newestFirst = (a, b) => stamped(b).localeCompare(stamped(a)) || b.id - a.id;

export default function Report() {
  const { user } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();
  const layout = useLayout();
  const phone = layout.width < 640;
  const role = user?.role_name || 'Staff';
  const isPsych = role === 'Psychologist';
  const isStaffOrAdmin = KEEPS_RECORDS.includes(role);
  const [tab, setTab] = useState('results');
  const [entries, setEntries] = useState([]);
  const [files, setFiles] = useState([]);
  const [viewing, setViewing] = useState(null); // the report being read on screen
  const [caseReferrals, setCaseReferrals] = useState([]);
  const { children: allChildren, revalidate: revalidateChildren } = useChildren();
  const children = useMemo(() => allChildren.filter((c) => c.status === 'active'), [allChildren]);
  const [q, setQ] = useState('');
  const [upload, setUpload] = useState(null); // { kind: 'report' | 'case_referral', child }
  const [openChild, setOpenChild] = useState(null);

  const openReportUpload = (childId = '') => setUpload({ kind: 'report', child: childId || '' });
  const openReferralUpload = (childId = '') => setUpload({ kind: 'case_referral', child: childId || '' });
  // `?upload=1&child=12` — arriving from a child's record should not then ask
  // which child, the same way the booking link carries one.
  useOpenFromLink(
    'upload', '1',
    (params) => (isPsych ? openReportUpload : openReferralUpload)(params?.get('child')),
    !!upload, ['child'],
  );

  const load = useCallback(() => loadAll(toast, [
    () => api.get('/result-entries/').then((r) => setEntries(r.data)),
    () => api.get('/report-files/').then((r) => setFiles(r.data)),
    () => api.get('/case-referrals/').then((r) => setCaseReferrals(r.data)),
    () => revalidateChildren(),
  ], 'Could not load the results. Check your connection and refresh.'), [toast, revalidateChildren]);
  useEffect(() => { load(); }, [load]);

  const wanted = fold(q);
  const matches = useCallback(
    (x) => !wanted || fold(x.child_name).includes(wanted) || fold(caseRef(x.child)).includes(wanted),
    [wanted],
  );
  const visibleEntries = useMemo(() => entries
    .filter(matches)
    .sort((a, b) => (b.date || '').localeCompare(a.date || '')), [entries, matches]);
  const visibleFiles = useMemo(() => files
    .filter(matches)
    .sort(newestFirst), [files, matches]);
  const visibleCaseReferrals = useMemo(() => caseReferrals
    .filter(matches)
    .sort(newestFirst), [caseReferrals, matches]);

  // Referrals per child, newest first within each (the list is newest first).
  const referralsByChild = useMemo(() => {
    const map = new Map();
    for (const f of visibleCaseReferrals) {
      if (!map.has(f.child)) map.set(f.child, { child: f.child, child_name: f.child_name, rows: [] });
      map.get(f.child).rows.push(f);
    }
    return [...map.values()];
  }, [visibleCaseReferrals]);

  const grouped = useMemo(() => {
    const map = new Map();
    for (const e of visibleEntries) {
      if (!map.has(e.child)) map.set(e.child, { child: e.child, child_name: e.child_name, entries: [] });
      map.get(e.child).entries.push(e);
    }
    // Last in, first out: the child with the most recently filed or edited
    // entry first. Entries carry created_at only (no updated_at), then date.
    const stamp = (g) => g.entries.reduce((m, e) => {
      const t = stamped(e);
      return t > m ? t : m;
    }, '');
    return [...map.values()].sort((a, b) => stamp(b).localeCompare(stamp(a))
      || (a.child_name || '').localeCompare(b.child_name || ''));
  }, [visibleEntries]);

  const download = async (f) => {
    try {
      const res = await api.get(`/report-files/${f.id}/download/`, { responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a'); a.href = url; a.download = f.original_filename || 'report'; a.click();
      URL.revokeObjectURL(url);
    } catch { toast.error('Could not download the file.'); }
  };

  const exportCsv = () => {
    const rows = [['Child', 'Case', 'Instrument', 'Classification', 'Date', 'Entered by'],
      ...visibleEntries.map((e) => [e.child_name, caseRef(e.child), e.instrument_title || '', e.classification || '', e.date, e.entered_by_name || ''])];
    const csv = rows.map((r) => r.map((c) => `"${String(c ?? '').replace(/"/g, '""')}"`).join(',')).join('\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
    const a = document.createElement('a'); a.href = url; a.download = 'result-entries.csv'; a.click();
    URL.revokeObjectURL(url);
    // Names every child in the first column, so it is written down like the
    // Records list is (see Children.jsx exportCsv). Fire and forget.
    api.post('/children/exported/', { rows: visibleEntries.length, what: 'results' }).catch(() => {});
  };

  const downloadCaseReferral = async (f) => {
    try {
      const res = await api.get(`/case-referrals/${f.id}/download/`, { responseType: 'blob' });
      const url = URL.createObjectURL(res.data);
      const a = document.createElement('a'); a.href = url; a.download = f.original_filename || 'case-referral'; a.click();
      URL.revokeObjectURL(url);
    } catch { toast.error('Could not download the file.'); }
  };


  const counts = { results: entries.length, files: files.length, 'case-referrals': caseReferrals.length };

  /* Read and Download: labelled buttons on a wide screen, icons under 640px. */
  const fileButton = (icon, word, label, onClick) => (phone ? (
    <button type="button" onClick={onClick} title={label} aria-label={label}
      style={iconBtn('var(--text-body)', 44)} className="racco-no-print racco-btn"><Icon name={icon} size={17} /></button>
  ) : (
    <Button variant="outline" size="sm" onClick={onClick} aria-label={label} className="racco-no-print"
      iconLeft={<Icon name={icon} size={16} />}>{word}</Button>
  ));

  const emptyFor = (icon, title, description) => (wanted ? (
    <EmptyState icon={<Icon name="folder-search" size={24} />} title={`Nobody matches “${q.trim()}”`}
      description="Check the spelling, or try the case number, like C-0042."
      action={<Button variant="secondary" size="sm" onClick={() => setQ('')}>Clear search</Button>} />
  ) : <EmptyState icon={<Icon name={icon} size={24} />} title={title} description={description} />);

  return (
    <div style={{ ...PAGE, position: 'relative' }} className="racco-print-area">
      <PageHeader
        title="Results &amp; Reports"
        subtitle="Manually entered results, uploaded psychological reports and case referrals"
      >
        {tab === 'results' && <Button variant="secondary" onClick={exportCsv} iconLeft={<Icon name="download" size={17} />}>Export CSV</Button>}
        <Button variant="secondary" onClick={() => window.print()} iconLeft={<Icon name="printer" size={17} />}>Print</Button>
        {isPsych && <Button variant="primary" onClick={() => openReportUpload()} iconLeft={<Icon name="upload" size={18} />}>Upload report</Button>}
        {isStaffOrAdmin && <Button variant="primary" onClick={() => openReferralUpload()} iconLeft={<Icon name="folder-heart" size={18} />}>Add case referral</Button>}
      </PageHeader>

      <KindTiles active={tab} onChange={setTab} counts={counts} />

      <div className="racco-glass" style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 'var(--radius-card)', boxShadow: 'var(--shadow-card)', overflow: 'hidden' }}>
        {/* The search applies to whichever kind is open. */}
        <div className="racco-rep-toolbar racco-no-print" style={TOOLBAR}>
          <div className="racco-rep-search">
            <Input
              size="md" style={{ width: 320 }} fullWidth={false}
              placeholder="Search by child name or case number" value={q} onChange={(e) => setQ(e.target.value)}
              leading={<Icon name="search" size={17} />} aria-label="Search by child name or case number"
              trailing={q ? (
                <button type="button" className="racco-rep-clear" aria-label="Clear search" onClick={() => setQ('')}
                  style={{ display: 'inline-flex', alignItems: 'center', justifyContent: 'center', width: 24, height: 24, padding: 0, border: 'none', background: 'transparent', borderRadius: '50%', color: 'var(--text-muted)', cursor: 'pointer' }}>
                  <Icon name="x" size={15} />
                </button>
              ) : null}
            />
          </div>
        </div>

        <div role="tabpanel" id="rep-panel" aria-labelledby={`rep-tab-${tab}`}>
        {tab === 'results' ? (
          visibleEntries.length === 0 ? (
            emptyFor('folder-search', 'No result entries yet', 'Psychologists record findings from the per-child report page.')
          ) : (
            <>
              {grouped.map((g) => {
                const open = openChild === g.child;
                const latest = g.entries[0]; // visibleEntries is already newest-first
                return (
                  <div key={g.child} style={{ borderBottom: '1px solid var(--divider)' }}>
                    <button
                      type="button" aria-expanded={open} className="racco-rep-group"
                      onClick={() => setOpenChild(open ? null : g.child)}
                    >
                      <Avatar name={g.child_name} size={36} />
                      <span className="racco-rep-name">{g.child_name}</span>
                      <span className="racco-rep-sub">{caseRef(g.child)}</span>
                      <span style={{ flex: 1 }} />
                      <span className="racco-rep-sub" style={{ fontWeight: 600 }}>
                        {g.entries.length} {g.entries.length === 1 ? 'entry' : 'entries'}
                        {latest?.date ? ` · latest ${shortDate(latest.date)}` : ''}
                      </span>
                      <Icon name={open ? 'chevron-up' : 'chevron-down'} size={20} style={{ color: 'var(--text-faint)' }} />
                    </button>
                    {open && g.entries.map((e) => (
                      <button
                        key={e.id} type="button" onClick={() => navigate(`/report/child/${e.child}`)}
                        className="racco-rep-entry"
                      >
                        <span style={{ flex: 1, minWidth: 0 }}>
                          <span className="racco-rep-title">{e.instrument_title || 'No instrument named'}</span>
                          <span className="racco-rep-sub" style={{ display: 'block' }}>entered by {e.entered_by_name || '—'}</span>
                        </span>
                        {e.classification && <span className="racco-rep-badge">{e.classification}</span>}
                        <span className="racco-rep-date">{shortDate(e.date)}</span>
                      </button>
                    ))}
                  </div>
                );
              })}
              <Note icon="info">
                Classifications are typed in by the psychologist from their own paper scoring. The system
                computes no scores and stores no scoring keys.
              </Note>
            </>
          )
        ) : tab === 'files' ? (
          visibleFiles.length === 0 ? (
            emptyFor('file-text', 'No reports uploaded yet', 'Psychologists upload their reports in their own format.')
          ) : visibleFiles.map((f) => (
            <div key={f.id} className="racco-rep-row">
              <div className="racco-rep-line">
                <IconChip icon="file-text" tone="brand" size={40} />
                <span style={{ flex: 1, minWidth: 160 }}>
                  <span className="racco-rep-name" style={{ display: 'block' }}>{f.child_name} <span className="racco-rep-sub">· {caseRef(f.child)}</span></span>
                  <span className="racco-rep-title" style={{ display: 'block', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{f.original_filename}</span>
                  <span className="racco-rep-sub" style={{ display: 'block' }}>
                    {reportTypeLabel(f.report_type)}{f.coverage ? ` · ${f.coverage}` : ''} · by {f.author_name || 'unknown author'} · {shortDate(f.created_at)}
                  </span>
                </span>
                {fileButton('eye', 'Read', `Read ${f.original_filename}`, () => setViewing(f))}
                {fileButton('download', 'Download', `Download ${f.original_filename}`, () => download(f))}
              </div>
              <div style={{ paddingLeft: phone ? 0 : 54, marginTop: 6 }}><ReportSeenBy report={f} /></div>
              {hasCheckNote(f) && (
                <div style={{ paddingLeft: phone ? 0 : 54, marginTop: 6 }}>
                  <ReportCheckNote report={f} canReview={isPsych || role === 'Administrator'} onReviewed={load} />
                </div>
              )}
            </div>
          ))
        ) : (
          visibleCaseReferrals.length === 0 ? (
            emptyFor('folder-heart', 'No case referrals yet', 'Social workers file the case referral at intake: the file, or who referred the child.')
          ) : (
            <>
              {/* One block per child: the current referral in full, older ones
                  folded (the list every screen shares). */}
              {referralsByChild.map((g) => (
                <div key={g.child} className="racco-rep-row">
                  <div className="racco-rep-line" style={{ marginBottom: 8 }}>
                    <Avatar name={g.child_name} size={40} />
                    <span style={{ flex: 1, minWidth: 160 }}>
                      <span className="racco-rep-name" style={{ display: 'block' }}>{g.child_name} <span className="racco-rep-sub">· {caseRef(g.child)}</span></span>
                    </span>
                  </div>
                  <div style={{ marginLeft: phone ? 0 : 54 }}>
                    <CaseReferralList referrals={g.rows} onOpen={downloadCaseReferral}
                      renderActions={(f) => (f.kind === 'file'
                        ? fileButton('download', 'Download', `Download ${f.original_filename || 'case referral'}`, () => downloadCaseReferral(f)) : null)}
                      onReplace={isStaffOrAdmin ? (row) => setUpload({ kind: 'case_referral', child: String(row.child), replacing: row }) : undefined}
                      renderExtra={(f) => (f.ai_summary ? (
                        <div style={{ marginTop: 8, padding: '10px 12px', borderRadius: 'var(--radius-sm)', background: 'var(--blue-50)', border: '1px solid var(--blue-100)' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                            <Icon name="sparkles" size={12} style={{ color: 'var(--blue-600)' }} />
                            <span style={{ fontSize: 'var(--text-3xs)', fontWeight: 800, letterSpacing: '0.05em', textTransform: 'uppercase', color: 'var(--blue-700)' }}>
                              AI summary {f.ai_summary_confirmed ? '· confirmed' : '· draft (unconfirmed)'}
                            </span>
                          </div>
                          <p style={{ fontSize: 14, color: 'var(--text-body)', margin: 0, lineHeight: 1.5, whiteSpace: 'pre-wrap' }}>{f.ai_summary}</p>
                        </div>
                      ) : null)} />
                  </div>
                </div>
              ))}
            </>
          )
        )}
        </div>
      </div>
      {upload && (
        <UploadDrawer
          kind={upload.kind} childOptions={children} initialChild={upload.child}
          child={upload.replacing ? (children.find((c) => c.id === upload.replacing.child) || null) : null} replacing={upload.replacing || null}
          onClose={() => setUpload(null)} onUploaded={load}
        />
      )}
      {viewing && <ReportViewer report={viewing} onClose={() => setViewing(null)} onDownload={download} />}
    </div>
  );
}
