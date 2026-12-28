/* The glass strength: clear, regular or solid, on <html data-glass>. With no
 * saved choice, a computer that asks for less transparency or more contrast
 * starts on solid. */
export const GLASS_OPTIONS = [
  { value: 'clear', label: 'Clear' },
  { value: 'regular', label: 'Regular' },
  { value: 'solid', label: 'Solid' },
];

const KEY = 'nacc-glass';
const asks = (query) => !!window.matchMedia?.(query).matches;

export function readGlass() {
  try {
    const saved = localStorage.getItem(KEY);
    if (GLASS_OPTIONS.some((o) => o.value === saved)) return saved;
  } catch { /* storage is off: use the default */ }
  return asks('(prefers-reduced-transparency: reduce)') || asks('(prefers-contrast: more)')
    ? 'solid' : 'regular';
}

export function applyGlass(value = readGlass()) {
  document.documentElement.dataset.glass = value;
}

export function saveGlass(value) {
  applyGlass(value);
  try { localStorage.setItem(KEY, value); } catch { /* lasts until reload */ }
}
