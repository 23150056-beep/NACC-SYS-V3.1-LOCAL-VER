import { useEffect, useRef, useState } from 'react';
import api from '../../api/client';
import { useConfirm } from '../../context/ConfirmContext';
import { useToast } from '../../context/ToastContext';
import { Button, FormField, Icon, Modal } from '../../ui';
import { firstError } from '../../utils/errors';
import { useSingleFlight } from '../../utils/singleFlight';

/* The same remark the child's page saves (same endpoint, fields and question),
 * without leaving the list. */
export default function RemarkModal({ row, onClose, onSaved }) {
  const toast = useToast();
  const confirm = useConfirm();
  const [run, busy] = useSingleFlight();
  const [text, setText] = useState('');
  const saved = text.trim();
  // The dialog focuses its close button; this runs after it and goes to the box.
  const box = useRef(null);
  useEffect(() => { box.current?.focus(); }, []);

  // While the save is out the dialog stays: its words are on their way.
  const leave = async () => {
    if (busy) return;
    if (await confirm({
      title: 'Leave the remark unsaved?',
      description: 'The remark you typed for this child has not been added. It will be lost.',
      confirmLabel: 'Leave it',
    })) onClose();
  };

  const submit = () => run(async () => {
    if (!saved) return;
    if (!(await confirm({
      description: `This adds the remark to ${row.child_name}'s record, under your name and today's date.`,
      confirmLabel: 'Yes, add the remark',
    }))) return;
    try {
      await api.post('/remarks/', { child: row.child_id, text: saved });
      toast.success('Remark added');
      onSaved();
    } catch (err) {
      toast.error(firstError(err.response?.data, 'Could not add the remark.'));
    }
  });

  return (
    <Modal
      open tone="brand" width={520} icon={<Icon name="file-pen" size={20} />}
      title="Add remark" subtitle={`${row.child_name} · ${row.case_ref}`}
      onClose={onClose} dismissible={!saved} onDismissBlocked={leave}
      footer={(
        <>
          <Button variant="secondary" onClick={saved ? leave : onClose}>Cancel</Button>
          <Button variant="primary" onClick={submit} disabled={!saved} aria-disabled={busy || undefined} iconLeft={<Icon name="plus" size={16} />}>{busy ? 'Adding…' : 'Add remark'}</Button>
        </>
      )}
    >
      {row.latest_remark && (
        <p className="racco-mon-clamp" style={{ margin: '0 0 12px', color: 'var(--text-muted)' }}>Last remark: {row.latest_remark}</p>
      )}
      <FormField label="New remark">
        <textarea
          value={text} onChange={(e) => setText(e.target.value)} rows={4} ref={box} readOnly={busy}
          placeholder="Add a dated remark for this child…"
          style={{ width: '100%', resize: 'vertical', padding: '11px 13px', borderRadius: 'var(--radius-md)', border: '1px solid var(--border-strong)', fontFamily: 'var(--font-sans)', fontSize: 14, lineHeight: 1.55 }}
        />
      </FormField>
    </Modal>
  );
}
