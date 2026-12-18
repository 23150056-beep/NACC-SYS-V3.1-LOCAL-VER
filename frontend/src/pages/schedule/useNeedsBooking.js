import { useCallback, useEffect, useRef, useState } from 'react';
import { getNeedsBooking } from '../../api/schedule';

/* The list behind the Needs booking tab: the server's rows (api/schedule.js),
   read when the page opens, when the tab is shown again and after a booking
   (`version` changes). Not for a psychologist, who has no tab. */
export default function useNeedsBooking({ enabled, active, version }) {
  const [state, setState] = useState({ rows: null, error: false });
  const seq = useRef(0);
  const refresh = useCallback(() => {
    if (!enabled) return Promise.resolve();
    const mine = ++seq.current;
    return getNeedsBooking()
      .then((rows) => { if (mine === seq.current) setState({ rows, error: false }); })
      .catch(() => { if (mine === seq.current) setState((s) => ({ rows: s.rows, error: true })); });
  }, [enabled]);
  useEffect(() => { refresh(); }, [refresh, version]);
  useEffect(() => { if (active) refresh(); }, [active, refresh]);
  return { ...state, refresh, count: state.rows ? state.rows.filter((r) => r.bookable).length : 0 };
}

