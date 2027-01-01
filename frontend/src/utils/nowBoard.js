import { gapButton, gapMeta, gapTarget } from '../config/careGaps';
import { SOCIAL_WORK } from '../config/roles';
import { PURPOSE_LABEL, scheduleName } from './child';
import { queueOf, waitsOnOther } from './childRun';
import { agencyParts, clock } from './time';

/* What is waiting on this person right now, from figures already held. Pure:
 * the same input gives the same board. Every sentence says only what the data
 * says - a session has a start time and no length, so it has "started", never
 * "in progress".
 *
 * { items, later: [{heading, rows}], info: [rows] }
 * `items` is the one number (the button, the list and the badge); `later` and
 * `info` are shown and never counted. */

const minutesOf = (hhmm) => {
  const [h, m] = String(hhmm).split(':').map(Number);
  return h * 60 + m;
};
const purposeOf = (a) => (PURPOSE_LABEL[a.purpose] || 'Session');
const count = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const row = (key, title, detail, actions, more = {}) => ({ key, title, detail, actions, childId: null, ...more });
const sessionRow = (a, title, detail) => row(`session-${a.id}`, title, detail,
  [{ label: 'Open session', to: `/schedule?appointment=${a.id}` }], { childId: a.child_id ?? null });

// Today's sessions still marked scheduled, earliest first, with minutes to go.
function scheduled(stats, now) {
  const { hour, minute } = agencyParts(now);
  const at = hour * 60 + minute;
  return (stats.today_schedule || [])
    .filter((a) => a.status === 'scheduled' && a.time)
    .map((a) => ({ a, inMinutes: minutesOf(a.time) - at }))
    .sort((x, y) => x.inMinutes - y.inMinutes);
}

function ahead(stats, now) {
  return scheduled(stats, now).filter((s) => s.inMinutes >= 0).map(({ a, inMinutes }) => sessionRow(
    a, `${scheduleName(a)} at ${clock(a.time)}`,
    `${inMinutes === 0 ? 'Starts now' : inMinutes <= 60 ? `Starts in ${inMinutes} min` : purposeOf(a)}`,
  ));
}

// One row per child, in the order the server ranked the gaps.
function byChild(gaps, role) {
  const groups = new Map();
  for (const g of gaps) {
    if (!groups.has(g.child_id)) groups.set(g.child_id, []);
    groups.get(g.child_id).push(g);
  }
  // What only the psychologist can do never leads over anything else.
  const waits = (g) => waitsOnOther(g.type, role);
  return [...groups.values()].map((list) => {
    const first = [...list].sort((x, y) => Number(waits(x)) - Number(waits(y)))[0];
    const meta = gapMeta(first.type, first.severity, role);
    const more = list.length - 1;
    return {
      waits: waits(first),
      item: row(`gap-${first.child_id}`, first.child_name,
        more ? `${first.message} +${more} more for this child` : first.message,
        [{ label: gapButton(meta, first.type, role), to: gapTarget(first, role) }],
        { childId: first.child_id }),
    };
  });
}

const group = (heading, rows) => (rows.length ? [{ heading, rows }] : []);

function psychologist(stats, requests, now) {
  const passed = scheduled(stats, now).filter((s) => s.inMinutes < 0);
  const unmarked = passed.map(({ a }) => sessionRow(
    a, scheduleName(a), `Was the ${clock(a.time)} ${purposeOf(a).toLowerCase()} held?`,
  )).map((r) => ({ ...r, key: `unmarked-${r.key}` }));
  const asked = requests.map((r) => row(`ask-${r.id}`, r.child_name, 'A social worker asked you to take them',
    [{ label: 'Answer', to: '/children' }], { childId: r.child, tone: 'amber' }));
  // The "was it held" row already says so for that child.
  const said = new Set(passed.map(({ a }) => a.child_id));
  const gaps = (stats.care_gaps || []).filter((g) => !(g.type === 'session_unmarked' && said.has(g.child_id)));
  return {
    items: [...unmarked, ...asked, ...byChild(gaps, 'Psychologist').map((g) => g.item)],
    later: group('Coming up', ahead(stats, now)),
    info: [],
  };
}

function staff(stats, role, now) {
  const groups = byChild(stats.care_gaps || [], role);
  return {
    items: groups.filter((g) => !g.waits).map((g) => g.item),
    later: [
      ...group('Later today', ahead(stats, now)),
      ...group('Waiting on the psychologist', groups.filter((g) => g.waits).map((g) => g.item)),
    ],
    info: [],
  };
}

const queueByKey = (desk) => new Map((desk?.needs || []).map((q) => [q.key, q]));
const linkOnly = (label, to) => [{ label, to }];
const toQueue = (label, key) => linkOnly(label, `/?queue=${key}`);

// The two drawers, one button per kind of holder that is unavailable.
function holderActions(queue) {
  const h = queue.holders;
  const out = [];
  if (h?.social_worker) {
    out.push({ label: 'Transfer', to: `/?do=transfer${h.social_worker_id ? `&from=${h.social_worker_id}` : ''}` });
  }
  if (h?.psychologist) {
    out.push({ label: 'Move children', to: `/?do=caseload${h.psychologist_id ? `&from=${h.psychologist_id}` : ''}` });
  }
  return out.length ? out : toQueue('Open', queue.key);
}

const removableOf = (q) => (q ? Math.min(q.count, q.removable ?? q.count) : 0);

// The records queues, as rows. `isa` words the holder-less children for the ISA.
function recordRows(queues, isa) {
  const n = (key) => queues.get(key)?.count || 0;
  const out = [];
  if (n('stuck_requests')) {
    out.push(row('stuck', `${count(n('stuck_requests'), 'request')} waiting on a decision`,
      queues.get('stuck_requests').hint, toQueue('Open', 'stuck_requests'), { tone: 'amber' }));
  }
  if (n('archived_holder')) {
    out.push(row('holder', `${count(n('archived_holder'), 'record')} held by an unavailable account`,
      queues.get('archived_holder').hint, holderActions(queues.get('archived_holder'))));
  }
  if (n('no_social_worker')) {
    const many = n('no_social_worker') !== 1;
    out.push(row('nosw', `${count(n('no_social_worker'), 'child', 'children')} ${many ? 'have' : 'has'} no social worker`,
      `Only ${isa ? 'the ISA and the RACC Officer' : 'you and the ISA'} can open ${many ? 'them' : 'it'}`,
      toQueue('Assign', 'no_social_worker')));
  }
  return out;
}

const duplicateRow = (queues) => {
  const n = removableOf(queues.get('duplicates'));
  return n ? [row('dups', count(n, 'duplicate record'), 'Same name and birth date',
    toQueue('Compare', 'duplicates'))] : [];
};
const keptDuplicates = (queues) => {
  const q = queues.get('duplicates');
  const n = (q?.count || 0) - removableOf(q);
  return n ? [row('dups-kept', `${count(n, 'duplicate')} that must stay`, 'Both records hold work',
    toQueue('Open', 'duplicates'))] : [];
};

const healthRow = (h) => row(`health-${h.key}`, h.title, h.detail, linkOnly('Open', '/?section=health'));

// The ISA: only what they can finish is counted.
function isa(desk, health) {
  const queues = queueByKey(desk);
  const n = (key) => queues.get(key)?.count || 0;
  const fix = health.filter((h) => h.kind === 'fix')
    .sort((a, b) => Number(/recovery/.test(a.key)) - Number(/recovery/.test(b.key)));
  const items = fix.map(healthRow);
  if (n('psychologists_to_verify')) {
    items.push(row('verify', `${count(n('psychologists_to_verify'), 'psychologist')} to verify`,
      'They cannot be sent cases yet', linkOnly('Review', '/users?tile=verify'), { tone: 'amber' }));
  }
  items.push(...recordRows(queues, true));
  if (n('names_to_fix')) {
    items.push(row('names', `${count(n('names_to_fix'), 'account name')} to retype`,
      'A letter did not save', toQueue('Open', 'names_to_fix')));
  }
  items.push(...duplicateRow(queues));

  const info = [];
  if (n('new_accounts')) {
    info.push(row('new', count(n('new_accounts'), 'new account'), queues.get('new_accounts').hint,
      linkOnly('Review', '/users?tile=new')));
  }
  if (n('lockouts')) {
    info.push(row('locks', count(n('lockouts'), 'sign-in lockout'), 'In the last 24 hours', toQueue('Open', 'lockouts')));
  }
  if (n('temp_passwords')) {
    info.push(row('temps', count(n('temp_passwords'), 'temporary password'), 'Not changed yet',
      toQueue('Open', 'temp_passwords')));
  }
  info.push(...keptDuplicates(queues), ...health.filter((h) => h.kind === 'time').map(healthRow));
  return { items, later: [], info };
}

// A child the "no answer" row already names is not counted again for having no
// psychologist. The run reads the same list, so its number and the row's agree.
export function officerGaps(gaps, desk) {
  const named = new Set((queueByKey(desk).get('stuck_requests')?.items || [])
    .map((i) => Number(/[?&]edit=(\d+)/.exec(i.link || '')?.[1])));
  return gaps.filter((g) => !(g.type === 'no_psychologist' && named.has(g.child_id)));
}

function officer(stats, desk, now) {
  const queues = queueByKey(desk);
  const gaps = officerGaps(stats.care_gaps || [], desk);
  const need = queueOf(gaps, 'Officer');
  const groups = byChild(gaps, 'Officer');
  const items = [...recordRows(queues, false), ...duplicateRow(queues)];
  if (need.length) {
    const n = need.length;
    const only = n === 1 ? groups.find((g) => !g.waits).item : null;
    items.push(row('followup', `${count(n, 'child', 'children')} ${n === 1 ? 'needs' : 'need'} follow-up`,
      only ? `${only.title}: ${only.detail}` : 'Referrals, bookings and more',
      only ? only.actions : [{ label: 'Go through', run: true }]));
  }
  return {
    items,
    later: [
      ...group('Later today', ahead(stats, now)),
      ...group('Waiting on the psychologist', groups.filter((g) => g.waits).map((g) => g.item)),
    ],
    info: keptDuplicates(queues),
  };
}

// A session starting within the hour. Said on the opening, never counted.
function soon(stats, now) {
  const first = scheduled(stats, now).find((s) => s.inMinutes >= 0 && s.inMinutes <= 60);
  return first ? {
    title: `${scheduleName(first.a)} at ${clock(first.a.time)}`, to: `/schedule?appointment=${first.a.id}`,
  } : null;
}

export function nowBoard({ role, stats = {}, requests = [], desk = null, health = [], now = new Date() }) {
  const board = boardFor({ role, stats, requests, desk, health, now });
  // The ISA's board reads the desk alone.
  return { ...board, next: role === 'Administrator' ? null : soon(stats, now) };
}

function boardFor({ role, stats, requests, desk, health, now }) {
  if (role === 'Psychologist') return psychologist(stats, requests, now);
  if (role === 'Officer') return officer(stats, desk, now);
  if (role === 'Administrator') return isa(desk, health);
  if (SOCIAL_WORK.includes(role)) return staff(stats, role, now);
  return { items: [], later: [], info: [] };
}

export const waitingCount = (board) => board.items.length;

// Rows that already say how many. Alone on the board, such a row is the
// heading, or "1 thing needs you" would sit over "2 children need follow-up".
const SUMMARIES = new Set(['verify', 'stuck', 'holder', 'nosw', 'names', 'dups', 'followup']);

// "18 children need you", or "3 things need you" where a row is not one child.
export function needWords({ items }) {
  const n = items.length;
  if (n === 1 && SUMMARIES.has(items[0].key)) return items[0].title;
  const ids = new Set(items.map((r) => r.childId));
  const children = !ids.has(null) && ids.size === n;
  const noun = children ? (n === 1 ? 'child' : 'children') : (n === 1 ? 'thing' : 'things');
  return `${n} ${noun} ${n === 1 ? 'needs' : 'need'} you`;
}
