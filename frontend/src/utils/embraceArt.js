import art from '../assets/embrace.svg?raw';
import { useEffect, useState } from 'react';

// The drawing for the pages before sign-in, from the one artwork file. Home
// draws it inline; the sign-in page uses the same view, so the drawing does
// not move between them.
export const embraceSvg = art.replace('height="2300"', 'height="2700"');

const WIDE = '0 0 1440 900';
const SUN = { x: 960, y: 455 };

const isTall = (w, h) => w <= 900 && h >= w;

// A tall narrow screen gets the heart in the middle, above the words. On a
// tablet that is nearly square it is drawn smaller, so the words clear it, and a little to the
// right, because the blue ribbon ends at 1460.
function viewBoxFor(w, h) {
  if (!isTall(w, h)) return WIDE;
  const width = w < 600 ? 900 : Math.round(Math.min(1460, Math.max(900, (790 * w) / (h - 345))));
  const height = Math.round((width * h) / w);
  return `${Math.min(SUN.x - width / 2, 1460 - width)} ${Math.round(Math.min(30, 470 - height * 0.29))} ${width} ${height}`;
}

export function useEmbraceView() {
  const [[w, h], setSize] = useState(() => [window.innerWidth, window.innerHeight]);
  useEffect(() => {
    const on = () => setSize([window.innerWidth, window.innerHeight]);
    window.addEventListener('resize', on);
    return () => window.removeEventListener('resize', on);
  }, []);
  const viewBox = viewBoxFor(w, h);
  // Where the sun lands on screen (the SVG is cover-fitted and centred).
  const [vx, vy, vw, vh] = viewBox.split(' ').map(Number);
  const scale = Math.max(w / vw, h / vh);
  const sun = {
    x: (w - vw * scale) / 2 + (SUN.x - vx) * scale,
    y: (h - vh * scale) / 2 + (SUN.y - vy) * scale,
  };
  return { viewBox, sun };
}

export const embraceUrl = (viewBox) => `url("data:image/svg+xml,${
  encodeURIComponent(embraceSvg.replace(/viewBox="[^"]*"/, `viewBox="${viewBox}"`))}")`;
