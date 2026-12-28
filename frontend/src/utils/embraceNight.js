// No imports: scripts/make-frost.mjs reads this file too.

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
export const STARS = `<g class="embrace-stars" fill="#dfe6ff">${[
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
