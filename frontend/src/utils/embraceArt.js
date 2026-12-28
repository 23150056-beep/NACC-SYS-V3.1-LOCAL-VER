import art from '../assets/embrace.svg?raw';
import phoneArt from '../assets/embrace-phone.svg?raw';
import { useEffect, useState } from 'react';

// The drawing for the pages before sign-in, from the one artwork file. Home
// draws it inline; the sign-in page uses the same view, so the drawing does
// not move between them.
export const embraceSvg = art.replace('height="2300"', 'height="2700"');

// Night is the same drawing: other colours in its gradients, and a few stars.
const NIGHT = [
  ['#a9c8ea', '#0b1230'], ['#85aee0', '#121c4a'], ['#668fd0', '#1a2660'],
  ['"#ffffff" stop-opacity=".32"', '"#4a5fd0" stop-opacity=".22"'],
  ['"#ffe3a6" stop-opacity=".9"', '"#ffbf66" stop-opacity=".5"'],
  ['"#ffe3a6" stop-opacity="0.495"', '"#ffbf66" stop-opacity=".2"'],
  ['"#ffe3a6"', '"#ffbf66"'],
  ['#fff3c4', '#ffe9b4'], ['#ffce5c', '#efb048'], ['#ffb02e', '#d48620'],
  ['#93a9f8', '#5d76dc'], ['#5f79ea', '#344bb8'], ['#7f97f4', '#4c64ce'],
  ['#f7999c', '#c85c68'], ['#e0525a', '#9a303d'], ['#f28a8e', '#b84a57'],
  ['stop-opacity=".8"', 'stop-opacity=".35"'],
];
// x, y, radius, opacity: up in the sky, clear of the heart.
const STARS = `<g class="embrace-stars" fill="#dfe6ff">${[
  [90, 80, 1.8, 0.7], [210, 250, 1.2, 0.5], [330, 40, 1.4, 0.55], [420, 180, 2, 0.45], [150, 470, 1.3, 0.4],
  [560, 70, 1.2, 0.6], [640, 160, 1.6, 0.35], [760, 45, 1.3, 0.55], [1180, 60, 1.7, 0.6], [1290, 210, 1.2, 0.45],
  [1385, 90, 2, 0.5], [1530, 330, 1.4, 0.4], [60, 660, 1.2, 0.35], [860, -90, 1.6, 0.6], [1060, -240, 1.3, 0.45],
  [620, -180, 1.9, 0.5], [760, -370, 1.3, 0.4], [1240, -110, 1.5, 0.55], [980, -470, 1.8, 0.45], [640, -500, 1.2, 0.5],
].map(([x, y, r, o]) => `<circle cx="${x}" cy="${y}" r="${r}" opacity="${o}"/>`).join('')}</g>`;

export function nightArt(svg) {
  const cut = svg.indexOf('</defs>');
  const defs = NIGHT.reduce((out, [day, night]) => out.replaceAll(day, night), svg.slice(0, cut));
  return defs + svg.slice(cut).replace(/<rect[^>]*\/>/, (rect) => rect + STARS);
}

const svgUrl = (svg) => `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;

// The shell's wallpaper, wide and phone, for dark.css.
export const nightWallpapers = () => [svgUrl(nightArt(art)), svgUrl(nightArt(phoneArt))];

// Recolours a drawing that is already on the page, so nothing in it restarts.
export function paintEmbrace(svg, dark) {
  const from = dark ? nightArt(embraceSvg) : embraceSvg;
  svg.querySelector('defs').innerHTML = from.slice(from.indexOf('<defs>') + 6, from.indexOf('</defs>'));
  svg.querySelector('.embrace-stars')?.remove();
  if (dark) svg.querySelector('rect').insertAdjacentHTML('afterend', STARS);
}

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

export const embraceUrl = (viewBox, dark) => svgUrl(
  (dark ? nightArt(embraceSvg) : embraceSvg).replace(/viewBox="[^"]*"/, `viewBox="${viewBox}"`));
