import api from './client';

/* Profile pictures as object URLs.
 *
 * An <img src> cannot carry the session's bearer token, so a picture is fetched
 * through the API client and shown from a blob URL. One entry per
 * who:version:size, so a picture that is on screen five times (header, rail,
 * menu, profile) is fetched once, and a changed picture has a new version and
 * so a new key. `who` is 'me' for one's own (the route that takes no id) or the
 * user's id for the ISA's directory.
 *
 * A request already out is shared (one promise per key), and a missing picture
 * is remembered as null so a row without one does not ask again on every
 * render. clearPhotoCache() is called on every sign-out: an office computer is
 * shared, and a blob URL outlives the page's state.
 */

const urls = new Map();       // key -> object URL, or null when the server has none
const inflight = new Map();   // key -> promise
// Bumped by clearPhotoCache so an answer that arrives after a sign-out is
// thrown away instead of being filed for the next person.
let generation = 0;

// 128 is plenty for anything drawn at 64px or less (even at 2x density).
export const renditionFor = (px) => (px <= 64 ? 128 : 512);

const keyOf = (who, version, size) => `${who}:${version}:${size}`;

export function peekPhoto(who, version, size) {
  if (!version) return null;
  return urls.get(keyOf(who, version, size)) || null;
}

export function loadPhoto(who, version, size) {
  if (!version) return Promise.resolve(null);
  const key = keyOf(who, version, size);
  if (urls.has(key)) return Promise.resolve(urls.get(key));
  if (inflight.has(key)) return inflight.get(key);
  const mine = generation;
  const path = who === 'me' ? '/auth/me/photo/' : `/users/${who}/photo/`;
  const promise = api.get(path, { params: { size, v: version }, responseType: 'blob' })
    .then((r) => {
      const url = URL.createObjectURL(r.data);
      if (mine !== generation) { URL.revokeObjectURL(url); return null; }
      urls.set(key, url);
      return url;
    })
    // 404 is "no picture"; any other failure is not remembered, so the next
    // render may try again.
    .catch((err) => {
      if (mine === generation && err.response?.status === 404) urls.set(key, null);
      return null;
    })
    .finally(() => { inflight.delete(key); });
  inflight.set(key, promise);
  return promise;
}

/* Release a person's pictures other than keepVersion (none to keep when the
 * photo was removed). Called by the editor after a save or removal, not on
 * every load: a component still showing an older version may finish its fetch
 * after the newer one, and revoking on load then broke the current picture. */
export function forgetPhotosOf(who, keepVersion) {
  const prefix = `${who}:`;
  const keep = keepVersion ? `${who}:${keepVersion}:` : null;
  [...urls.keys()].forEach((k) => {
    if (!k.startsWith(prefix) || (keep && k.startsWith(keep))) return;
    const u = urls.get(k);
    if (u) URL.revokeObjectURL(u);
    urls.delete(k);
  });
}

/* Who has a picture, as {"<id>": "<version>"} from /people/photos/.
 *
 * One small answer instead of a photo field on every payload that names a
 * person: an avatar that knows an id looks its version up here. It is fetched
 * once per tab after sign-in (the first avatar to mount asks), again when the
 * window regains focus if the last answer is five minutes old, and never twice
 * at once. A colleague's new picture therefore shows within about five
 * minutes; one's own change is written in at once with setOwnVersion.
 * Components subscribe through useSyncExternalStore, so the map is replaced,
 * never edited in place.
 */
const REFRESH_MS = 5 * 60 * 1000;
let people = {};
let peopleAt = 0;          // when the last answer arrived (0 = none yet)
let peopleFlight = null;   // the one request in flight
let wanted = false;        // somebody is signed in and has asked for the map
let focusHooked = false;
const listeners = new Set();
const notify = () => { listeners.forEach((fn) => fn()); };

export const subscribePeople = (fn) => { listeners.add(fn); return () => { listeners.delete(fn); }; };
export const getPeoplePhotos = () => people;

function fetchPeople() {
  if (peopleFlight) return peopleFlight;
  const mine = generation;
  const p = api.get('/people/photos/')
    .then((r) => {
      // An answer that lands after a sign-out belongs to nobody now.
      if (mine !== generation) return;
      people = r.data && typeof r.data === 'object' ? r.data : {};
      peopleAt = Date.now();
      notify();
    })
    // A failure leaves the old map and the old time, so the next avatar or
    // focus tries again; initials are shown meanwhile.
    .catch(() => {})
    // Clear only our own handle: a sign-out and sign-in may have started a
    // newer request, and wiping its handle would allow a second one in flight.
    .finally(() => { if (peopleFlight === p) peopleFlight = null; });
  peopleFlight = p;
  return p;
}

export function ensurePeoplePhotos() {
  wanted = true;
  if (!focusHooked && typeof window !== 'undefined') {
    focusHooked = true;
    window.addEventListener('focus', () => {
      if (wanted && (!peopleAt || Date.now() - peopleAt >= REFRESH_MS)) fetchPeople();
    });
  }
  if (!peopleAt) fetchPeople();
}

/* Your own picture changed: show it everywhere now, without waiting for the
 * next refresh. A null version means the photo was removed. */
export function setOwnVersion(id, version) {
  if (id == null) return;
  const next = { ...people };
  if (version) next[String(id)] = version; else delete next[String(id)];
  people = next;
  notify();
}

export function clearPhotoCache() {
  generation += 1;
  people = {};
  peopleAt = 0;
  peopleFlight = null;
  wanted = false;
  notify();
  urls.forEach((u) => { if (u) URL.revokeObjectURL(u); });
  urls.clear();
  inflight.clear();
}

/* The three calls on one's own picture. The file is already cropped and
 * compressed by the editor; the server processes it again regardless. */
export const uploadMyPhoto = (blob, filename) => {
  const form = new FormData();
  form.append('photo', blob, filename);
  return api.put('/auth/me/photo/', form).then((r) => r.data);
};
export const removeMyPhoto = () => api.delete('/auth/me/photo/').then((r) => r.data);
