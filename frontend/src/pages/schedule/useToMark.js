import { useCallback, useEffect, useRef, useState } from 'react';
import api from '../../api/client';
import { isUnmarked, todayIso } from './scheduleHelpers';

/* A psychologist's past sessions nobody has marked, earlier days included,
   oldest first. Read when the page opens, when the tab is shown and after a
   booking or an outcome (`version`). */
export default function useToMark({ enabled, userId, active, version }) {
  const [state, setState] = useState({ all: null, error: false });
  const seq = useRef(0);
  const refresh = useCallback(({ quiet = false } = {}) => {
    if (!enabled) return Promise.resolve();
    const mine = ++seq.current;
    return api.get(`/appointments/?to=${todayIso()}`)
      .then((r) => { if (mine === seq.current) setState({ all: r.data, error: false }); })
      .catch(() => { if (mine === seq.current && !quiet) setState((s) => ({ all: s.all, error: true })); });
  }, [enabled]);
  useEffect(() => { refresh(); }, [refresh, version, active]);
  const rows = state.all && state.all
    .filter((a) => String(a.psychologist) === String(userId) && isUnmarked(a))
    .sort((x, y) => new Date(x.start) - new Date(y.start));
  return { rows, error: state.error, refresh, count: rows ? rows.length : 0 };
}
