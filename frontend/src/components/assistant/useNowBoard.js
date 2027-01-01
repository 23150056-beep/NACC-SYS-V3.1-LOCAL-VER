import { useEffect, useMemo, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { localDay, useCensus } from '../../context/CensusContext';
import { useDesk } from '../../context/DeskContext';
import { SOCIAL_WORK } from '../../config/roles';
import { healthItems } from '../../utils/deskHealth';
import { nowBoard, waitingCount } from '../../utils/nowBoard';

/* The board for the signed-in person, looked at again every minute. `paused`
 * (a ref) holds the minute's tick back while something on screen has focus, so
 * a row never moves under the keyboard. The ISA reads the desk alone, the RACC
 * Officer the desk and the census, everyone else the census. */
export function useNowBoard(paused) {
  const { user } = useAuth();
  const census = useCensus();
  const desk = useDesk();
  const role = user?.role_name;
  const psych = role === 'Psychologist';
  const usesDesk = role === 'Administrator' || role === 'Officer';
  const usesCensus = psych || SOCIAL_WORK.includes(role);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => {
      if (!paused?.current?.contains(document.activeElement)) setTick((n) => n + 1);
    }, 60000);
    return () => clearInterval(timer);
  }, [paused]);

  const { stats, pendingRequests } = census;
  const { data, tests } = desk;
  const board = useMemo(
    () => nowBoard({
      role, stats, requests: pendingRequests, desk: data,
      health: role === 'Administrator' && data ? healthItems(data, tests) : [], now: new Date(),
    }),
    // `tick` is why "now" is read again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [role, stats, pendingRequests, data, tests, tick],
  );

  // Only figures that loaded may say "nothing waiting", and only today's.
  const today = localDay();
  const censusLoaded = !usesCensus || (census.loaded && (!psych || census.assignmentsLoaded));
  const stale = usesCensus && censusLoaded
    && (census.day !== today || (psych && census.assignmentsDay !== today));
  const { refreshIfStale } = census;
  useEffect(() => { if (stale) refreshIfStale(); }, [stale, tick, refreshIfStale]);
  const ready = censusLoaded && !stale && (!usesDesk || Boolean(desk.loaded && data));
  const censusFailed = usesCensus && Boolean(census.failed || (psych && census.assignmentsFailed));
  const deskFailed = usesDesk && Boolean(desk.failed);
  const failed = censusFailed || deskFailed;
  // Asks the source that failed, and only that one.
  const retry = () => Promise.all([
    censusFailed && census.refreshAll(),
    deskFailed && desk.load({ fresh: true }),
  ]);
  const known = usesCensus || usesDesk;
  return {
    board, ready, failed, retry, desk,
    total: known && ready && !failed ? waitingCount(board) : null,
  };
}

export const waitingLabel = (total) => (total
  ? `Assistant, ${total} ${total === 1 ? 'thing' : 'things'} waiting`
  : 'Assistant');
