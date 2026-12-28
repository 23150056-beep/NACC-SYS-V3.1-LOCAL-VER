/* A forgotten tab must not keep the server awake: timed refreshes stop after
 * ten minutes with no input and run again on the next one. A test can shorten
 * the wait with `window.__RACCO_IDLE_MS`. */
const IDLE_MS = 10 * 60000;
let last = Date.now();
const waiting = new Set();

export const isIdle = () => Date.now() - last >= (Number(window.__RACCO_IDLE_MS) || IDLE_MS);

/** Runs `fn` when somebody comes back. Returns the unsubscribe. */
export function onWake(fn) {
  waiting.add(fn);
  return () => { waiting.delete(fn); };
}

function note() {
  const wasIdle = isIdle();
  last = Date.now();
  if (wasIdle) waiting.forEach((fn) => fn());
}

['pointerdown', 'pointermove', 'keydown', 'touchstart', 'wheel', 'scroll'].forEach((type) => {
  window.addEventListener(type, note, { capture: true, passive: true });
});
// Coming back to the page is input too. Registered on import, so it has run
// before any screen's own visibility listener asks isIdle().
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') note(); });
