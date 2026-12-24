import { useEffect, useMemo, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { localDay, useCensus } from '../../context/CensusContext';
import { nowBoard, waitingCount } from '../../utils/nowBoard';

/* The board for the signed-in person, looked at again every minute. `paused`
 * (a ref) holds the minute's tick back while something on screen has focus, so
 * a row never moves under the keyboard. */
export function useNowBoard(paused) {
  const { user } = useAuth();
  const census = useCensus();
  const role = user?.role_name;
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => {
      if (!paused?.current?.contains(document.activeElement)) setTick((n) => n + 1);
    }, 60000);
    return () => clearInterval(timer);
  }, [paused]);

  const { stats, pendingAssignments } = census;
  const board = useMemo(
    () => nowBoard({ role, stats, pendingAssignments, now: new Date() }),
    // `tick` is why "now" is read again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [role, stats, pendingAssignments, tick],
  );

  const psych = role === 'Psychologist';
  // Only figures that loaded may say "nothing waiting", and only today's.
  const today = localDay();
  const loaded = census.loaded && (!psych || census.assignmentsLoaded);
  const stale = loaded && (census.day !== today || (psych && census.assignmentsDay !== today));
  const { refreshIfStale } = census;
  useEffect(() => { if (stale) refreshIfStale(); }, [stale, tick, refreshIfStale]);
  const ready = loaded && !stale;
  const failed = census.failed || (psych && census.assignmentsFailed);
  return { board, ready, failed, total: ready && !failed ? waitingCount(board) : null };
}

export const waitingLabel = (total) => (total
  ? `Assistant, ${total} ${total === 1 ? 'thing' : 'things'} waiting`
  : 'Assistant');
