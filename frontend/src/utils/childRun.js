/* "One child at a time": a walk through the children with something waiting.
 *
 * Pure. The state holds ids and gap type slugs only, never a name:
 *   { userId, ids, had: {id: [type]}, skipped: [id], passed: [id], seen: [id], index }
 * `ids` is the snapshot taken at the start; index === ids.length is the end.
 * `gaps` is always the care_gaps of the latest successful refresh: a task is
 * done only because it is no longer in there. */

import { SOCIAL_WORK } from '../config/roles.js';

export const RUN_KEY = 'nacc-run';

// A social worker and the RACC Officer cannot record a consent or whether a
// session was held: both wait on the psychologist.
const PSYCHOLOGISTS_TO_DO = ['no_signed_consent', 'session_unmarked'];

export const waitsOnOther = (type, role) => SOCIAL_WORK.includes(role) && PSYCHOLOGISTS_TO_DO.includes(type);

const gapsOf = (gaps, id) => gaps.filter((g) => g.child_id === id);

export const openCount = (gaps, id, role) => (
  gapsOf(gaps, id).filter((g) => !waitsOnOther(g.type, role)).length
);

// Children with something this person can close, in the order the server ranks.
export function queueOf(gaps, role) {
  return [...new Set(gaps.filter((g) => !waitsOnOther(g.type, role)).map((g) => g.child_id))];
}

function typesOf(gaps, id) {
  return gapsOf(gaps, id).map((g) => g.type);
}

export function startRun(userId, ids, gaps) {
  if (!ids.length) return null;
  const had = {};
  ids.forEach((id) => { had[id] = typesOf(gaps, id); });
  return { userId, ids, had, skipped: [], passed: [], seen: [ids[0]], index: 0 };
}

// Gaps that appeared since the start belong to the child too. Returns the same
// object when nothing is new.
export function learn(state, gaps) {
  let had = state.had;
  state.ids.forEach((id) => {
    const fresh = typesOf(gaps, id).filter((t) => !(had[id] || []).includes(t));
    if (fresh.length) had = { ...had, [id]: [...(had[id] || []), ...fresh] };
  });
  return had === state.had ? state : { ...state, had };
}

// Every task the current child has had in this run.
export function tasksOf(state, id, gaps, role) {
  const now = new Map(gapsOf(gaps, id).map((g) => [g.type, g]));
  const types = [...new Set([...(state.had[id] || []), ...now.keys()])];
  return types.map((type) => ({
    type,
    gap: now.get(type) || null,
    done: !now.has(type),
    waiting: now.has(type) && waitsOnOther(type, role),
  }));
}

const without = (list, id) => list.filter((x) => x !== id);
const withId = (list, id) => (list.includes(id) ? list : [...list, id]);

// Next (or Skip). A child cleared elsewhere before we got to it is passed over.
export function forward(state, gaps, role) {
  const here = state.ids[state.index];
  if (here === undefined) return state;
  let { passed, seen } = state;
  const skipped = openCount(gaps, here, role) > 0
    ? withId(state.skipped, here) : without(state.skipped, here);
  let index = state.index + 1;
  while (index < state.ids.length) {
    const id = state.ids[index];
    if (openCount(gaps, id, role) > 0) passed = without(passed, id);
    else if (!seen.includes(id)) passed = withId(passed, id);
    if (!passed.includes(id)) {
      seen = withId(seen, id);
      break;
    }
    index += 1;
  }
  return { ...state, index, skipped, passed, seen };
}

export function back(state) {
  let index = state.index - 1;
  while (index >= 0 && state.passed.includes(state.ids[index])) index -= 1;
  return index < 0 ? state : { ...state, index };
}

export const canGoBack = (state) => back(state) !== state;

export function summary(state, gaps, role) {
  const rest = state.ids.filter((id) => openCount(gaps, id, role) > 0);
  return {
    total: state.ids.length,
    clear: state.ids.length - rest.length,
    skipped: state.skipped.filter((id) => rest.includes(id)).length,
    waiting: rest.length,
    rest,
  };
}

// What sessionStorage held, if it is a run of this person's; otherwise null.
export function parseRun(text, userId) {
  try {
    const s = JSON.parse(text);
    const list = (v) => Array.isArray(v) && v.every((n) => Number.isInteger(n));
    if (s?.userId !== userId || !list(s.ids) || !s.ids.length || !list(s.skipped)
        || !list(s.passed) || !list(s.seen) || !s.had || typeof s.had !== 'object'
        || !Number.isInteger(s.index) || s.index < 0 || s.index > s.ids.length) return null;
    return s;
  } catch {
    return null;
  }
}
