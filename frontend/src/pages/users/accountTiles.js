/* What the overview strip on User Management counts, and the one rule for
 * which accounts each tile holds. The strip's counts and the table's filter
 * both read `inTile`, so a tile can never say 3 and open a list of 4. */

const DAY = 86400000;
export const NEW_WINDOW_DAYS = 14;   // the console's "new accounts" window: the row's New mark
export const WEEK_DAYS = 7;          // "New this week"
export const DORMANT_DAYS = 30;      // the console's "dormant" rule

const age = (iso, now) => (iso ? (now - new Date(iso).getTime()) / DAY : null);
const createdOf = (u) => u.created_at || u.date_joined || null;

/* A self sign-up from the last 14 days that is still on the books. */
export const isNewSignup = (u, now = Date.now()) => {
  const a = age(createdOf(u), now);
  return !!u.self_signup && u.status !== 'archived' && a !== null && a <= NEW_WINDOW_DAYS;
};

export const needsVerifying = (u) => (
  u.role_name === 'Psychologist' && !!u.verification_pending && u.status === 'active');

/* Active, and nobody has signed in for a month. An account made within the
 * month has had no chance to, so it is not dormant yet. */
export const isDormant = (u, now = Date.now()) => {
  if (u.status !== 'active') return false;
  const created = age(createdOf(u), now);
  if (created !== null && created <= DORMANT_DAYS) return false;
  const seen = age(u.last_login, now);
  return seen === null || seen > DORMANT_DAYS;
};

export const TILES = [
  { key: 'active', label: 'Active', test: (u) => u.status === 'active' },
  { key: 'setup', label: 'Setting up', hint: 'Signed up, no role chosen yet', test: (u) => u.status === 'setup' },
  { key: 'verify', label: 'Needs verifying', hint: 'Psychologists social workers cannot use yet', test: needsVerifying },
  { key: 'new', label: 'New this week', hint: 'Signed up themselves',
    test: (u, now) => !!u.self_signup && u.status !== 'archived' && (age(createdOf(u), now) ?? 1e9) <= WEEK_DAYS },
  { key: 'dormant', label: 'Not signed in 30+ days', hint: 'Active, but unused', test: isDormant },
  { key: 'off', label: 'Deactivated', hint: 'Cannot sign in', test: (u) => u.status === 'archived' || u.status === 'pending' },
];

export const inTile = (key, u, now = Date.now()) => TILES.find((t) => t.key === key)?.test(u, now) ?? true;

const SHORT = { Staff: 'SW', Psychologist: 'Psych', Officer: 'Officer', Administrator: 'ISA' };
const ORDER = Object.keys(SHORT);

/* "4 SW · 2 Psych · 1 Officer · 1 ISA" for the active accounts. */
export const roleBreakdown = (users) => {
  const n = {};
  users.filter((u) => u.status === 'active' && u.role_name).forEach((u) => { n[u.role_name] = (n[u.role_name] || 0) + 1; });
  const parts = ORDER.filter((r) => n[r]).map((r) => `${n[r]} ${SHORT[r]}`);
  return parts.length ? parts.join(' · ') : 'No one yet';
};

export const countsFor = (users, now = Date.now()) => {
  const c = {};
  TILES.forEach((t) => { c[t.key] = users.filter((u) => t.test(u, now)).length; });
  return c;
};

/* The "Signs in with" column: the ISA signs in with a password, an older
 * account may have both, everyone else is mailed a code. */
export const signInOf = (u) => (
  u.role_name === 'Administrator' ? 'password'
    : u.has_password ? 'both' : 'code');
export const SIGN_IN_LABEL = { password: 'Password', both: 'Code or password', code: 'Emailed code' };
export const SIGN_IN_RANK = { code: 0, both: 1, password: 2 };
