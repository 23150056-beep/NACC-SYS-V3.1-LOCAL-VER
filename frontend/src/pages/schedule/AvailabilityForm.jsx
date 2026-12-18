import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { useConfirm } from '../../context/ConfirmContext';
import { clockRange, weekdayDate } from '../../utils/time';
import { firstError } from '../../utils/errors';
import { Alert, Button, Drawer, FormField, Icon, Input, Select, TimeInput } from '../../ui';
import {
  WEEKDAYS, blockDay, crowdedDays, describeBlock, forPsychologist, holderOfDate, holderOfWeekday, slotsWord,
} from './scheduleHelpers';

/* The add / edit availability drawer, with the day-by-day "what saving would
   do" worked out from the windows the page already holds. */
export default function AvailabilityForm({
  blockForm, setBlockForm, blocks, psychologists, isPsych, user, error, setError,
  conflictId, setConflictId, once, saving, load, combineDay, combining, openEditBlock,
}) {
  const toast = useToast();
  const confirm = useConfirm();
  /* What saving would do, day by day. A day that already has a window is
     updated, never given a second one: the form says so beside the day, and
     Save PATCHes that window. `existing` is the window that holds the day. */
  const blockPsyId = blockForm ? (isPsych ? user?.id : blockForm.psychologist) : '';
  const heldWindows = forPsychologist(blocks, blockPsyId);
  const targets = (() => {
    if (!blockForm) return [];
    if (blockForm.mode === 'date') {
      return blockForm.date
        ? [{ key: blockForm.date, label: blockDay({ date: blockForm.date }),
             date: blockForm.date, existing: holderOfDate(heldWindows, blockForm.date, blockForm.id) }]
        : [];
    }
    const days = blockForm.id ? [Number(blockForm.weekday)] : blockForm.weekdays.map(Number);
    return days.map((wd) => ({
      key: String(wd), label: `${WEEKDAYS[wd]}s`, weekday: wd,
      existing: blockForm.byDay?.[wd] != null
        ? blocks.find((x) => x.id === blockForm.byDay[wd])
        : holderOfWeekday(heldWindows, wd, blockForm.id),
    }));
  })();
  // Days among the picked ones that still hold several windows (from before
  // the one-window rule). Saving would PATCH just one of them, so they are
  // combined first.
  const crowdedHere = crowdedDays(heldWindows);
  const crowdedFor = (t) => crowdedHere.find((d) => (t.date
    ? d.date === t.date
    : !d.date && Number(d.blocks[0].weekday) === Number(t.weekday)));
  // A weekly window a single date would replace, said beside the date.
  const weeklyBehindDate = blockForm?.mode === 'date' && blockForm.date && !blockForm.id
    ? holderOfWeekday(heldWindows, (new Date(`${blockForm.date}T12:00:00`).getDay() + 6) % 7)
    : null;

  // One block being edited, a whole weekly pattern, or days that all already
  // have a window (saving updates them): either way it is an edit, and the
  // form said "Add Availability ... Availability added".
  const updatesOnly = !!blockForm && !blockForm.id && !blockForm.byDay
    && targets.length > 0 && targets.every((t) => t.existing);
  const editingBlock = !!(blockForm?.id || blockForm?.byDay || updatesOnly);

  // Exactly one day picked and it exists: show that window's hours and slots
  // instead of the defaults, unless the person already typed their own.
  const prefillFrom = (form, existing) => (
    existing && !form.touched ? {
      ...form,
      start_time: String(existing.start_time).slice(0, 5),
      end_time: String(existing.end_time).slice(0, 5),
      capacity: existing.capacity,
    } : form);
  const pickWeekdays = (nextDays) => setBlockForm((f) => {
    const next = { ...f, weekdays: nextDays };
    const only = nextDays.length === 1
      ? holderOfWeekday(forPsychologist(blocks, isPsych ? user?.id : f.psychologist), nextDays[0])
      : null;
    return prefillFrom(next, only);
  });
  const pickDate = (date) => setBlockForm((f) => prefillFrom(
    { ...f, date },
    holderOfDate(forPsychologist(blocks, isPsych ? user?.id : f.psychologist), date)));
  const touch = (patch) => setBlockForm((f) => ({ ...f, ...patch, touched: true }));

  const needsPsychologist = !!blockForm && !isPsych && !blockForm.id && !blockForm.psychologist;
  const saveBlock = (e) => {
    e.preventDefault();
    if (saving) return undefined;
    if (needsPsychologist) { toast.info('Choose a psychologist'); return undefined; }
    return once(() => saveBlockNow());
  };
  const saveBlockNow = async () => {
    setError(''); setConflictId(null);
    if (!isPsych && !blockForm.id && !blockForm.psychologist) {
      setError('Select which psychologist this availability belongs to.');
      return;
    }
    if (!blockForm.id && blockForm.mode === 'weekly' && blockForm.weekdays.length === 0) {
      setError('Tick at least one weekday.');
      return;
    }
    if (!blockForm.id && blockForm.mode === 'date' && !blockForm.date) {
      setError('Pick the date.');
      return;
    }
    if (!blockForm.id && targets.some((t) => crowdedFor(t))) {
      setError('A day you picked has more than one window. Press "Combine into one" beside it, then save.');
      return;
    }
    const base = {
      start_time: blockForm.start_time, end_time: blockForm.end_time,
      capacity: Number(blockForm.capacity) || 1,
    };
    // Owner is only set on create — editing never reassigns whose calendar a block belongs to.
    const createBase = { ...base };
    if (!isPsych && !blockForm.id) createBase.psychologist = blockForm.psychologist;

    const to = `${clockRange(base.start_time, base.end_time)}, ${slotsWord(base.capacity)}`;
    // Which days are new and which already have a window (old -> new).
    const adds = [];
    const updates = [];
    if (!blockForm.id) {
      for (const t of targets) {
        if (t.existing) updates.push([`${t.label}`, `${describeBlock(t.existing)} \u2192 ${to}`, t]);
        else adds.push(t.label);
      }
    }
    const removed = blockForm.byDay
      ? Object.keys(blockForm.byDay).map(Number).filter((wd) => !blockForm.weekdays.map(Number).includes(wd))
      : [];
    const onlyUpdating = !!blockForm.id || adds.length === 0;
    if (!(await confirm({
      description: onlyUpdating
        ? 'This updates the hours and sessions for the day. Sessions already booked are kept as they are.'
        : adds.length && updates.length
          ? 'This adds the new days and updates the days that already have availability. Sessions already booked are kept as they are.'
          : 'This adds the hours to the calendar, where they can be booked straight away.',
      confirmLabel: 'Yes, save the hours',
      details: [
        adds.length ? ['Added', adds.join(', ')] : null,
        ...updates.map(([label, change]) => [`Updated ${label}`, change]),
        removed.length ? ['Removed', removed.map((wd) => `${WEEKDAYS[wd]}s`).join(', ')] : null,
        blockForm.id ? ['Hours', clockRange(blockForm.start_time, blockForm.end_time)] : null,
        ['Sessions that day', String(base.capacity)],
        ['Date', blockForm.mode === 'date' ? weekdayDate(blockForm.date) : null],
      ].filter(Boolean),
    }))) return;
    let outside = 0;
    try {
      if (blockForm.id) {
        const payload = {
          ...base,
          weekday: blockForm.mode === 'weekly' ? Number(blockForm.weekday) : null,
          date: blockForm.mode === 'date' ? blockForm.date : null,
        };
        const r = await api.patch(`/availability/${blockForm.id}/`, payload);
        outside += r.data?.outside_hours || 0;
      } else {
        // A day that has a window is updated in place; a new day is created;
        // in a pattern edit, unticked days are removed. One at a time, so a
        // refusal stops at the day that caused it.
        for (const t of targets) {
          if (t.existing) {
            const r = await api.patch(`/availability/${t.existing.id}/`,
              { ...base, weekday: t.weekday ?? null, date: t.date ?? null });
            outside += r.data?.outside_hours || 0;
          } else {
            const r = await api.post('/availability/',
              { ...createBase, weekday: t.weekday ?? null, date: t.date ?? null });
            outside += r.data?.outside_hours || 0;
          }
        }
        for (const wd of removed) {
          await api.delete(`/availability/${blockForm.byDay[wd]}/`);
        }
      }
      toast.success(editingBlock ? 'Availability updated' : 'Availability added');
      if (outside > 0) {
        toast.warning(`${outside} session${outside === 1 ? '' : 's'} already booked on that day `
          + `${outside === 1 ? 'falls' : 'fall'} outside the new hours. ${outside === 1 ? 'It is' : 'They are'} kept as agreed.`);
      }
      setBlockForm(null); load();
    } catch (err) {
      const data = err.response?.data;
      setError(firstError(data, 'Could not save availability.'));
      // A race: somebody gave the day a window since this page loaded. Offer
      // to edit that one rather than leave a dead end.
      if (data && Number.isInteger(data.existing_id)) setConflictId(data.existing_id);
      load();
    }
  };

  const editConflict = async () => {
    try {
      const { data } = await api.get(`/availability/${conflictId}/`);
      openEditBlock(data);
    } catch {
      toast.error('Could not open that day. Reload the page and try again.');
    }
  };

  if (!blockForm) return null;
  return (
        <Drawer
          as="form" onSubmit={saveBlock} width={400}
          title={editingBlock ? 'Edit Availability' : 'Add Availability'}
          onClose={() => setBlockForm(null)}
          footer={(
            <Button type="submit" variant="primary" fullWidth
              aria-disabled={saving || needsPsychologist}
              title={needsPsychologist ? 'Choose a psychologist' : undefined}
              iconLeft={<Icon name="save" size={16} />}>
              {editingBlock ? 'Save Changes' : 'Save Availability'}
            </Button>
          )}
        >
          {error && (
            <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>
              {String(error)}
              {conflictId != null && (
                <div style={{ marginTop: 8 }}>
                  <Button type="button" variant="secondary" size="sm" onClick={editConflict}>
                    Edit that day
                  </Button>
                </div>
              )}
            </Alert>
          )}
          {!isPsych && (
            editingBlock && !updatesOnly ? (
              <FormField label="Psychologist">
                <Input value={blockForm.psychologist_name || ''} disabled />
              </FormField>
            ) : (
              <FormField label="Psychologist" required hint="Who this availability belongs to.">
                <Select value={blockForm.psychologist} onChange={(e) => setBlockForm({ ...blockForm, psychologist: e.target.value })}>
                  <option value="">— Select psychologist —</option>
                  {psychologists.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </Select>
              </FormField>
            )
          )}
          <FormField label="Repeat">
            <Select value={blockForm.mode} onChange={(e) => setBlockForm({ ...blockForm, mode: e.target.value })}>
              <option value="weekly">Every week</option>
              <option value="date">Single date</option>
            </Select>
          </FormField>
          {blockForm.mode === 'weekly' && !blockForm.id ? (
            <FormField label="Weekdays" required hint="Tick every day this window repeats. A day holds one window, so a day that already has one is updated instead.">
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {WEEKDAYS.map((d, i) => {
                  const on = blockForm.weekdays.includes(i);
                  return (
                    <label key={d} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, padding: '6px 11px', borderRadius: 'var(--radius-pill)', border: `1px solid ${on ? 'var(--blue-500)' : 'var(--border)'}`, background: on ? 'var(--blue-50)' : 'var(--surface)', fontSize: 12.5, fontWeight: 700, color: on ? 'var(--blue-700)' : 'var(--text-body)', cursor: 'pointer' }}>
                      <input type="checkbox" checked={on} style={{ accentColor: 'var(--blue-600)' }}
                        onChange={() => pickWeekdays(on ? blockForm.weekdays.filter((x) => x !== i) : [...blockForm.weekdays, i])} />
                      {d.slice(0, 3)}
                    </label>
                  );
                })}
              </div>
            </FormField>
          ) : blockForm.mode === 'weekly' ? (
            <FormField label="Weekday">
              <Select value={blockForm.weekday} onChange={(e) => setBlockForm({ ...blockForm, weekday: e.target.value })}>
                {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
              </Select>
            </FormField>
          ) : (
            <FormField label="Date" hint="A single date replaces that weekday's weekly hours for that date only.">
              <Input type="date" value={blockForm.date} onChange={(e) => pickDate(e.target.value)} />
            </FormField>
          )}
          {/* Beside the day: which of the picked days already have a window
              (saving updates it), and which the form would send to the server
              as new. role="status" so the change is announced. */}
          <div role="status" aria-live="polite" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {targets.filter((t) => t.existing && !blockForm.byDay?.[t.weekday]).map((t) => {
              const crowded = !blockForm.id && crowdedFor(t);
              return crowded ? (
                <Alert key={t.key} tone="warning" icon={<Icon name="alert-triangle" size={16} />}>
                  {`${t.label} ${t.date ? 'has' : 'have'} ${crowded.blocks.length} windows. They need to become one before the day can be edited.`}
                  {' '}
                  <Button type="button" variant="secondary" size="sm" aria-disabled={combining}
                    onClick={() => { if (!combining) combineDay(crowded); }}>
                    Combine into one
                  </Button>
                </Alert>
              ) : (
                <Alert key={t.key} tone="info" icon={<Icon name="info" size={16} />}>
                  {blockForm.id
                    ? `${t.label} already have ${describeBlock(t.existing)}. Edit that window instead, or pick another day.`
                    : `${t.label} already ${t.date ? 'has' : 'have'} ${describeBlock(t.existing)} - saving updates it.`}
                </Alert>
              );
            })}
            {weeklyBehindDate && (
              <Alert tone="info" icon={<Icon name="info" size={16} />}>
                {`${WEEKDAYS[weeklyBehindDate.weekday]}s normally have ${describeBlock(weeklyBehindDate)}. This date uses the hours below instead, for this date only.`}
              </Alert>
            )}
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
            <FormField label="From"><TimeInput value={blockForm.start_time} onChange={(v) => touch({ start_time: v })} /></FormField>
            <FormField label="To"><TimeInput value={blockForm.end_time} onChange={(v) => touch({ end_time: v })} /></FormField>
          </div>
          <FormField label="Sessions that day" hint="The most sessions that can be booked on this day. When it is reached, nobody can book more.">
            <Input type="number" min="1" value={blockForm.capacity} onChange={(e) => touch({ capacity: e.target.value })} />
          </FormField>
        </Drawer>
  );
}
