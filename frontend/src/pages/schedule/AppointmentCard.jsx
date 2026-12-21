import { useToast } from '../../context/ToastContext';
import { exactDate } from '../../utils/time';
import { lengthNote, scheduleName } from '../../utils/child';
import { Badge, Button, Icon, Modal } from '../../ui';
import { PURPOSES, STATUS_TONE, canRecordOutcome, canReschedule, isUnmarked } from './scheduleHelpers';

/* The appointment's card and the question each outcome asks before it acts. */
export default function AppointmentCard({
  sel, setSel, user, role, canBook, askOutcome, openReschedule, openNextSession,
}) {
  const toast = useToast();
  const setConfirmStatus = (x) => askOutcome(x.appointment, x.action);

  return (
    <>
      {sel && (() => {
        // An outcome is a claim about something that happened, so the server
        // refuses one ahead of time. Offer it disabled with the reason rather
        // than letting the click earn an error.
        const started = new Date(sel.start) <= new Date();
        const outcomeTitle = started ? undefined : 'This session has not happened yet.';
        const scheduled = sel.status === 'scheduled';
        // Whoever may record this outcome: the shared rule (scheduleHelpers).
        const recordsOutcome = canRecordOutcome(sel, user, role);
        const needsStart = (fn) => () => {
          if (!started) { toast.info('This session has not happened yet.'); return; }
          fn();
        };
        const recorded = sel.status === 'completed' || sel.status === 'no_show';
        const unmarked = isUnmarked(sel);
        // After a held session the next one is a press away.
        const canNext = sel.status === 'completed' && !sel.name_hidden && canBook
          && ['session', 'follow_up'].includes(sel.purpose);
        return (
          <Modal
            onClose={() => setSel(null)} width={420}
            title={scheduleName(sel)}
            subtitle={`${exactDate(sel.start)}${lengthNote(sel.duration_minutes)}`}
            footer={(() => {
              const nextBtn = canNext && (
                <Button variant="primary" onClick={() => openNextSession(sel)} iconLeft={<Icon name="calendar-plus" size={15} />}>
                  Book the next session
                </Button>
              );
              if (scheduled && !sel.name_hidden) {
                return (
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
                    {canReschedule(sel, canBook) && (
                      <Button variant="secondary" onClick={() => openReschedule(sel)}
                        iconLeft={<Icon name="calendar" size={15} />}>
                        Reschedule
                      </Button>
                    )}
                    <Button variant="danger" onClick={() => setConfirmStatus({ appointment: sel, action: 'cancel' })} iconLeft={<Icon name="x" size={15} />}>Cancel</Button>
                  </>
                );
              }
              /* An outcome can be corrected (completed <-> no-show) and either
                 called off; a cancelled session is final. Only its own
                 psychologist or the ISA, as the server decides. "Book the
                 next session" sits beside the corrections, never in place of
                 them. */
              const corrections = recorded && recordsOutcome && !sel.name_hidden;
              if (!corrections && !nextBtn) return null;
              return (
                <>
                  {nextBtn}
                  {corrections && (
                    <>
                      <Button variant="secondary"
                        onClick={() => setConfirmStatus({ appointment: sel, action: sel.status === 'completed' ? 'no_show' : 'complete' })}
                        iconLeft={<Icon name={sel.status === 'completed' ? 'alert-triangle' : 'check'} size={15} />}>
                        {sel.status === 'completed' ? 'Correct to No-show' : 'Correct to Completed'}
                      </Button>
                      <Button variant="danger" onClick={() => setConfirmStatus({ appointment: sel, action: 'cancel' })} iconLeft={<Icon name="x" size={15} />}>Cancel as a correction</Button>
                    </>
                  )}
                </>
              );
            })()}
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
            {unmarked && !sel.name_hidden && (
              <div role="status" style={{ fontSize: 13, color: 'var(--amber-700, #92400e)', background: 'var(--amber-50, #fffbeb)', border: '1px solid var(--amber-500)', borderRadius: 8, padding: '8px 10px' }}>
                {recordsOutcome
                  ? 'This session is not marked. Was it held?'
                  : `Not marked yet by ${sel.psychologist_name || 'the psychologist'}.`}
              </div>
            )}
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
