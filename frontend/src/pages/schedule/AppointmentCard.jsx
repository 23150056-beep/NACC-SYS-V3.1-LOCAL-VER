import { useState } from 'react';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { exactDate } from '../../utils/time';
import { lengthNote, scheduleName } from '../../utils/child';
import { Badge, Button, ConfirmDialog, Icon, Modal } from '../../ui';
import { RECORDS_OWN_SESSION_OUTCOMES } from '../../config/roles';
import { PURPOSES, STATUS_TONE, confirmCopy } from './scheduleHelpers';

/* The appointment's card and the question each outcome asks before it acts. */
export default function AppointmentCard({
  sel, setSel, user, role, canBook, load, tellIfNoText, openReschedule,
}) {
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
      setConfirmStatus(null); setSel(null); load();
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Could not update.');
      // The session moved on while the card was open (400, 409): what is on
      // screen is out of date, so close it and read the calendar again.
      if ([400, 409].includes(err.response?.status)) { setConfirmStatus(null); setSel(null); load(); }
    } finally { setStatusBusy(false); }
  };

  return (
    <>
      {confirmStatus && (() => {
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
      })()}

      {sel && (() => {
        // An outcome is a claim about something that happened, so the server
        // refuses one ahead of time. Offer it disabled with the reason rather
        // than letting the click earn an error.
        const started = new Date(sel.start) <= new Date();
        const outcomeTitle = started ? undefined : 'This session has not happened yet.';
        const scheduled = sel.status === 'scheduled';
        // Whoever may record this session's outcome: the ISA on any, and the
        // session's own psychologist (a Staff account that holds it as its
        // psychologist too). The same rule as the server's, so a button is
        // offered only where it would be allowed.
        const recordsOutcome = role === 'Administrator'
          || (RECORDS_OWN_SESSION_OUTCOMES.includes(role) && String(sel.psychologist) === String(user?.id));
        const needsStart = (fn) => () => {
          if (!started) { toast.info('This session has not happened yet.'); return; }
          fn();
        };
        const recorded = sel.status === 'completed' || sel.status === 'no_show';
        return (
          <Modal
            onClose={() => setSel(null)} width={420}
            title={sel.child_name || `Case ${sel.case_ref}`}
            subtitle={`${exactDate(sel.start)}${lengthNote(sel.duration_minutes)}`}
            footer={scheduled && !sel.name_hidden ? (
              <>
                {recordsOutcome && (
                  <Button variant="primary" aria-disabled={!started} title={outcomeTitle}
                    onClick={needsStart(() => setConfirmStatus({ appointment: sel, action: 'complete' }))} iconLeft={<Icon name="check" size={15} />}>
                    Completed
                  </Button>
                )}
                {recordsOutcome && (
                  <Button variant="secondary" aria-disabled={!started} title={outcomeTitle}
                    onClick={needsStart(() => setConfirmStatus({ appointment: sel, action: 'no_show' }))} iconLeft={<Icon name="alert-triangle" size={15} />}>
                    No-show
                  </Button>
                )}
                {canBook && (
                  <Button variant="secondary" onClick={() => openReschedule(sel)}
                    iconLeft={<Icon name="calendar" size={15} />}>
                    Reschedule
                  </Button>
                )}
                <Button variant="danger" onClick={() => setConfirmStatus({ appointment: sel, action: 'cancel' })} iconLeft={<Icon name="x" size={15} />}>Cancel</Button>
              </>
            ) : (recorded && recordsOutcome && !sel.name_hidden ? (
              /* An outcome can be corrected (completed <-> no-show) and either
                 called off; a cancelled session is final. Only its own
                 psychologist or the ISA, as the server decides. */
              <>
                <Button variant="secondary"
                  onClick={() => setConfirmStatus({ appointment: sel, action: sel.status === 'completed' ? 'no_show' : 'complete' })}
                  iconLeft={<Icon name={sel.status === 'completed' ? 'alert-triangle' : 'check'} size={15} />}>
                  {sel.status === 'completed' ? 'Correct to No-show' : 'Correct to Completed'}
                </Button>
                <Button variant="danger" onClick={() => setConfirmStatus({ appointment: sel, action: 'cancel' })} iconLeft={<Icon name="x" size={15} />}>Cancel as a correction</Button>
              </>
            ) : null)}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
              <Badge tone={STATUS_TONE[sel.status]} dot>{sel.status.replace('_', '-')}</Badge>
              <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                {sel.child_name ? `${sel.case_ref} · ` : ''}
                {sel.referred_by_name ? `Referred by ${sel.referred_by_name}` : 'No social worker yet'}
              </span>
            </div>
            <div style={{ fontSize: 13, color: 'var(--text-body)' }}>
              {PURPOSES.find((p) => p.v === sel.purpose)?.label || sel.purpose} with {sel.psychologist_name || '—'}
              {sel.notes ? ` · ${sel.notes}` : ''}
            </div>
            {/* Another social worker's child: seen, not handled - the server
                refuses a move or a cancel from anyone but the child's own SW, the
                RACC Officer or the ISA (scheduling/views.py). */}
            {scheduled && sel.name_hidden && (
              <span style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                Another social worker&apos;s child. Only they, the RACC Officer or the ISA can move or cancel this session.
              </span>
            )}
          </Modal>
        );
      })()}
    </>
  );
}
