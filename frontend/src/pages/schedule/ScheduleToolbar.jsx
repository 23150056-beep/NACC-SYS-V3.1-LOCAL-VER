import { Button, Icon, PageHeader, Select } from '../../ui';
import { STATUS_COLOR, AWAY_STRIPES } from './scheduleHelpers';

const CHIP = {
  display: 'inline-flex', alignItems: 'center', gap: 5, fontWeight: 700, fontSize: 11.5,
  color: 'var(--text-body)', background: 'var(--surface)', border: '1px solid var(--border)',
  borderRadius: 999, padding: '4px 8px', cursor: 'pointer', fontFamily: 'inherit',
};
const CHIP_ON = { background: 'var(--ink-100)', borderColor: 'var(--ink-400)' };

export default function ScheduleToolbar({
  isPsych, psychologists, calPsy, setCalPsy, canBook, openBooking,
  hiddenStatuses, toggleStatus, canFilterMine, onlyMine, setOnlyMine,
}) {
  return (
    <PageHeader title="Calendar &amp; booking" subtitle="Appointments and psychologist availability">
      {/* Four psychologists' diaries drawn on top of each other is not a
          calendar anybody can read. A psychologist already sees only their
          own, so this is for the people looking at everybody's. */}
      {!isPsych && psychologists.length > 1 && (
        <Select
          value={calPsy} onChange={(e) => setCalPsy(e.target.value)}
          style={{ width: 250, maxWidth: '100%' }} aria-label="Show one psychologist"
        >
          <option value="">Everyone&rsquo;s calendar</option>
          {psychologists.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </Select>
      )}
      <div role="group" aria-label="Show sessions by status" style={{ display: 'flex', gap: 4, alignItems: 'center', flexWrap: 'wrap' }}>
        {Object.entries(STATUS_COLOR).map(([k, color]) => {
          const shown = !hiddenStatuses.has(k);
          return (
            <button
              key={k} type="button" aria-pressed={shown} onClick={() => toggleStatus(k)}
              className="racco-btn" style={{ ...CHIP, ...(shown ? CHIP_ON : { borderStyle: 'dashed', textDecoration: 'line-through' }) }}
            >
              <span style={{ width: 9, height: 9, borderRadius: 3, background: color }} />{k.replace('_', '-')}
            </button>
          );
        })}
        {canFilterMine && (
          <button
            type="button" aria-pressed={onlyMine} onClick={() => setOnlyMine(!onlyMine)}
            className="racco-btn" style={{ ...CHIP, ...(onlyMine ? CHIP_ON : {}) }}
          >
            Only my children
          </button>
        )}
        <span style={{ ...CHIP, cursor: 'default' }}>
          <span style={{ width: 9, height: 9, borderRadius: 3, background: AWAY_STRIPES, border: '1px solid var(--amber-500)' }} />away
        </span>
      </div>
      {/* One way in, so the drawer cannot be opened half-configured. This
          used to be a second copy that prefilled 09:00 — the exact default
          that had everybody booking the same slot. */}
      {canBook && <Button variant="primary" onClick={() => openBooking()} iconLeft={<Icon name="calendar-plus" size={18} />}>Book appointment</Button>}
    </PageHeader>
  );
}
