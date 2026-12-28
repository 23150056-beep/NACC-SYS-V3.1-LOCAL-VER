/* Light or dark, on <html data-theme>. Light unless somebody pressed the button
 * on this browser. The child survey and paper are always light. index.html
 * sets the attribute before the first paint, by the same two rules. */
import { useSyncExternalStore } from 'react';
import { nightWallpapers } from './embraceArt';

const KEY = 'nacc-theme';
const listeners = new Set();

export function readTheme() {
  try {
    if (localStorage.getItem(KEY) === 'dark') return 'dark';
  } catch { /* storage is off: light */ }
  return 'light';
}

let theme = readTheme();

export function applyTheme() {
  const root = document.documentElement;
  if (theme !== 'dark' || /^\/survey(\/|$)/.test(window.location.pathname)) {
    delete root.dataset.theme;
    return;
  }
  const [wide, phone] = nightWallpapers();
  root.style.setProperty('--night-art', wide);
  root.style.setProperty('--night-art-phone', phone);
  root.dataset.theme = 'dark';
}

function set(value) {
  theme = value;
  applyTheme();
  listeners.forEach((l) => l());
}

export function saveTheme(value) {
  try { localStorage.setItem(KEY, value); } catch { /* lasts until reload */ }
  set(value);
}

// Another tab pressed it.
window.addEventListener('storage', (e) => { if (e.key === KEY || e.key === null) set(readTheme()); });

export const useTheme = () => useSyncExternalStore(
  (on) => { listeners.add(on); return () => listeners.delete(on); },
  () => theme,
);
