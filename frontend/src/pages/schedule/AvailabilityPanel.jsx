import { useMemo } from 'react';
import { MANAGES_AVAILABILITY } from '../../config/roles';
import { clockRange } from '../../utils/time';
import {
  Alert, Badge, Button, Card, ConfirmDialog, Icon, hoverLift, iconBtn,
} from '../../ui';
import UserAvatar from '../../components/UserAvatar';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import {
  WEEKDAYS, blockDay, crowdedDays, patternsOf, todayIso,
} from './scheduleHelpers';

/* "Mondays has two windows - Combine into one", for each day that still holds
   more than one. The button is aria-disabled while it works, never disabled. */
function CombineNotice({ days, onCombine, busy }) {
  if (!days.length) return null;
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {days.map((d) => (
        <Alert key={d.key} tone="warning" icon={<Icon name="alert-triangle" size={18} />}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <span style={{ flex: 1, minWidth: 200 }}>
              {`${d.name ? `${d.name}: ` : ''}${d.day} ${d.date ? 'has' : 'have'} ${d.blocks.length} windows (${d.blocks.map((b) => clockRange(b.start_time, b.end_time)).join(', ')}). A day holds one.`}
            </span>
            <Button type="button" variant="secondary" size="sm" aria-disabled={busy}
              onClick={() => { if (!busy) onCombine(d); }}>
              Combine into one
            </Button>
          </div>
        </Alert>
      ))}
    </div>
  );
}

/* One psychologist's availability on a page of its own (ISA for anybody, a
   psychologist for themselves). */
export function PsychologistPage({
  openPsy, setOpenPsy, blocks, leave, user, role, isPsych, combining, combineDay,
  setError, setConflictId, setBlockForm, setLeaveForm, setRemoving, setRemovingLeave,
  openEditPattern, openEditBlock, askRemoveBlock,
}) {

  // Memoised in its own right: a conditional expression builds a fresh
  // array every render, and the pattern grouping below would then recompute
  // on every keystroke elsewhere on the page.
  const openPsyBlocks = useMemo(
    () => (openPsy ? blocks.filter((b) => String(b.psychologist) === String(openPsy.id)) : []),
    [openPsy, blocks],
  );
  const openPsyPatterns = useMemo(() => patternsOf(openPsyBlocks), [openPsyBlocks]);
  // The ISA for anybody, a psychologist for themselves - the server's own rule
  // for both hours and leave. The page was admin-only, so a psychologist had
  // nowhere to record their own leave.
  const canRecordLeave = openPsy && (role === 'Administrator'
    || (isPsych && String(openPsy.id) === String(user?.id)));
  const openPsyLeave = useMemo(
    () => (openPsy ? leave.filter((l) => String(l.psychologist) === String(openPsy.id)) : []),
    [openPsy, leave],
  );
  const openPsyWeeklySlots = openPsyBlocks.filter((b) => b.date == null).reduce((s, b) => s + (b.capacity || 0), 0);
  const openPsyDated = openPsyBlocks.filter((b) => b.date != null)
    .sort((a, b) => String(a.date).localeCompare(String(b.date)));

  return (
        <>
          {/* Full-page availability view for one psychologist */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
            <Button variant="ghost" onClick={() => setOpenPsy(null)} iconLeft={<Icon name="arrow-left" size={17} />}>Back to Calendar</Button>
            {canRecordLeave && (
              <Button variant="secondary" iconLeft={<Icon name="clock" size={16} />}
                onClick={() => { setError(''); setConflictId(null); setBlockForm({ mode: 'weekly', weekdays: [], date: '', start_time: '09:00', end_time: '12:00', capacity: 2, psychologist: openPsy.id }); }}>
                Add Availability
              </Button>
            )}
          </div>
          <Card padding="22px" style={{ marginBottom: 18 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
              <UserAvatar userId={openPsy.id} name={openPsy.name} tone="brand" size="lg" />
              <div>
                <div style={{ fontFamily: 'var(--font-display)', fontWeight: 800, fontSize: 20, color: 'var(--text-strong)' }}>{openPsy.name}</div>
                <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                  {openPsyBlocks.length} availability block{openPsyBlocks.length === 1 ? '' : 's'}
                  {' · '}{openPsyWeeklySlots} bookable slot{openPsyWeeklySlots === 1 ? '' : 's'} per week
                  {openPsyDated.length > 0 ? ` · ${openPsyDated.length} single-date block${openPsyDated.length === 1 ? '' : 's'}` : ''}
                </div>
              </div>
            </div>
          </Card>
          <Card eyebrow="Psychologist availability" title={`Weekly schedule — ${openPsy.name}`} padding="20px">
            {openPsyBlocks.length === 0 ? (
              <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>No availability blocks for this psychologist yet.</div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                {canRecordLeave && (
                  <CombineNotice days={crowdedDays(openPsyBlocks)} onCombine={combineDay} busy={combining} />
                )}
                {openPsyPatterns.length > 0 && (
                  <div>
                    <div className="racco-eyebrow" style={{ fontSize: 10, marginBottom: 8 }}>Weekly pattern</div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      {openPsyPatterns.map((p) => (
                        <div key={p.key} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '11px 14px', borderRadius: 'var(--radius-lg)', background: 'var(--ink-50)', border: '1px solid var(--border)', flexWrap: 'wrap' }}>
                          <Icon name="clock" size={16} style={{ color: 'var(--blue-600)', flex: 'none' }} />
                          <span style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)', flex: 'none' }}>
                            {clockRange(p.start, p.end)}
                          </span>
                          {/* The days it runs, as the week itself — the ones it
                              does not run are shown faint rather than omitted,
                              so a gap is visible instead of inferred. */}
                          <div style={{ display: 'flex', gap: 3, flex: 1, minWidth: 0 }}>
                            {WEEKDAYS.map((d, i) => (
                              <span
                                key={d}
                                title={p.days.includes(i) ? `${d}s` : `Not ${d}s`}
                                style={{
                                  fontSize: 10.5, fontWeight: 800, letterSpacing: '.02em',
                                  padding: '3px 6px', borderRadius: 5,
                                  background: p.days.includes(i) ? 'var(--blue-600)' : 'transparent',
                                  color: p.days.includes(i) ? '#fff' : 'var(--text-faint)',
                                  border: `1px solid ${p.days.includes(i) ? 'var(--blue-600)' : 'var(--border)'}`,
                                }}
                              >
                                {d.slice(0, 1)}
                              </span>
                            ))}
                          </div>
                          <Badge tone="neutral" size="sm">{p.capacity} slot{p.capacity === 1 ? '' : 's'} a day</Badge>
                          {p.booked > 0 && (
                            <Badge tone="brand" size="sm">{p.booked} booked</Badge>
                          )}
                          {canRecordLeave && (
                            <>
                              <button title="Edit this pattern" onClick={() => openEditPattern(p)} style={iconBtn('var(--blue-600)')}><Icon name="pencil" size={14} /></button>
                              <button title="Remove this pattern" onClick={() => setRemoving(p)} style={iconBtn('var(--red-700)')}><Icon name="trash-2" size={14} /></button>
                            </>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
                {/* Days this person is NOT here. The weekly pattern above can
                    only say when somebody is available, so before this the
                    only way to record leave was to delete the weekday window
                    and put it back afterwards — which loses whatever capacity
                    was tuned and strands anything already booked into it. */}
                <div>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, marginBottom: 8 }}>
                    <div className="racco-eyebrow" style={{ fontSize: 10 }}>Away &amp; leave</div>
                    {canRecordLeave && (
                      <Button
                        variant="ghost" size="sm"
                        onClick={() => { setError(''); setLeaveForm({ psychologist: openPsy.id, starts_on: todayIso(), ends_on: todayIso(), reason: '' }); }}
                        iconLeft={<Icon name="plane" size={15} />}
                      >
                        Record leave
                      </Button>
                    )}
                  </div>
                  {openPsyLeave.length === 0 ? (
                    <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                      No leave recorded. Nothing is blocked out.
                    </div>
                  ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      {openPsyLeave.map((l) => (
                        <div key={l.id} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '11px 14px', borderRadius: 'var(--radius-lg)', background: 'var(--amber-50, var(--ink-50))', border: '1px solid var(--border)', flexWrap: 'wrap' }}>
                          <Icon name="plane" size={16} style={{ color: 'var(--amber-600, var(--text-muted))', flex: 'none' }} />
                          <span style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)' }}>
                            {l.starts_on === l.ends_on ? l.starts_on : `${l.starts_on} → ${l.ends_on}`}
                          </span>
                          <span style={{ flex: 1, minWidth: 0, fontSize: 12.5, color: 'var(--text-muted)' }}>
                            {l.reason || 'Away'}
                          </span>
                          {/* Recording leave never cancels what is booked. The
                              count is how the screen says so rather than
                              leaving somebody to find out. */}
                          {l.booked_during > 0 && (
                            <Badge tone="amber" size="sm">
                              {l.booked_during} session{l.booked_during === 1 ? '' : 's'} still booked
                            </Badge>
                          )}
                          {canRecordLeave && (
                            <button title="Remove this leave" onClick={() => setRemovingLeave(l)} style={iconBtn('var(--red-700)')}>
                              <Icon name="trash-2" size={14} />
                            </button>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
                {openPsyDated.length > 0 && (
                  <div>
                    <div className="racco-eyebrow" style={{ fontSize: 10, marginBottom: 8 }}>Specific dates</div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                      {openPsyDated.map((b) => (
                        <div key={b.id} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 14px', borderRadius: 'var(--radius-lg)', background: 'var(--ink-50)', border: '1px solid var(--border)' }}>
                          <Icon name="calendar" size={16} style={{ color: 'var(--blue-600)' }} />
                          <span style={{ flex: 1, fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)' }}>
                            {b.date} · {clockRange(b.start_time, b.end_time)}
                          </span>
                          <Badge tone="neutral" size="sm">{b.capacity} slot{b.capacity === 1 ? '' : 's'}</Badge>
                          {canRecordLeave && (
                            <>
                              <button title="Edit" onClick={() => openEditBlock(b)} style={iconBtn('var(--blue-600)')}><Icon name="pencil" size={14} /></button>
                              <button title="Remove" onClick={() => askRemoveBlock(b)} style={iconBtn('var(--red-700)')}><Icon name="trash-2" size={14} /></button>
                            </>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </Card>
        </>
  );
}

/* The card under the calendar: a psychologist's own windows, or one card each
   for the ISA and the staff. */
export default function AvailabilityPanel({
  blocks, leave, user, isPsych, role, combining, combineDay, setOpenPsy, openEditBlock, askRemoveBlock, openCreateBlock,
}) {
  const myBlocks = isPsych ? blocks.filter((b) => String(b.psychologist) === String(user?.id)) : blocks;

  // Admin/staff see one container per psychologist instead of a flat list of
  // every block — click a container to open that psychologist's full page.
  const psyGroups = useMemo(() => {
    if (isPsych) return [];
    const map = new Map();
    for (const b of blocks) {
      const key = String(b.psychologist);
      if (!map.has(key)) map.set(key, { id: b.psychologist, name: b.psychologist_name || 'Unassigned', blocks: [] });
      map.get(key).blocks.push(b);
    }
    return [...map.values()].sort((a, b) => a.name.localeCompare(b.name));
  }, [blocks, isPsych]);

  const daysLabel = (bs) => {
    const wd = [...new Set(bs.filter((b) => b.date == null).map((b) => b.weekday))].sort((a, b) => a - b);
    const parts = wd.map((i) => WEEKDAYS[i].slice(0, 3));
    if (bs.some((b) => b.date != null)) parts.push('Dates');
    return parts.join(' · ');
  };
  const myLeaveCount = isPsych ? leave.filter((l) => String(l.psychologist) === String(user?.id)).length : 0;

  return (
      <Card
        eyebrow={isPsych ? 'Your availability' : 'Psychologist availability'} title="Availability blocks" padding="20px"
        actions={(
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {isPsych && (
              // Leave lives on the availability page, which only the ISA could
              // open: a psychologist could not record, or even see, their own.
              <Button variant="secondary" size="sm" iconLeft={<Icon name="plane" size={15} />}
                onClick={() => setOpenPsy({ id: user.id, name: user.fullname || 'You' })}>
                Away &amp; leave{myLeaveCount ? ` (${myLeaveCount})` : ''}
              </Button>
            )}
            {MANAGES_AVAILABILITY.includes(role) && (
              <Button variant="secondary" size="sm" onClick={openCreateBlock} iconLeft={<Icon name="clock" size={15} />}>Add availability</Button>
            )}
          </div>
        )}
      >
        {myBlocks.length === 0 ? (
          <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>
            {isPsych ? 'No availability yet — add the times you accept bookings.' : 'No availability blocks defined yet.'}
          </div>
        ) : isPsych ? (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <CombineNotice days={crowdedDays(myBlocks)} onCombine={combineDay} busy={combining} />
            {myBlocks.map((b) => (
              <div key={b.id} style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '10px 14px', borderRadius: 'var(--radius-lg)', background: 'var(--ink-50)', border: '1px solid var(--border)' }}>
                <Icon name="clock" size={16} style={{ color: 'var(--blue-600)' }} />
                <div style={{ flex: 1 }}>
                  <span style={{ fontWeight: 700, fontSize: 13.5, color: 'var(--text-strong)' }}>
                    {blockDay(b)} · {clockRange(b.start_time, b.end_time)}
                  </span>
                </div>
                <Badge tone="neutral" size="sm">{b.capacity} slot{b.capacity === 1 ? '' : 's'}</Badge>
                <button title="Edit" onClick={() => openEditBlock(b)} style={iconBtn('var(--blue-600)')}><Icon name="pencil" size={14} /></button>
                <button title="Remove" onClick={() => askRemoveBlock(b)} style={iconBtn('var(--red-700)')}><Icon name="trash-2" size={14} /></button>
              </div>
            ))}
          </div>
        ) : (
          <>
            <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginBottom: 12 }}>
              Grouped per psychologist — open a card to see and manage their full schedule.
            </div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 12 }}>
              {psyGroups.map((g) => (
                <div key={g.id} role="button" tabIndex={0} className="racco-btn"
                  onClick={() => setOpenPsy({ id: g.id, name: g.name })}
                  onKeyDown={(ev) => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); setOpenPsy({ id: g.id, name: g.name }); } }}
                  {...hoverLift()}
                  style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '14px 16px', borderRadius: 'var(--radius-lg)', border: '1px solid var(--border)', background: 'var(--surface)', boxShadow: 'var(--shadow-xs)', cursor: 'pointer', transition: 'var(--transition-base)' }}>
                  <UserAvatar userId={g.id} name={g.name} tone="brand" />
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontWeight: 700, fontSize: 14, color: 'var(--text-strong)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{g.name}</div>
                    <div style={{ fontSize: 11.5, color: 'var(--text-muted)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {g.blocks.length} block{g.blocks.length === 1 ? '' : 's'}{daysLabel(g.blocks) ? ` · ${daysLabel(g.blocks)}` : ''}
                    </div>
                  </div>
                  <Icon name="chevron-right" size={16} style={{ color: 'var(--text-faint)' }} />
                </div>
              ))}
            </div>
          </>
        )}
      </Card>
  );
}

/* The two "are you sure" dialogs for removing leave and removing windows. */
export function RemoveDialogs({
  removingLeave, setRemovingLeave, removing, setRemoving, load,
}) {
  const toast = useToast();
  const removeLeave = async () => {
    if (!removingLeave) return;
    try {
      await api.delete(`/unavailability/${removingLeave.id}/`);
      toast.success('Leave removed');
      setRemovingLeave(null); load();
    } catch {
      toast.error('Could not remove the leave.');
      setRemovingLeave(null);
    }
  };

  const removePattern = async () => {
    if (!removing) return;
    try {
      await Promise.all(removing.blocks.map((b) => api.delete(`/availability/${b.id}/`)));
      toast.success(removing.blocks.length === 1
        ? 'Availability removed'
        : `Removed ${removing.blocks.length} windows`);
      setRemoving(null); load();
    } catch {
      toast.error('Could not remove the availability.');
      setRemoving(null);
    }
  };

  return (
    <>
      {removingLeave && (
        <ConfirmDialog
          onClose={() => setRemovingLeave(null)}
          onConfirm={removeLeave}
          tone="danger"
          icon={<Icon name="trash-2" size={19} />}
          title="Remove this leave?"
          description={removingLeave.starts_on === removingLeave.ends_on
            ? `${removingLeave.starts_on} becomes bookable again.`
            : `${removingLeave.starts_on} to ${removingLeave.ends_on} becomes bookable again.`}
          confirmLabel="Remove it" cancelLabel="Keep it"
        />
      )}

      {removing && (
        <ConfirmDialog
          onClose={() => setRemoving(null)}
          onConfirm={removePattern}
          tone={removing.booked > 0 ? 'warning' : 'danger'}
          icon={<Icon name={removing.booked > 0 ? 'alert-triangle' : 'trash-2'} size={19} />}
          title={removing.blocks.length > 1
            ? `Remove ${clockRange(removing.start, removing.end)} from ${removing.blocks.length} days?`
            : `Remove ${clockRange(removing.start, removing.end)}?`}
          description={removing.date
            ? `The one-off window on ${removing.date}.`
            : removing.days.length
              ? `It runs on ${removing.days.map((d) => WEEKDAYS[d]).join(', ')}.`
              : undefined}
          confirmLabel={removing.blocks.length > 1 ? 'Remove them' : 'Remove it'}
          cancelLabel="Keep it"
        >
          {removing.booked > 0 ? (
            <Alert tone="amber" icon={<Icon name="calendar" size={17} />}>
              <strong>{removing.booked}</strong> upcoming session
              {removing.booked === 1 ? ' is' : 's are'} already booked inside this
              window. Removing it does <strong>not</strong> cancel
              {removing.booked === 1 ? ' it' : ' them'} &mdash; those were agreed
              with somebody. It only stops new bookings being taken here.
            </Alert>
          ) : (
            <div style={{ fontSize: 12.5, color: 'var(--text-muted)', lineHeight: 1.6 }}>
              Nothing is booked inside it, so nothing is affected but future bookings.
            </div>
          )}
        </ConfirmDialog>
      )}
    </>
  );
}
