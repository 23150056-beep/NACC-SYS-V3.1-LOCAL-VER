import { useEffect, useMemo, useRef, useState } from 'react';
import { format, parse } from 'date-fns';
import api from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { useConfirm, useNotice } from '../../context/ConfirmContext';
import { clock, exactDate, weekdayDate } from '../../utils/time';
import { SESSION_MINUTES } from '../../utils/child';
import { firstError } from '../../utils/errors';
import { Alert, Button, Drawer, FormField, Icon, Input, Select } from '../../ui';
import BookingMonth from './MonthSlots';
import { spokenDays, useMonthSlots } from './monthSlots';
import { usePsychologistPicker, pickerOption } from './psychologistPicker';
import { PURPOSES, SLOT_EMPTY, workingWeekdays } from './scheduleHelpers';

/* The booking form: a Drawer below 1100px, and the same body inside the
   Calendar's side panel from 1100px (`inPanel`). It is always mounted
   below 1100; with no booking it draws nothing and asks nothing. */
export default function BookingForm({
  booking, setBooking, error, setError, once, saving, load, setSel, tellIfNoText,
  childList, psychologists, blocks, isPsych, user, inPanel = false,
  openKey = 0, discardRef = null, returnFocus = null,
}) {
  const toast = useToast();
  const confirm = useConfirm();
  const notice = useNotice();
  const children = childList;
  // The dates a repeating booking would take, as the server checked them.
  const [series, setSeries] = useState(null);
  // The openings for the psychologist actually chosen, on the day actually
  // chosen, at the length the booking carries (an hour, or the moved
  // appointment's own). The old version asked about the
  // child's ASSIGNED psychologist regardless of who was picked in the form,
  // so booking anyone else showed somebody else's free time.
  useEffect(() => {
    if (!booking?.child || booking.psychologist || isPsych) return;
    const c = children.find((x) => String(x.id) === String(booking.child));
    if (c?.psychologist) setBooking((b) => ({ ...b, psychologist: String(c.psychologist) }));
  }, [booking?.child, booking?.psychologist, children, isPsych, setBooking]);

  const bookingPsy = booking?.psychologist || (isPsych ? user?.id : '');
  const bookingWorkingDays = useMemo(
    () => (bookingPsy ? workingWeekdays(blocks, bookingPsy) : []),
    [blocks, bookingPsy],
  );
  const bookingDate = booking?.date;
  const bookingDuration = booking?.duration;
  const bookingChild = booking?.child;
  const movingId = booking?.id;
  const month = useMonthSlots({
    psychologist: bookingPsy, child: bookingChild, duration: bookingDuration || SESSION_MINUTES,
    exclude: movingId, date: bookingDate, open: !!booking,
  });
  const monthData = month.data;
  const picker = usePsychologistPicker({
    child: bookingChild, duration: bookingDuration || SESSION_MINUTES, day: bookingDate,
    exclude: movingId, open: !!booking && !isPsych,
  });
  // The chosen day's times, kept when somebody pages to another month and
  // back (or just peeks), so a look at December does not lose the pick.
  const [pickedDay, setPickedDay] = useState(null);
  const dayInThisMonth = monthData?.days?.find((d) => d.date === bookingDate) || null;
  const askedFor = `${bookingPsy}|${bookingChild || ''}|${bookingDuration || 60}|${movingId || ''}`;
  useEffect(() => {
    if (dayInThisMonth) setPickedDay({ askedFor, day: dayInThisMonth });
  }, [dayInThisMonth, askedFor]);
  // Only what was read for the same psychologist, child and length.
  const dayInfo = dayInThisMonth
    || (pickedDay?.askedFor === askedFor && pickedDay.day.date === bookingDate ? pickedDay.day : null);
  // Anything the dates were checked for changing makes the check stale.
  const seriesKey = booking
    ? [booking.child, booking.psychologist, booking.date, booking.time, booking.purpose, booking.every, booking.count].join('|')
    : '';
  useEffect(() => { setSeries(null); }, [seriesKey]);
  const repeating = !!booking && !booking.id && !!booking.every && booking.every !== '0';
  const okDates = series ? series.filter((x) => x.ok).length : 0;
  const [droppedDay, setDroppedDay] = useState('');   // a day that came with the drawer and was not open
  const bookingError = useRef(null);
  // A different psychologist, child, length or moved appointment is a new
  // question: the old time was offered for the old one, and the old "not open"
  // note was about it. The day stays - the effect below judges it once the new
  // answer arrives. Every way of opening the drawer starts with no time.
  const lastAsked = useRef(askedFor);
  useEffect(() => {
    if (lastAsked.current === askedFor) return;
    lastAsked.current = askedFor;
    setDroppedDay('');
    setBooking((b) => (b && b.time ? { ...b, time: '' } : b));
  }, [askedFor, setBooking]);
  // A chosen day that is no longer open, or a time no longer offered, is
  // cleared as soon as the month answers again (a different child, length or
  // psychologist, or a refused booking), so the form never keeps a pick the
  // server would turn down.
  useEffect(() => {
    // Only the month the chosen day belongs to can say it is no longer open.
    if (!monthData || !bookingDate || monthData.month !== bookingDate.slice(0, 7)) return;
    const day = monthData.days.find((d) => d.date === bookingDate);
    if (!day || day.state !== 'open') {
      setDroppedDay(`${format(parse(bookingDate, 'yyyy-MM-dd', new Date()), 'MMM d')} is not open for ${monthData.psychologist}.`);
    }
    setBooking((b) => {
      if (!b || b.date !== bookingDate) return b;
      if (!day || day.state !== 'open') {
        return { ...b, date: '', time: '' };
      }
      if (b.time && !day.slots.some((s) => s.start === b.time)) return { ...b, time: '' };
      return b;
    });
  }, [monthData, bookingDate, setBooking]);
  // A refusal sits at the foot of a drawer the month has made tall: bring it
  // into view, or pressing Book seems to do nothing.
  useEffect(() => {
    if (error && booking) bookingError.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' });
  }, [error, booking]);
  useEffect(() => { if (!booking) setDroppedDay(''); }, [booking]);

  // The soonest times, so a day need not be hunted for. From next-slots when
  // the psychologist is the child's own (it only answers for them); otherwise
  // from the month on screen, which is the same booking rule.
  const [soonTick, setSoonTick] = useState(0);
  const [soon, setSoon] = useState({ key: '', slots: [] });
  const childRow = children.find((x) => String(x.id) === String(bookingChild));
  const ownChild = !!childRow && !movingId && String(childRow.psychologist) === String(bookingPsy)
    && (bookingDuration || SESSION_MINUTES) === SESSION_MINUTES;
  const soonKey = ownChild ? `${bookingChild}|${bookingPsy}|${soonTick}` : '';
  useEffect(() => {
    if (!soonKey) return undefined;
    let live = true;
    api.get(`/availability/next-slots/?child=${bookingChild}`)
      .then((r) => { if (live) setSoon({ key: soonKey, slots: r.data.slots || [] }); })
      .catch(() => { if (live) setSoon({ key: soonKey, slots: [] }); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [soonKey]);
  const fromMonth = () => {
    const out = [];
    for (const d of monthData?.days || []) {
      if (d.state !== 'open') continue;
      let until = '';
      let n = 0;
      for (const slot of d.slots) {
        if (n >= 2 || slot.start < until) continue;
        out.push({ date: d.date, ...slot });
        until = slot.end; n += 1;
        if (out.length >= 4) return out;
      }
    }
    return out;
  };
  const soonest = !bookingChild || !bookingPsy || monthData?.blocked ? []
    : ownChild ? (soon.key === soonKey ? soon.slots.slice(0, 4) : []) : fromMonth();
  const timeRef = useRef(null);
  const pickSlot = (slot) => {
    setDroppedDay('');
    month.setMonth(slot.date.slice(0, 7));
    setBooking((b) => ({ ...b, date: slot.date, time: slot.start }));
  };
  // A day picked in the month is followed by its times; bring them up.
  const scrollToTime = () => setTimeout(() => timeRef.current?.scrollIntoView?.({ block: 'nearest', behavior: 'smooth' }), 50);

  // What is still missing, in words. The button stays focusable and says it
  // here, in a toast, when pressed; it used to be `disabled` and said nothing.
  const missing = !booking ? ''
    : !booking.child ? 'Choose a child'
      : (!isPsych && !booking.psychologist) ? 'Choose a psychologist'
        : !booking.date ? 'Choose a day'
          : !dayInfo ? 'Checking that day…'
            : !booking.time ? 'Choose a time'
              : (series && !okDates) ? 'None of those dates can be booked' : '';
  const book = (e) => {
    e.preventDefault();
    if (saving) return undefined;
    if (missing) { toast.info(missing); return undefined; }
    return once(() => bookIt());
  };
  const bookIt = async () => {
    setError('');
    const payload = {
      child: booking.child, psychologist: booking.psychologist || undefined,
      start: `${booking.date}T${booking.time}:00`,
      duration_minutes: booking.duration || SESSION_MINUTES,
      purpose: booking.purpose, notes: booking.notes || '',
    };
    if (booking.pre_assessment && !booking.id) payload.pre_assessment = Number(booking.pre_assessment);
    if (repeating) return bookSeries(payload);
    const who = booking.id ? booking.label
      : children.find((c) => String(c.id) === String(booking.child))?.fullname;
    if (!(await confirm({
      description: booking.id
        ? `This moves ${who || 'the child'}'s appointment to the new time.`
        : `This books an appointment for ${who || 'the child'}.`,
      confirmLabel: booking.id ? 'Yes, move it' : 'Yes, book it',
      details: [['Child', who], ['Date', weekdayDate(booking.date)], ['Time', clock(booking.time)],
        ['Purpose', PURPOSES.find((p) => p.v === booking.purpose)?.label]],
    }))) return;
    try {
      // Moving one is the same form and the same rules, so it is the same
      // handler — only the verb differs. Cancel-and-rebook was the previous
      // answer, and it threw away who booked it and when.
      let answer;
      if (booking.id) {
        answer = await api.patch(`/appointments/${booking.id}/`, payload);
        toast.success('Appointment moved');
      } else {
        answer = await api.post('/appointments/', payload);
        toast.success('Appointment booked');
      }
      tellIfNoText(answer.data);
      setBooking(null); setSel(null); load();
    } catch (err) {
      setError(firstError(err.response?.data));
      // Whatever was just refused must stop being offered.
      if ([400, 409].includes(err.response?.status)) { month.refresh(); picker.refresh(); setSoonTick((t) => t + 1); }
    }
  };

  /* A repeating booking: first the dates are checked one by one (dry run, the
     same rule a single booking meets), then, once the person has read the list,
     the ones that can be booked are. */
  const seriesRefusal = (data) => {
    const dates = (data?.sessions || []).flatMap((x) => (x.errors || []).map((e) => `${exactDate(x.start)}: ${e}`));
    return [firstError(data), ...dates].filter(Boolean).join(' ');
  };
  const bookSeries = async (payload) => {
    const body = { ...payload, every_weeks: Number(booking.every), count: Number(booking.count || 4) };
    if (!series) {
      try {
        const { data } = await api.post('/appointments/series/', { ...body, dry_run: true });
        setSeries(data.sessions || []);
      } catch (err) {
        setError(seriesRefusal(err.response?.data));
        if ([400, 409].includes(err.response?.status)) month.refresh();
      }
      return;
    }
    const ok = series.filter((x) => x.ok);
    const who = children.find((c) => String(c.id) === String(booking.child))?.fullname;
    if (!(await confirm({
      description: `This books ${ok.length} session${ok.length === 1 ? '' : 's'} for ${who || 'the child'}.`
        + (ok.length < series.length ? ' The dates that cannot be booked are left out.' : ''),
      confirmLabel: `Yes, book ${ok.length}`,
      details: [['Child', who], ['Repeats', booking.every === '1' ? 'Every week' : 'Every 2 weeks'],
        ['First', exactDate(ok[0]?.start)], ['Purpose', PURPOSES.find((p) => p.v === booking.purpose)?.label]],
    }))) return;
    try {
      const { data } = await api.post('/appointments/series/', { ...body, dry_run: false });
      tellIfNoText(data);
      const booked = data.booked || [];
      const skipped = data.skipped || [];
      setBooking(null); setSel(null); setSeries(null); load();
      await notice({
        title: booked.length === 1 ? 'Session booked' : 'Sessions booked',
        icon: 'calendar',
        description: `${booked.length} session${booked.length === 1 ? '' : 's'} booked for ${who || 'the child'}`
          + (skipped.length ? `; ${skipped.length} date${skipped.length === 1 ? ' was' : 's were'} left out.` : '.'),
        details: [
          ...booked.map((a, i) => [i === 0 ? 'Booked' : '', exactDate(a.start)]),
          ...skipped.map((x, i) => [i === 0 ? 'Left out' : '', `${exactDate(x.start)} - ${(x.errors || []).join(' ')}`]),
        ],
      });
    } catch (err) {
      setError(seriesRefusal(err.response?.data));
      if ([400, 409].includes(err.response?.status)) { month.refresh(); setSeries(null); }
    }
  };

  /* Asked before the panel closes, or is replaced by another opening, with
     something changed from what it opened with: child, day, time, purpose or
     notes. The psychologist is left out - picking a child fills it in. The
     opening values are taken during render, once per opening (`openKey`). */
  const snap = useRef({ key: null, values: null });
  if (!booking) snap.current = { key: null, values: null };
  else if (snap.current.key !== openKey) snap.current = { key: openKey, values: booking };
  const was = snap.current.values;
  const dirty = !!booking && !!was && ['child', 'date', 'time', 'purpose', 'notes', 'every']
    .some((k) => (booking[k] ?? '') !== (was[k] ?? ''));
  const headingRef = useRef(null);
  // The panel is not a dialog, so focus is kept by hand: onto the heading on
  // each opening, and back to where the person came from when the form goes.
  useEffect(() => {
    if (!inPanel || !booking) return;
    headingRef.current?.focus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inPanel, openKey, !!booking]);
  useEffect(() => {
    if (!inPanel || !booking) return undefined;
    const opener = document.activeElement;
    return () => {
      const find = () => {
        const marked = returnFocus?.current
          ? document.querySelector(`[data-return-focus="${returnFocus.current}"]`) : null;
        return marked || (opener && opener.isConnected && opener !== document.body ? opener : null);
      };
      const focusIt = () => {
        const t = find() || document.querySelector('[data-schedule-book]');
        t?.focus?.();
      };
      focusIt();
      // The Needs list re-renders after a booking and its row may go: look
      // again once the list has settled, only if focus was lost to the page.
      setTimeout(() => {
        if (!document.activeElement || document.activeElement === document.body) focusIt();
      }, 300);
    };
    // Once per opening of the panel, not on every keystroke.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inPanel, !!booking]);
  const askDiscard = async () => !dirty || !!(await confirm({
    description: 'Close without saving? What you chose here will be lost.',
    confirmLabel: 'Yes, close it',
  }));
  if (discardRef) discardRef.current = inPanel ? askDiscard : null;
  const closer = useRef(null);
  const closePanel = async () => {
    if (!(await askDiscard())) return;
    setBooking(null);
  };
  closer.current = closePanel;

  if (!booking) return null;
  // A psychologist who is not in the picker (not yet verified) still holds
  // the child: name them so the select does not read blank.
  const heldBy = children.find((x) => String(x.id) === String(booking.child));
  const unlistedName = (heldBy && String(heldBy.psychologist) === String(booking.psychologist) && heldBy.psychologist_name) || 'Psychologist';
  const title = booking.id ? 'Move appointment' : 'Book appointment';
  const footer = (

            // Says what is still missing rather than sitting there grey.
            <Button
              type="submit" variant="primary" fullWidth
              aria-disabled={saving || !!missing}
              title={missing || (booking.id ? 'Move it' : 'Book it')}
              iconLeft={<Icon name="calendar" size={16} />}
            >
              {repeating
                ? (series ? `Book ${okDates} session${okDates === 1 ? '' : 's'}` : `Check ${booking.count || 4} dates`)
                : booking.time ? `${booking.id ? 'Move to' : 'Book'} ${clock(booking.time)}` : (booking.id ? 'Move' : 'Book')}
            </Button>
  );
  const body = (
    <>
          <div ref={bookingError} role="alert">{error && <Alert tone="danger" icon={<Icon name="alert-triangle" size={18} />}>{String(error)}</Alert>}</div>
          {booking.id ? (
            <FormField label="Child">
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '10px 13px', borderRadius: 'var(--radius-md)', background: 'var(--ink-50)', border: '1px solid var(--border)', color: 'var(--text-strong)', fontWeight: 700, fontSize: 14 }}>
                {booking.label}
                <Icon name="lock" size={13} style={{ color: 'var(--text-faint)', marginLeft: 'auto' }} />
              </div>
            </FormField>
          ) : (
          <FormField label="Child" required>
            <Select value={booking.child} onChange={(e) => {
              const childId = e.target.value;
              const c = children.find((x) => String(x.id) === childId);
              setBooking({ ...booking, child: childId, psychologist: booking.psychologist || (c?.psychologist ?? '') });
            }}>
              <option value="">— Select child —</option>
              {children.map((c) => <option key={c.id} value={c.id}>{c.fullname}</option>)}
            </Select>
          </FormField>
          )}
          {!isPsych && (
            <FormField
              label="Psychologist" required
              hint={(() => {
                const chosen = picker.rows.get(String(booking.psychologist));
                if (chosen && chosen.state !== 'open') return picker.onDay
                  ? `${chosen.label}. Pick another psychologist or another day.`
                  : `${chosen.label}. Pick another psychologist.`;
                const greyed = psychologists.some((p) => pickerOption(p, picker.rows, booking.psychologist).disabled);
                return greyed
                  ? (picker.onDay
                    ? 'Greyed out: no open time on that day. Bookings must fall inside their availability.'
                    : 'Greyed out: no open time in the next 12 months. Bookings must fall inside their availability.')
                  : 'Bookings must fall inside their availability.';
              })()}
            >
              <Select value={booking.psychologist} onChange={(e) => setBooking({ ...booking, psychologist: e.target.value })}>
                <option value="">— Select psychologist —</option>
                {booking.psychologist && !psychologists.some((p) => String(p.id) === String(booking.psychologist)) && (
                  <option value={booking.psychologist}>{unlistedName} (not offered for booking)</option>
                )}
                {psychologists.map((p) => {
                  const opt = pickerOption(p, picker.rows, booking.psychologist);
                  return <option key={p.id} value={p.id} disabled={opt.disabled}>{opt.text}</option>;
                })}
              </Select>
            </FormField>
          )}
          {soonest.length > 0 && (
            <FormField label={ownChild || month.month === month.first ? 'Soonest open' : `Soonest open in ${format(parse(month.month, 'yyyy-MM', new Date()), 'MMMM')}`}>
              <div className="racco-soon" role="group" aria-label="Soonest open times">
                {soonest.map((x) => {
                  const on = booking.date === x.date && booking.time === x.start;
                  return (
                    <Button key={`${x.date}-${x.start}`} type="button" size="sm" variant={on ? 'primary' : 'secondary'} aria-pressed={on} onClick={() => pickSlot(x)}>
                      {weekdayDate(x.date).replace(/, \d{4}$/, '')}, {clock(x.start)}
                    </Button>
                  );
                })}
              </div>
            </FormField>
          )}
          <FormField
            label="Day" required
            hint={bookingPsy && (monthData?.works || bookingWorkingDays).length
              ? `Works ${spokenDays(monthData?.works || bookingWorkingDays)}. Pick a day with open times.`
              : undefined}
          >
            {!bookingPsy ? (
              <div style={SLOT_EMPTY}>Choose a psychologist to see their open days.</div>
            ) : (
              <BookingMonth
                month={month.month} first={month.first} last={month.last}
                onMonth={(m) => { setDroppedDay(''); month.setMonth(m); }}
                data={monthData} busy={month.busy} error={month.error} onRetry={month.refresh}
                date={booking.date}
                onPick={(iso) => { setDroppedDay(''); setBooking((b) => ({ ...b, date: iso, time: '' })); scrollToTime(); }}
              />
            )}
            {/* Always in the page, so a sentence put into it is announced. */}
            <div role="status" style={{ marginTop: droppedDay ? 8 : 0, fontSize: 12, color: 'var(--text-muted)' }}>{droppedDay}</div>
          </FormField>

          {/* The time is chosen, not typed. Every option here comes from the
              month answer, which runs the same check the booking endpoint
              runs, so a slot on this grid cannot come back refused. */}
          <div ref={timeRef} className="racco-time-field">
          <FormField label="Time" required>
            {(!bookingPsy || !booking.date) ? (
              <div style={SLOT_EMPTY}>
                Choose {isPsych ? 'a day' : 'a psychologist and a day'} to see open times.
              </div>
            ) : !dayInfo ? (
              <div style={SLOT_EMPTY}>Checking that day&hellip;</div>
            ) : dayInfo.slots.length ? (
              <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {dayInfo.slots.map((s) => {
                  const on = booking.time === s.start;
                  return (
                    <button
                      key={s.start} type="button" aria-pressed={on}
                      title={`${clock(s.start)} to ${clock(s.end)}`}
                      onClick={() => setBooking({ ...booking, time: s.start })}
                      style={{
                        padding: '7px 12px', borderRadius: 'var(--radius-control)',
                        border: `1px solid ${on ? 'var(--blue-600)' : 'var(--border)'}`,
                        background: on ? 'var(--fill-brand, var(--blue-600))' : 'var(--surface)',
                        color: on ? '#fff' : 'var(--text-strong)',
                        fontFamily: 'var(--font-sans)', fontWeight: 700,
                        fontSize: 12.5, cursor: 'pointer', minWidth: 66,
                      }}
                    >
                      {clock(s.start)}
                    </button>
                  );
                })}
              </div>
            ) : (
              <Alert tone="warning" icon={<Icon name="calendar" size={17} />}>
                No open times that day.
              </Alert>
            )}
          </FormField>
          </div>
          {/* No length to pick: a new session is the standard hour, and a
              moved one keeps its own (booking.duration). */}
          <FormField label="Purpose">
            <Select value={booking.purpose} onChange={(e) => setBooking({ ...booking, purpose: e.target.value })}>
              {PURPOSES.map((p) => <option key={p.v} value={p.v}>{p.label}</option>)}
            </Select>
          </FormField>

          {!booking.id && (
            <>
              <div style={{ display: 'grid', gridTemplateColumns: repeating ? '1fr 1fr' : '1fr', gap: 12 }}>
                <FormField label="Repeat">
                  <Select value={booking.every || '0'} onChange={(e) => setBooking({ ...booking, every: e.target.value })}>
                    <option value="0">Does not repeat</option>
                    <option value="1">Every week</option>
                    <option value="2">Every 2 weeks</option>
                  </Select>
                </FormField>
                {repeating && (
                  <FormField label="Number of sessions">
                    <Select value={booking.count || 4} onChange={(e) => setBooking({ ...booking, count: Number(e.target.value) })}>
                      {Array.from({ length: 11 }, (_, i) => i + 2).map((n) => <option key={n} value={n}>{n}</option>)}
                    </Select>
                  </FormField>
                )}
              </div>
              {repeating && !series && (
                <p style={{ fontSize: 12.5, color: 'var(--text-muted)', margin: 0 }}>
                  Pick the first day and time above. Each date is then checked before anything is booked.
                </p>
              )}
              {repeating && series && (
                <div role="list" aria-label="The dates, as checked" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {series.map((x) => (
                    <div key={x.start} role="listitem" style={{ display: 'flex', gap: 10, justifyContent: 'space-between', alignItems: 'baseline', padding: '8px 10px', borderRadius: 'var(--radius-md)', border: '1px solid var(--border)', background: x.ok ? 'var(--surface)' : 'var(--amber-50)' }}>
                      <span style={{ fontWeight: 700, fontSize: 13, color: 'var(--text-strong)' }}>{exactDate(x.start)}</span>
                      <span style={{ fontSize: 12.5, textAlign: 'right', color: x.ok ? 'var(--success-600)' : 'var(--text-body)' }}>
                        {x.ok ? 'Can be booked' : (x.errors || []).join(' ')}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
          <FormField label="Notes">
            <Input value={booking.notes} onChange={(e) => setBooking({ ...booking, notes: e.target.value })} />
          </FormField>
    </>
  );
  if (inPanel) {
    return (
      <form
        onSubmit={book} className="racco-form-panel" aria-labelledby="racco-panel-book-h"
        onKeyDown={(e) => { if (e.key === 'Escape' && !e.defaultPrevented) { e.preventDefault(); e.stopPropagation(); closer.current(); } }}
      >
        <div className="racco-form-panel-head">
          <h2 id="racco-panel-book-h" ref={headingRef} tabIndex={-1} className="racco-panel-h">{booking.id ? 'Move appointment' : 'Book'}</h2>
          <Button type="button" variant="ghost" size="sm" onClick={closePanel} iconLeft={<Icon name="x" size={15} />}>Close</Button>
        </div>
        {body}
        <div className="racco-form-panel-foot">{footer}</div>
      </form>
    );
  }
  return (
    <Drawer as="form" onSubmit={book} width={420} title={title} onClose={() => setBooking(null)} footer={footer}>
      {body}
    </Drawer>
  );
}
