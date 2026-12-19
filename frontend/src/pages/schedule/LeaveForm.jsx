import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { useConfirm } from '../../context/ConfirmContext';
import { weekdayDate } from '../../utils/time';
import { firstError } from '../../utils/errors';
import { Alert, Button, Drawer, FormField, Icon, Input } from '../../ui';

export default function LeaveForm({
  leaveForm, setLeaveForm, error, setError, once, saving, load,
}) {
  const toast = useToast();
  const confirm = useConfirm();
  const saveLeave = (e) => {
    e.preventDefault();
    if (saving) return undefined;
    return once(() => saveLeaveNow());
  };
  const saveLeaveNow = async () => {
    setError('');
    if (!leaveForm.starts_on || !leaveForm.ends_on) { setError('Pick both dates.'); toast.info('Pick both dates.'); return; }
    if (!(await confirm({
      description: 'Nothing can be booked or moved onto these days once the leave is recorded. '
        + 'Sessions already booked inside it are not cancelled.',
      confirmLabel: 'Yes, record the leave',
      details: [['From', weekdayDate(leaveForm.starts_on)], ['To', weekdayDate(leaveForm.ends_on)], ['Reason', leaveForm.reason]],
    }))) return;
    try {
      await api.post('/unavailability/', {
        psychologist: leaveForm.psychologist || undefined,
        starts_on: leaveForm.starts_on, ends_on: leaveForm.ends_on,
        reason: leaveForm.reason || '',
      });
      toast.success('Leave recorded');
      setLeaveForm(null); load();
    } catch (err) {
      setError(firstError(err.response?.data, 'Could not record the leave.'));
    }
  };

  if (!leaveForm) return null;
  return (
        <Drawer
          as="form" onSubmit={saveLeave} width={400}
          title="Record leave"
          onClose={() => setLeaveForm(null)}
          footer={(
            <Button type="submit" variant="primary" fullWidth aria-disabled={saving} iconLeft={<Icon name="plane" size={16} />}>
              Record it
            </Button>
          )}
        >
          {error && <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{String(error)}</Alert>}
          <div style={{ fontSize: 13, lineHeight: 1.6, color: 'var(--text-muted)' }}>
            Nothing can be booked into these dates. Sessions already booked
            are <strong>not</strong> cancelled &mdash; they stay on the
            calendar and are counted for you.
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <FormField label="First day" required>
              <Input type="date" value={leaveForm.starts_on}
                     onChange={(e) => setLeaveForm({ ...leaveForm, starts_on: e.target.value, ends_on: leaveForm.ends_on < e.target.value ? e.target.value : leaveForm.ends_on })} />
            </FormField>
            <FormField label="Last day" required hint="Inclusive.">
              <Input type="date" value={leaveForm.ends_on} min={leaveForm.starts_on}
                     onChange={(e) => setLeaveForm({ ...leaveForm, ends_on: e.target.value })} />
            </FormField>
          </div>
          <FormField label="Reason" hint="Leave, training, court &mdash; whatever it is.">
            <Input value={leaveForm.reason} placeholder="Annual leave"
                   onChange={(e) => setLeaveForm({ ...leaveForm, reason: e.target.value })} />
          </FormField>
        </Drawer>
  );
}
