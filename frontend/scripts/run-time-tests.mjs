// Runs agency-time.test.mjs once per browser zone (TZ=x does not work in
// Windows cmd, so the zone goes through spawn's env).
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const file = fileURLToPath(new URL('./agency-time.test.mjs', import.meta.url));
const zones = ['Asia/Manila', 'Asia/Tokyo', 'America/New_York', 'Europe/London', 'Pacific/Kiritimati', 'America/Santiago'];
let failed = false;
for (const TZ of zones) {
  console.log(`\n=== TZ=${TZ} ===`);
  const r = spawnSync(process.execPath, ['--test', file], { env: { ...process.env, TZ }, stdio: 'inherit' });
  if (r.status !== 0) failed = true;
}
process.exit(failed ? 1 : 0);
