import api from './client';

/** The Calendar's "Needs booking" list: the asker's active children with no
 *  session to come (or a follow-up overdue), as the server's care-gap rule
 *  says. Each row: { child_id, child_name, case_number, psychologist:
 *  {id, name} | null, has_referral, last_completed: 'YYYY-MM-DD' | null,
 *  overdue, bookable }, already in the order to show. Social workers, the RACC
 *  Officer and the ISA only; a psychologist is refused (403). */
export const getNeedsBooking = () =>
  api.get('/schedule/needs-booking/').then((r) => r.data);
