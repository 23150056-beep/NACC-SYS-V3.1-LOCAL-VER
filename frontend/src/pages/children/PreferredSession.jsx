import { useEffect, useState } from 'react';
import { Button, Select } from '../../ui';
import BookingMonth from '../schedule/MonthSlots';
import { useMonthSlots } from '../schedule/monthSlots';
import { DURATIONS } from '../../utils/child';
import { clock, dayAndTime } from '../../utils/time';

/* "Preferred first session (optional)" on the Assignment step.
 *
 * A wish, not a booking: the psychologist sees it on the request and can book
 * it with one press once they accept. It is read from that psychologist's own
 * month (GET /availability/month/), so only times they could take are offered;
 * the booking rules run again when it is really booked. For a new record there
 * is no child yet, so the month is asked for the psychologist alone.
 *
 * The form holds the answer as `preferred_start` ('YYYY-MM-DDTHH:MM:00', local
 * wall-clock) and `preferred_duration`; nothing here writes anything else.
 */
export default function PreferredSession({ psychologist, psychologistName, childId = null, start, duration, onChange }) {
  const [open, setOpen] = useState(!!start);
  const [day, setDay] = useState(start ? start.slice(0, 10) : '');
  const time = start ? start.slice(11, 16) : '';
  const length = duration || 60;

  const month = useMonthSlots({ psychologist, child: childId || undefined, duration: length, date: day || undefined, open });
  const [kept, setKept] = useState(null);
  const inThisMonth = month.data?.days?.find((d) => d.date === day) || null;
  useEffect(() => { if (inThisMonth) setKept(inThisMonth); }, [inThisMonth]);
  const dayInfo = inThisMonth || (kept && kept.date === day ? kept : null);

  // A time the answer no longer offers (another length, a refreshed month) is dropped.
  useEffect(() => {
    if (time && inThisMonth && !inThisMonth.slots.some((s) => s.start === time)) {
      onChange({ start: '', duration: length });
    }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inThisMonth, time]);

  const clear = () => { setDay(''); setKept(null); setOpen(false); onChange({ start: '', duration: 60 }); };

  if (!open) {
    return (
      <div style={{ marginTop: 10 }}>
        <Button type="button" variant="secondary" size="sm" onClick={() => setOpen(true)}>
          Preferred first session (optional)
        </Button>
      </div>
    );
  }

  return (
    <div role="group" aria-labelledby="preferred-first-label" style={{ marginTop: 10, border: '1px solid var(--border)', borderRadius: 'var(--radius-lg)', padding: 12, background: 'var(--surface)', display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
        <span id="preferred-first-label" style={{ fontWeight: 700, fontSize: 'var(--text-sm)', color: 'var(--text-strong)' }}>
          Preferred first session (optional){psychologistName ? ` · ${psychologistName}` : ''}
        </span>
        <Button type="button" variant="ghost" size="sm" onClick={clear}>Clear</Button>
      </div>
      <span style={{ fontSize: 'var(--text-xs)', color: 'var(--text-muted)' }}>
        They will see this time and can book it with one press when they accept. Nothing is booked until then.
      </span>
      <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5, color: 'var(--text-strong)', fontWeight: 600 }}>
        Length
        <Select aria-label="Length of the first session" value={length} onChange={(e) => onChange({ start: '', duration: Number(e.target.value) })} style={{ maxWidth: 160 }}>
          {DURATIONS.map((d) => <option key={d.v} value={d.v}>{d.label}</option>)}
        </Select>
      </label>
      <BookingMonth
        month={month.month} first={month.first} last={month.last} onMonth={month.setMonth}
        data={month.data} busy={month.busy} error={month.error} onRetry={month.refresh}
        date={day}
        onPick={(iso) => { setDay(iso); if (iso !== day) onChange({ start: '', duration: length }); }}
      />
      {day && (
        !dayInfo ? (
          <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>Checking that day&hellip;</div>
        ) : dayInfo.slots.length ? (
          <div role="group" aria-label="Open times" style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {dayInfo.slots.map((s) => {
              const on = time === s.start;
              return (
                <button
                  key={s.start} type="button" aria-pressed={on} title={`${clock(s.start)} to ${clock(s.end)}`}
                  onClick={() => onChange({ start: `${day}T${s.start}:00`, duration: length })}
                  style={{ padding: '7px 12px', borderRadius: 'var(--radius-control)', border: `1px solid ${on ? 'var(--blue-600)' : 'var(--border)'}`, background: on ? 'var(--blue-600)' : 'var(--surface)', color: on ? '#fff' : 'var(--text-strong)', fontFamily: 'var(--font-sans)', fontWeight: 700, fontSize: 12.5, cursor: 'pointer', minWidth: 66 }}
                >
                  {clock(s.start)}
                </button>
              );
            })}
          </div>
        ) : (
          <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No open times that day.</div>
        )
      )}
      <div role="status" style={{ fontSize: 12.5, fontWeight: 700, color: 'var(--text-strong)' }}>
        {start ? `Preferred: ${dayAndTime(start)}` : ''}
      </div>
    </div>
  );
}
