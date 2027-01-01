import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import api, { FRESH_MS, WRITE_EVENT, writeStamp } from '../api/client';
import { isIdle, onWake } from '../utils/idle';
import { useAuth } from './AuthContext';
import { busyWithDialog } from './CensusContext';

/* The one copy of the desk figures: /admin/overview/ for the ISA,
 * /casework/overview/ for the RACC Officer, and no request for anybody else.
 * The console, the casework desk and the assistant panel all read it, so they
 * cannot disagree.
 *
 * Only the newest request may write. A plain load joins a request already out;
 * `fresh` (after a write) never does, because that one may carry the old
 * picture.
 */
const STALE_MS = 5 * 60000;
const BLANK = { owner: null, data: null, failed: false, refused: false, busy: false, at: null };
const NO_TESTS = {};

const NONE = {
  data: null, loaded: false, failed: false, refused: false, busy: false, at: null, tests: NO_TESTS,
  load: () => Promise.resolve(), opened: () => {}, refreshIfStale: () => {}, setTest: () => {},
};

const DeskContext = createContext(NONE);

export function DeskProvider({ children }) {
  const { user } = useAuth();
  // Nothing is asked while a password change is forced: the server refuses it.
  const role = user && !user.must_change_password ? user.role_name : null;
  const url = role === 'Administrator' ? '/admin/overview/'
    : role === 'Officer' ? '/casework/overview/' : null;
  const key = url ? `${user.id}:${role}` : null;

  const [state, setState] = useState(BLANK);
  const [tests, setTests] = useState({ owner: null, map: NO_TESTS });
  const seq = useRef(0);
  const inFlight = useRef(null);
  // The last read started: whose, when, the write count then, and whether a
  // Dashboard has opened on it yet.
  const last = useRef({ key: null, at: 0, stamp: -1, unseen: false });
  const owner = useRef(key);
  owner.current = key;

  // `quiet` marks a read nobody pressed for: while figures are held, its failure
  // is not said and the next minute's tick tries again.
  const load = useCallback(async ({ fresh = false, quiet = false } = {}) => {
    if (!key) return;
    const mine = ++seq.current;
    setState((s) => ({ ...(s.owner === key ? s : BLANK), owner: key, busy: true }));
    if (fresh || inFlight.current?.key !== key) {
      const sent = { key, stamp: writeStamp() };
      last.current = { key, at: Date.now(), stamp: sent.stamp, unseen: false };
      sent.promise = api.get(url).finally(() => {
        if (inFlight.current === sent) inFlight.current = null;
      });
      inFlight.current = sent;
    }
    const read = inFlight.current;
    // A press that joins a quiet read makes it a loud one.
    if (!quiet) read.loud = true;
    try {
      const res = await read.promise;
      if (mine !== seq.current) return;
      setState({ owner: key, data: res.data, failed: false, refused: false, busy: false, at: Date.now() });
    } catch (err) {
      if (mine !== seq.current) return;
      // A failed read keeps the older picture.
      const refused = err.response?.status === 403;
      if (!read.loud && !refused) last.current = { ...last.current, at: 0 };
      setState((s) => (!read.loud && !refused && s.data
        ? { ...s, busy: false }
        : { ...s, failed: true, refused, busy: false }));
    }
  }, [key, url]);

  useEffect(() => {
    if (key) {
      load();
      last.current.unseen = true;
      return;
    }
    seq.current += 1;
    inFlight.current = null;
    last.current = { key: null, at: 0, stamp: -1, unseen: false };
    setState(BLANK);
    setTests({ owner: null, map: NO_TESTS });
  }, [key, load]);

  // A Dashboard opening asks, unless the sign-in's own read has only just gone
  // and no Dashboard has used it: one request per opening, not two.
  const opened = useCallback(() => {
    const read = last.current;
    const current = read.key === key && read.stamp === writeStamp();
    const use = read.unseen && current && (inFlight.current || Date.now() - read.at < FRESH_MS);
    read.unseen = false;
    if (!use) load({ fresh: inFlight.current?.stamp !== writeStamp() });
  }, [key, load]);

  const refreshIfStale = useCallback(() => {
    if (key && Date.now() - last.current.at >= STALE_MS) load({ quiet: true });
  }, [key, load]);

  useEffect(() => {
    if (!key) return undefined;
    let timer = null;
    // After a save, unless a read has already started since it.
    const onWrite = () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (last.current.stamp !== writeStamp()) load({ fresh: true, quiet: true });
      }, 1500);
    };
    const onBack = () => { if (document.visibilityState === 'visible' && !busyWithDialog()) refreshIfStale(); };
    const every = setInterval(() => {
      if (document.visibilityState === 'visible' && !isIdle() && !busyWithDialog()) refreshIfStale();
    }, 60000);
    const stopWake = onWake(onBack);
    window.addEventListener(WRITE_EVENT, onWrite);
    window.addEventListener('focus', onBack);
    document.addEventListener('visibilitychange', onBack);
    return () => {
      clearTimeout(timer);
      clearInterval(every);
      stopWake();
      window.removeEventListener(WRITE_EVENT, onWrite);
      window.removeEventListener('focus', onBack);
      document.removeEventListener('visibilitychange', onBack);
    };
  }, [key, load, refreshIfStale]);

  // A Test's answer, kept so it is still there after leaving the Dashboard.
  const setTest = useCallback((name, result) => {
    if (!key || owner.current !== key) return; // a late answer for another account
    setTests((t) => ({ owner: key, map: { ...(t.owner === key ? t.map : NO_TESTS), [name]: result } }));
  }, [key]);

  const value = useMemo(() => {
    const mine = key && state.owner === key ? state : BLANK;
    return {
      data: mine.data, loaded: !!mine.data, failed: mine.failed, refused: mine.refused,
      busy: mine.busy, at: mine.at, tests: tests.owner === key ? tests.map : NO_TESTS,
      load, opened, refreshIfStale, setTest,
    };
  }, [key, state, tests, load, opened, refreshIfStale, setTest]);
  return <DeskContext.Provider value={value}>{children}</DeskContext.Provider>;
}

export const useDesk = () => useContext(DeskContext);

/** For the console and the desk: each time one opens, the figures are asked for. */
export function useDeskOpening() {
  const desk = useDesk();
  const { opened } = desk;
  // On a timer so the provider's own first read has gone, and Strict Mode's
  // second mount does not ask twice.
  useEffect(() => {
    const timer = setTimeout(opened, 0);
    return () => clearTimeout(timer);
  }, [opened]);
  return desk;
}
