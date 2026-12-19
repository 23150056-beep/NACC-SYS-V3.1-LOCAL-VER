import { useState } from 'react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { exactDate } from '../../utils/time';
import { lengthNote, scheduleName } from '../../utils/child';
import { ConfirmDialog, Icon } from '../../ui';
import { confirmCopy } from './scheduleHelpers';

/* The question each outcome asks, and the server action behind it. One place,
   so the appointment's card and a Today row ask and act the same way.
   `ask(appointment, action)` opens the dialog; render `dialog` once.
   `onDone` runs after the server answered (or refused for a stale session). */
export default function useOutcomeConfirm({ load, tellIfNoText, onDone }) {
  const toast = useToast();
  // { appointment, action } — the outcome awaiting confirmation. All three of
  // these used to fire on the click itself, and `cancel` is the one that
  // matters: the server will not let a cancelled session be marked completed
  // afterwards, so it is a one-way door sitting under a button labelled with
  // the same word every dialog on this screen uses for "never mind".
  const [confirmStatus, setConfirmStatus] = useState(null);
  const [statusBusy, setStatusBusy] = useState(false);

  const setStatus = async () => {
    const { appointment: a, action: actionName } = confirmStatus;
    setStatusBusy(true);
    try {
      const answer = await api.post(`/appointments/${a.id}/${actionName}/`);
      tellIfNoText(answer.data);
      const fix = a.status !== 'scheduled';
      toast.success(`Appointment ${{ complete: fix ? 'corrected to completed' : 'completed', cancel: 'cancelled', no_show: fix ? 'corrected to no-show' : 'marked no-show' }[actionName]}`);
      setConfirmStatus(null); onDone?.(); load();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not update.');
      // The session moved on while the card was open (400, 409): what is on
      // screen is out of date, so close it and read the calendar again.
      if ([400, 409].includes(err.response?.status)) { setConfirmStatus(null); onDone?.(); load(); }
    } finally { setStatusBusy(false); }
  };

  const dialog = confirmStatus && (() => {
    const a = confirmStatus.appointment;
    const copy = confirmCopy(confirmStatus.action, a.status);
    return (
      <ConfirmDialog
        onClose={() => setConfirmStatus(null)}
        onConfirm={setStatus}
        busy={statusBusy}
        tone={copy.tone}
        icon={<Icon name={copy.icon} size={19} />}
        title={copy.title}
        confirmLabel={copy.confirmLabel}
        cancelLabel={copy.cancelLabel}
      >
        {/* Which appointment, spelled out. The dialog opens over a panel
            the reader is about to lose sight of, and on a week view there
            may be several sessions with the same child. */}
        <div style={{ padding: '10px 12px', borderRadius: 'var(--radius-md)', background: 'var(--ink-50)', border: '1px solid var(--border)' }}>
          <div style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)' }}>{scheduleName(a)}</div>
          <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginTop: 2 }}>
            {exactDate(a.start)}{lengthNote(a.duration_minutes)}
            {a.psychologist_name ? ` · ${a.psychologist_name}` : ''}
          </div>
        </div>
        <p style={{ margin: 0, fontSize: 14, lineHeight: 1.6, color: 'var(--text-body)' }}>{copy.consequence}</p>
      </ConfirmDialog>
    );
  })();

  return { ask: (appointment, action) => setConfirmStatus({ appointment, action }), dialog, open: !!confirmStatus };
}
