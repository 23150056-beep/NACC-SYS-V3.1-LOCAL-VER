// Makes src/assets/frost-*.webp: the drawing already blurred, saturated and
// tinted, which glass.css paints inside each panel instead of running
// backdrop-filter on every scrolled frame. Run by hand after the drawing, the
// night colours, a --surface tint or a --glass-filter value changes (never part
// of the build):
//   NODE_PATH=$(npm root -g) node scripts/make-frost.mjs
import { readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { nightArt } from '../src/utils/embraceNight.js';

const { chromium } = createRequire(import.meta.url)('playwright');
const assets = new URL('../src/assets/', import.meta.url);

// The window each drawing is blurred at, so a radius in px means what it did on
// screen; `out` is the file's width, smaller the blurrier it is.
const SHAPES = {
  wide: { file: 'embrace.svg', w: 1440, h: 900, out: { regular: 360, clear: 960 } },
  phone: { file: 'embrace-phone.svg', w: 390, h: 844, out: { regular: 130, clear: 390 } },
};
// blur and saturate as --glass-filter, tint as --surface (glass.css, dark.css).
// The tint is in the picture because a second background layer for it made
// scrolling several times slower.
const LOOKS = {
  day: {
    regular: [26, 1.9, 'rgba(255,255,255,0.74)'],
    clear: [3, 1.4, 'rgba(255,255,255,0.66)'],
  },
  night: {
    regular: [26, 1.5, 'rgba(22,30,72,0.84)'],
    clear: [3, 1.3, 'rgba(18,26,66,0.74)'],
  },
};

const browser = await chromium.launch();
const page = await browser.newPage();
for (const [shape, { file, w, h, out }] of Object.entries(SHAPES)) {
  const day = readFileSync(new URL(file, assets), 'utf8');
  for (const [time, looks] of Object.entries(LOOKS)) {
    const svg = time === 'night' ? nightArt(day) : day;
    for (const [strength, [blur, saturate, tint]] of Object.entries(looks)) {
      // Drawn with a margin all round, so the blur has something to take from
      // past the edges, as it does on screen.
      const pad = blur * 3;
      const [x, y, vw, vh] = svg.match(/viewBox="([^"]*)"/)[1].split(' ').map(Number);
      const unit = Math.min(vw / w, vh / h);
      const padded = svg.replace(/viewBox="[^"]*"/,
        `viewBox="${x - pad * unit} ${y - pad * unit} ${vw + 2 * pad * unit} ${vh + 2 * pad * unit}" `
        + `width="${w + 2 * pad}" height="${h + 2 * pad}"`);
      const data = await page.evaluate(async ({ svgText, w, h, pad, blur, saturate, tint, width }) => {
        const img = new Image();
        img.src = `data:image/svg+xml,${encodeURIComponent(svgText)}`;
        await img.decode();
        const full = new OffscreenCanvas(w, h);
        const f = full.getContext('2d');
        f.filter = `blur(${blur}px) saturate(${saturate})`;
        f.drawImage(img, -pad, -pad);
        f.filter = 'none';
        f.fillStyle = tint;
        f.fillRect(0, 0, w, h);
        const small = document.createElement('canvas');
        small.width = width;
        small.height = Math.round((width * h) / w);
        const s = small.getContext('2d');
        s.imageSmoothingQuality = 'high';
        s.drawImage(full, 0, 0, small.width, small.height);
        return small.toDataURL('image/webp', 0.9);
      }, { svgText: padded, w, h, pad, blur, saturate, tint, width: out[strength] });
      const name = `frost-${shape}-${time}-${strength}.webp`;
      writeFileSync(new URL(name, assets), Buffer.from(data.split(',')[1], 'base64'));
      console.log(name, Math.round((data.length * 0.75) / 1024), 'KB');
    }
  }
}
await browser.close();
