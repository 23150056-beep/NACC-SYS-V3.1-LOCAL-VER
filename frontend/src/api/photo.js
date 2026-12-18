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

export function clearPhotoCache() {
  generation += 1;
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
