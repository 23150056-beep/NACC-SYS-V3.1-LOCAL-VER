/* One judgement of the health rows in the ISA's overview, for the System health
 * card and the assistant panel, so they cannot disagree.
 *
 * kind 'fix'  = broken by its set-up, or a Test of it failed: the ISA can act.
 * kind 'time' = only time clears it.
 * kind 'ok'   = nothing to do (a service that is simply not set up included).
 */
const LOOKS = {
  ok: { tone: 'success', word: 'Healthy' },
  warn: { tone: 'warning', word: 'Needs a look' },
  bad: { tone: 'danger', word: 'Broken' },
  off: { tone: 'neutral', word: 'Not set up' },
};

export function judge(row, test) {
  // A failed Test says nothing about a service that is not set up.
  const failed = !!test?.failed && row.status !== 'off';
  const status = failed && row.status === 'ok' ? 'warn' : row.status;
  let kind = 'ok';
  if (failed) kind = 'fix';
  // The server says `waits` on the text messages row: true when only time
  // clears it. Rows without it: amber clears by itself, red needs the ISA.
  else if (status === 'warn' || status === 'bad') kind = (row.waits ?? status === 'warn') ? 'time' : 'fix';
  return { ...(LOOKS[status] || LOOKS.off), kind };
}

const known = (commit) => !!commit && commit !== 'unknown';

// The two services deploy on their own, so the API can be a commit ahead of the
// web build for a few minutes. Said only when both commits are known.
export function halvesDiffer(version) {
  const web = import.meta.env.VITE_WEB_COMMIT;
  const api = version?.api_commit?.slice(0, 7);
  return known(api) && known(web) && api !== String(web).slice(0, 7);
}

/** The overview's rows, with the version row amber while the halves differ. */
export function healthRows(data) {
  const differ = halvesDiffer(data?.version);
  return (data?.health || []).map((row) => (
    differ && row.key === 'version' && row.status === 'ok' ? { ...row, status: 'warn', differ: true } : row));
}

/** The rows that are not right, as {key, title, detail, kind}. */
export function healthItems(data, tests = {}) {
  const items = [];
  for (const row of healthRows(data)) {
    const { kind } = judge(row, tests[row.key]);
    if (kind === 'ok') continue;
    const test = row.status === 'off' ? null : tests[row.key];
    const detail = test?.failed ? test.detail || row.detail
      : row.differ ? 'The two halves differ - one is still deploying' : row.detail;
    items.push({ key: row.key, title: row.title, detail, kind });
  }
  if (data?.recovery_key_set) {
    items.push({
      key: 'recovery_key', title: 'Server reset key', kind: 'fix',
      detail: 'The recovery key (ISA_RECOVERY_PASSWORD) is still set on the server. Remove it now that you are back in.',
    });
  }
  return items;
}
