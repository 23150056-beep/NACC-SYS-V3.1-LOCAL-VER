/* The Needs booking tab. Placeholder: the list is built next, from
   GET /api/schedule/needs-booking/ (getNeedsBooking in api/schedule.js). */
export default function NeedsBookingTab() {
  return (
    <div className="racco-today">
      <div>
        <h3 className="racco-panel-h">Needs booking</h3>
        <div className="racco-panel-sub">Children with no session to come.</div>
      </div>
      <p className="racco-panel-empty">This list is not available yet.</p>
    </div>
  );
}
