import { useEffect, useRef, useState } from 'react';
import api from '../api/client';
import { useToast } from '../context/ToastContext';
import { useConfirm } from '../context/ConfirmContext';
import { REPORT_TYPES } from '../config/caseData';
import PdfFrame from './PdfFrame';
import ReportText from './ReportText';
import { pdfObjectUrl } from '../utils/pdf';
import TypedReferralFields from './TypedReferralFields';
import { typedProblems, referrerLine } from '../config/referral';
import { agencyToday, shortDate } from '../utils/time';
import { firstError } from '../utils/errors';
import { Alert, Button, Drawer, FileUpload, FormField, Icon, Input, Segmented, Select } from '../ui';

/**
 * Filing a psychological report or a case referral. One form, used by the
 * Results & Reports screen and by a child's own record, so the check before
 * filing cannot exist in one place and not the other.
 *
 * `child` fixes the child (the record page already knows whose it is);
 * otherwise `childOptions` fills a picker, starting on `initialChild` if given.
 *
 * A case referral is a file OR the typed details of who referred the child
 * (a choice at the top, 21 Dec 2026): every door that files one gets both
 * from here. `replacing` is the referral row being swapped out: the new one is
 * filed first and the old one deleted only after that worked.
 */
export default function UploadDrawer({ kind, child = null, childOptions = [], initialChild = '', replacing = null, onClose, onUploaded }) {
  const toast = useToast();
  const confirm = useConfirm();
  const referral = kind === 'case_referral';
  const [form, setForm] = useState({
    child: child ? String(child.id) : String(initialChild || ''),
    report_type: 'progress', coverage: '', fileObj: null, check: null,
  });
  const [busy, setBusy] = useState(null); // 'uploading'
  const [mode, setMode] = useState('file'); // referral only: 'file' | 'typed'
  const [typed, setTyped] = useState({ name: '', role: '', on: '', office: '' });
  const [typedErrors, setTypedErrors] = useState({});
  const [error, setError] = useState('');
  const [opened, setOpened] = useState(false); // "I opened this file and it is the right one"
  const [warned, setWarned] = useState(false); // the findings were shown; the next press files it
  const [pdfUrl, setPdfUrl] = useState(null);
  const [checking, setChecking] = useState(false);
  const [showHint, setShowHint] = useState(false);
  const seq = useRef(0);

  const fileObj = form.fileObj;
  const isPdf = !!fileObj && /\.pdf$/i.test(fileObj.name);

  // The chosen file opens at once: a PDF from the file itself, a Word file
  // through the server's check, which also looks for another child's details.
  // Nothing is stored by this; the same check ran before filing already.
  useEffect(() => {
    setOpened(false); setWarned(false); setShowHint(false);
    setForm((f) => (f.check ? { ...f, check: null } : f));
    if (!fileObj) { setPdfUrl(null); setChecking(false); return undefined; }
    let url = null;
    if (isPdf) { url = pdfObjectUrl(fileObj); setPdfUrl(url); } else { setPdfUrl(null); }
    if (!form.child) { setChecking(false); return () => { if (url) URL.revokeObjectURL(url); }; }
    const mine = ++seq.current;
    setChecking(true);
    const probe = new FormData();
    probe.append('child', form.child);
    probe.append('file', fileObj);
    api.post('/report-files/check/', probe, { headers: { 'Content-Type': 'multipart/form-data' } })
      .then(({ data }) => { if (mine === seq.current) setForm((f) => ({ ...f, check: data })); })
      .catch(() => { if (mine === seq.current) setForm((f) => ({ ...f, check: { findings: [], readable: false, failed: true } })); })
      .finally(() => { if (mine === seq.current) setChecking(false); });
    return () => { seq.current += 1; if (url) URL.revokeObjectURL(url); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fileObj, form.child]);

  const childName = child?.fullname
    || childOptions.find((c) => String(c.id) === String(form.child))?.fullname || 'this child';
  const check = form.check;
  const findings = !referral ? (check?.findings || []) : [];
  const hasText = !!check && check.readable && typeof check.preview_text === 'string';
  const cannotPreview = !!fileObj && !isPdf && !checking && !hasText;
  const previewReady = !!fileObj && (isPdf || hasText || (!checking && !!check) || cannotPreview);
  const tickText = cannotPreview && !isPdf
    ? `I checked this file outside NACC SYS and it is the right ${referral ? 'referral' : 'report'} for ${childName}.`
    : `I opened this file and it is the right ${referral ? 'referral' : 'report'} for ${childName}.`;
  const typedMode = referral && mode === 'typed';
  const childRow = child || childOptions.find((c) => String(c.id) === String(form.child)) || null;
  const todayIso = agencyToday();
  const typedIssues = typedProblems(typed, { todayIso, birthDate: childRow?.birth_date });
  const blocked = typedMode
    ? !form.child || !typed.name.trim() || !typed.role || !!typedIssues.on
    : !form.child || !fileObj || checking || !opened;
  const replaceNote = replacing
    ? ` The current referral (${replacing.kind === 'typed' ? referrerLine(replacing) : replacing.original_filename || 'a file'}) is removed only after this one is filed.`
    : '';

  // The refusal of a request, under the box it is about where there is one.
  const refused = (err, fallback) => {
    const data = err.response?.data;
    const map = { referrer_name: 'name', referrer_role: 'role', referred_on: 'on', referrer_office: 'office' };
    const per = {};
    if (data && typeof data === 'object') {
      for (const [k, v] of Object.entries(data)) {
        if (map[k]) per[map[k]] = Array.isArray(v) ? String(v[0]) : String(v);
      }
    }
    setTypedErrors(per);
    setError(Object.keys(per).length ? '' : firstError(data, fallback));
  };

  const finish = async (made) => {
    if (replacing) {
      try {
        await api.delete(`/case-referrals/${replacing.id}/`);
        toast.success('Case referral replaced');
      } catch {
        toast.error('The new referral is filed, but the old one could not be removed.');
      }
    } else {
      toast.success(made);
    }
    onUploaded?.();
    onClose();
  };

  const submitTyped = async () => {
    setTypedErrors({});
    if (!form.child) { setError('Choose a child.'); return; }
    if (Object.keys(typedIssues).length) { setTypedErrors(typedIssues); return; }
    const ok = await confirm({
      description: `This files the case referral on ${childName}'s record, from the details you typed.${replaceNote} `
        + 'Once filed it stays with that child.',
      confirmLabel: replacing ? 'Yes, replace the referral' : 'Yes, file the referral',
      details: [['Child', childName], ['Referred by', typed.name.trim()], ['Role', referrerLine({ referrer_role: typed.role })],
        ['Office or agency', typed.office.trim() || null], ['Date of referral', typed.on ? shortDate(typed.on) : null]],
    });
    if (!ok) return;
    setBusy('uploading');
    try {
      await api.post('/case-referrals/', {
        child: form.child, referrer_name: typed.name.trim(), referrer_role: typed.role,
        referred_on: typed.on || null, referrer_office: typed.office.trim(),
      });
      await finish('Case referral filed');
    } catch (err) {
      setBusy(null);
      refused(err, 'The case referral was not saved.');
    }
  };

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    if (typedMode) { await submitTyped(); return; }
    if (!form.child || !fileObj) { setError('Choose a child and a file.'); return; }
    if (!opened) { setShowHint(true); return; }
    if (checking) return;
    // Another child's name or case number left in from the report this was
    // started from: shown now, while the file can still be swapped. The next
    // press files it as it is.
    if (findings.length && !warned) { setWarned(true); return; }
    // Named, because a filed record stays with the child it was filed for:
    // filing it under the wrong child cannot be undone by an edit.
    const ok = await confirm({
      description: `This files the ${referral ? 'case referral' : 'report'} on ${childName}'s record. `
        + `${referral ? replaceNote : ''} Once filed it stays with that child — a file put on the wrong child is filed again on the right one.`,
      confirmLabel: referral ? (replacing ? 'Yes, replace the referral' : 'Yes, upload the referral') : 'Yes, file the report',
      details: [['Child', childName], ['File', fileObj.name],
        ['Report type', referral ? null : REPORT_TYPES.find((t) => t.v === form.report_type)?.label]],
    });
    if (!ok) return;
    const fd = new FormData();
    fd.append('child', form.child);
    fd.append('file', form.fileObj);
    if (referral) {
      fd.append('description', form.coverage || '');
    } else {
      fd.append('report_type', form.report_type);
      fd.append('coverage', form.coverage || '');
    }
    setBusy('uploading');
    try {
      await api.post(referral ? '/case-referrals/' : '/report-files/',
        fd, { headers: { 'Content-Type': 'multipart/form-data' } });
      if (referral) {
        await finish('Case referral uploaded');
      } else {
        toast.success('Report uploaded');
        onUploaded?.();
        onClose();
      }
    } catch (err) {
      setBusy(null);
      setError(firstError(err.response?.data, 'Upload failed'));
    }
  };

  return (
    <Drawer
      as="form" onSubmit={submit} noValidate
      title={referral ? (replacing ? 'Replace Case Referral' : 'Add Case Referral') : 'Upload Psychological Report'}
      subtitle={child ? child.fullname : null}
      // A request in flight is not abandoned by a stray click on the backdrop.
      dismissible={!busy}
      onClose={onClose}
      footer={
        <>
          {!typedMode && fileObj && !opened && (
            <p id="upload-tick-hint" role={showHint ? 'alert' : undefined}
               style={{ margin: '0 0 8px', fontSize: 12.5, color: showHint ? 'var(--danger-700)' : 'var(--text-muted)' }}>
              Tick the box above to confirm you opened this file and it is the right one.
            </p>
          )}
          <Button type="submit" variant="primary" fullWidth
                  disabled={busy === 'uploading'} aria-disabled={blocked || undefined}
                  aria-describedby={!typedMode && fileObj && !opened ? 'upload-tick-hint' : undefined}
                  iconLeft={<Icon name={typedMode ? 'check' : 'file-up'} size={16} />}>
            {busy === 'uploading' ? (typedMode ? 'Saving…' : 'Uploading…') : typedMode ? 'File the referral'
              : checking ? 'Opening the file…' : warned && findings.length ? 'Upload anyway' : 'Upload'}
          </Button>
        </>
      }
    >
      {error && <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{error}</Alert>}
      {!child && (
        <FormField label="Child" required>
          <Select value={form.child} onChange={(e) => setForm({ ...form, child: e.target.value, check: null })}>
            <option value="">— Select child —</option>
            {childOptions.map((c) => <option key={c.id} value={c.id}>{c.fullname}</option>)}
          </Select>
        </FormField>
      )}
      {referral && (
        <div style={{ marginBottom: 12 }}>
          <Segmented label="How to file the referral" value={mode} onChange={(m) => { setMode(m); setError(''); }}
                     options={[{ value: 'file', label: 'Upload the file' }, { value: 'typed', label: 'Type the details' }]} />
        </div>
      )}
      {typedMode && (
        <>
          <p style={{ margin: '0 0 12px', fontSize: 13, color: 'var(--text-muted)' }}>
            No file to hand? Type who referred the child. This counts as the case referral on file, so sessions can be booked.
          </p>
          <TypedReferralFields values={typed} errors={typedErrors} prefix="ud-"
            max={todayIso} min={childRow?.birth_date || undefined}
            onChange={(k, v) => { setTyped((t) => ({ ...t, [k]: v })); setTypedErrors((e) => ({ ...e, [k]: undefined })); }} />
        </>
      )}
      {!typedMode && (<>
      <FormField label={referral ? 'Case referral file (PDF / Word)' : 'Report file (PDF / Word)'} required
                 hint={referral ? "The child's official case referral document." : 'Your own report, in your own format.'}>
        <FileUpload file={form.fileObj} accept=".pdf,.doc,.docx"
                    onChange={(f) => setForm({ ...form, fileObj: f, check: null })} />
      </FormField>
      {fileObj && (
        <div style={{ marginBottom: 12 }}>
          <div style={{ height: 320, overflowY: isPdf ? 'hidden' : 'auto', background: isPdf ? 'var(--ink-50)' : 'var(--surface)',
                        border: '1px solid var(--border)', borderRadius: 'var(--radius-md)' }} className="racco-scroll">
            {isPdf && pdfUrl && <PdfFrame url={pdfUrl} title={`Preview: ${fileObj.name}`} />}
            {!isPdf && checking && <div style={{ padding: 12, color: 'var(--text-muted)' }}>Opening the file…</div>}
            {!isPdf && hasText && <div style={{ padding: '4px 10px' }}><ReportText text={check.preview_text} /></div>}
            {cannotPreview && (
              <div style={{ padding: 8 }}>
                <Alert tone="info" icon={<Icon name="info" size={18} />} title="This file could not be read.">
                  It cannot be shown here, and without its text it cannot be checked or summarised. It can still be
                  filed. Saved as .docx, or as a PDF with real text rather than a scan, it can be.
                </Alert>
              </div>
            )}
          </div>
          {hasText && check.preview_text.length >= 20000 && (
            <p style={{ margin: '4px 0 0', fontSize: 12, color: 'var(--text-muted)' }}>Only the start of the file is shown here.</p>
          )}
          {isPdf && check && !check.readable && !checking && (
            <p style={{ margin: '6px 0 0', fontSize: 12, color: 'var(--text-muted)' }}>
              No text could be read from this PDF, so it has not been checked and cannot be summarised.
            </p>
          )}
          <label style={{ display: 'flex', gap: 8, alignItems: 'flex-start', marginTop: 10, fontSize: 13.5, color: 'var(--text-strong)', cursor: previewReady ? 'pointer' : 'default' }}>
            <input type="checkbox" checked={opened} aria-disabled={!previewReady || undefined}
                   onChange={(e) => { if (previewReady) { setOpened(e.target.checked); setShowHint(false); } }}
                   style={{ marginTop: 3 }} />
            <span>{tickText}</span>
          </label>
        </div>
      )}
      {findings.length > 0 && (
        <Alert tone="warning" title="Check before filing." icon={<Icon name="alert-triangle" size={18} />}>
          <ul style={{ margin: '4px 0 6px', paddingLeft: 18 }}>
            {findings.map((f) => <li key={f.message} style={{ marginBottom: 2 }}>{f.message}</li>)}
          </ul>
          Choose a different file, or upload this one as it is.
        </Alert>
      )}
      {!referral && (
        <FormField label="Report type">
          <Select value={form.report_type} onChange={(e) => setForm({ ...form, report_type: e.target.value })}>
            {REPORT_TYPES.map((t) => <option key={t.v} value={t.v}>{t.label}</option>)}
          </Select>
        </FormField>
      )}
      <FormField label={referral ? 'Description' : 'Session / date coverage'}>
        <Input value={form.coverage} onChange={(e) => setForm({ ...form, coverage: e.target.value })}
               placeholder={referral ? 'e.g. Intake case referral' : 'e.g. Sessions 1-3, Jan-Mar 2026'} />
      </FormField>
      </>)}
    </Drawer>
  );
}
