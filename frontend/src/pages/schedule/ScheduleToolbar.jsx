import { Button, Icon, PageHeader, Select } from '../../ui';
import { STATUS_COLOR, AWAY_STRIPES } from './scheduleHelpers';

export default function ScheduleToolbar({
  isPsych, role, psychologists, calPsy, setCalPsy, canBook, openCreateBlock, openBooking,
}) {
  return (
      <PageHeader title="Calendar &amp; booking" subtitle="Appointments and psychologist availability">
        <div style={{ display: 'flex', gap: 14, alignItems: 'center', flexWrap: 'wrap' }}>
          {Object.entries(STATUS_COLOR).map(([k, color]) => (
            <span key={k} style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 11.5, color: 'var(--text-body)' }}>
              <span style={{ width: 9, height: 9, borderRadius: 3, background: color }} />{k.replace('_', '-')}
            </span>
          ))}
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontWeight: 700, fontSize: 11.5, color: 'var(--text-body)' }}>
            <span style={{ width: 9, height: 9, borderRadius: 3, background: AWAY_STRIPES, border: '1px solid var(--amber-500)' }} />away
          </span>
        </div>
        {/* Four psychologists' diaries drawn on top of each other is not a
            calendar anybody can read. A psychologist already sees only their
            own, so this is for the people looking at everybody's. */}
        {!isPsych && psychologists.length > 1 && (
          <Select
            value={calPsy} onChange={(e) => setCalPsy(e.target.value)}
            style={{ minWidth: 190 }} aria-label="Show one psychologist"
          >
            <option value="">Everyone&rsquo;s calendar</option>
            {psychologists.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </Select>
        )}
        {(isPsych || role === 'Administrator') && <Button variant="secondary" onClick={openCreateBlock} iconLeft={<Icon name="clock" size={17} />}>Add availability</Button>}
        {/* One way in, so the drawer cannot be opened half-configured. This
            used to be a second copy that prefilled 09:00 — the exact default
            that had everybody booking the same slot. */}
        {canBook && <Button variant="primary" onClick={() => openBooking()} iconLeft={<Icon name="calendar-plus" size={18} />}>Book appointment</Button>}
      </PageHeader>
  );
}
