# User Management revamp (16 Dec 2026)

Owner's request, after the Gmail code sign-in shipped to the demo
(`2026-12-16-gmail-code-sign-in-design.md`): remove the Credential Handoffs and
Access Requests tabs ("no longer needed") and revamp User Management.

Owner's answers (16 Dec 2026):

1. **Old access requests are deleted**, not approved or declined. A PENDING
   account holds no role and no records; deleting it frees its address so the
   person signs up with Gmail like everyone else. Declined (archived) addresses
   stay archived and stay blocked.
2. Revamp, all four: **Invite by Gmail**, **Verify in the Directory**, an
   **overview strip**, and **"Signs in with" + new sign-ups**.
3. **"Issue temporary password" stays, for password accounts only** (the ISA,
   and older accounts that still have one). Hidden for code-only accounts.

## Already done (uncommitted in the tree)

`frontend/src/pages/CredentialHandoffs.jsx` is deleted and its tab, import and
count are gone from `Users.jsx`; comments in `config/nav.js` and `index.css`
updated. `.racco-print-only` stays (the psychological report print uses it).

## Backend

### B1. The access-request system goes

- **Migration `accounts/0024_drop_access_requests`** (data only, runs on every
  database, not demo-guarded): deletes every `User` with `status="pending"`.
  Use the historical models; delete through the ORM so each relation's
  `on_delete` applies. A PENDING account should own nothing protected; if one
  does (a `ProtectedError`), skip that account, leave it, and print it - never
  fail the deploy. Write one `ActivityLog` line (SECURITY, actor null,
  label "Removed N access requests left from before Gmail sign-in", kind
  `self_signup` is NOT right - use an ordinary created/updated action with no
  kind, or add a kind if the security log needs to recognise it) only when N > 0.
  Print a summary. Depend on the latest migration of every app with a relation
  to User (as 0023 does) and on 0023. Reverse is a no-op.
- **Remove**: `UserViewSet.approve`, `.decline`, `.pending_count`
  (`/users/pending-count/`); the legacy typed sign-up endpoints
  `auth/signup/` (410 today), `auth/signup/verify-email/`,
  `auth/signup/verify-email/resend/` with their views and the serializer that
  built a request (`SignupSerializer` or whatever `serializers.py:393-460` is);
  `send_access_approved_notification` if nothing else calls it. Keep the
  `EmailVerification` model and table (dropping it is not worth the deploy
  risk); its module may go if nothing imports it except tests being deleted.
  Delete `accounts/tests/legacy.py` and the tests that exist only for the
  removed doors; keep every test of a rule that still applies.
- **The Google door stops creating requests** (`accounts/google_auth.py`,
  `_create_request` or equivalent around line 237): an unknown Google account
  is refused with 403 and `detail` "No account uses this Google address. Sign
  up with Gmail on the sign-up page." It still signs in an ACTIVE account it
  matches, unchanged. A PENDING match (none will exist after 0024) is refused
  the same way.
- **The admin console** (`accounts/admin_overview.py`): drop the
  `access_requests` queue (`NEED_KEYS`, `_access_requests`, the overview dict).
- **Lifecycle**: `User.PENDING` stays a status choice (history; the guard test
  needs it listed). In `accounts/lifecycle.py` PENDING keeps only
  -> ARCHIVED, and the refusal text "Approve it from Access Requests." becomes
  "Access requests are gone; this account cannot be approved." (or similar).
  `signup_limit` counts SETUP only (PENDING will be zero, harmless either way).
- `SIGNUP_MAX_PENDING` and other settings: leave names alone.

### B2. Invite by Gmail (`UserViewSet.create`)

Today `create` sets a temporary password, flags `must_change_password`, emails
it and returns `temp_password`. New:

- **Any role but Administrator**: the address must be a Gmail address
  (`accounts.gmail`, the same check and the same 400 sentence as sign-up). The
  account is created ACTIVE with that role, `set_unusable_password()`,
  `must_change_password=False`, `email_verified=False` is fine (the first code
  sign-in proves the inbox), `self_signup=False`, `email_key` derived by
  `save()`. Another account with the same `email_key` -> the existing "already
  used" 400 (find what the serializer says today). A **Psychologist invited by
  the ISA is marked verified** at once (`UserProfile.verified_at/_by` through
  `accounts/verification.py`'s own helper, so the ISA vetted them by inviting).
  The RACC Officer can be invited (only the ISA grants it, and this is the ISA).
  Email the person an **invitation**: a new `send_account_invitation` beside
  the existing notifications (`children/notifications.py`), through the same
  transport (`mail_transport`/`_post`), subject "Your NACC SYS account is
  ready", body: who made it (the ISA's `entered_name`), the role label, the
  site address in plain text (`sign_in_url()`), "Sign in with this Gmail
  address; we will email you a six-digit code. There is no password." and the
  standard safety line. **No link that signs anyone in**; the button goes to
  `/login?email=<address>` (the login page already reads `email`). Response:
  the user plus `invitation_queued: bool`. No `temp_password` key.
- **Administrator**: unchanged (temporary password, `must_change_password`,
  emailed, `temp_password` in the response) - the code door never signs an
  Administrator in, so an Administrator needs a password. The address need not
  be Gmail.
- Activity line as today (`log_activity` for the create).

### B3. Fields the screen needs

`UserSerializer` already returns `has_password`, `verification_pending`,
`self_signup`, `last_login`, `created_at`(check), `google_linked`. Add whatever
is missing for the strip and the "New" mark: `created_at` (or `date_joined`).
Nothing else server-side for the strip: it is counted from `/users/`.

### B4. Route table and docs

Regenerate `config/tests/route_table.json` the way CLAUDE.md says
(`ROUTE_TABLE_WRITE=1 ... test_every_route_is_decided`, no `--parallel`) and
read its diff: only the removed routes disappear, nothing else moves.

## Frontend

### F1. What goes

- `pages/AccessRequests.jsx`, its tab and import in `Users.jsx`, the
  `useOpenFromLink('tab','requests')`, "Approve or decline…" in the row menu,
  every `setTab('requests')`; the `requested` lifecycle entry and bucket.
  `Users.jsx` needs no tabs at all now: drop the `Tabs` and `tab` state.
- `pages/ConfirmRequest.jsx` and its `/signup/confirm` route (`App.jsx`).
- `pendingAccess` everywhere: `CensusContext` (the `/users/pending-count/`
  fetch, state, `refreshPendingAccess`), the nav badge (`config/nav.js`
  `badge: 'pendingAccess'`), `AppHeader.jsx`, `Sidebar.jsx`, `GlobalSearch.jsx`
  (the "Review access requests" action and its Needs-you entry),
  `AdminConsole.jsx` (`accessCount`, the `access_requests` key in the People
  group), `consoleParts.jsx` (`access_requests` entry), `ConsoleActions.jsx`
  ("Review access" button; the Accounts group keeps Add user, Reset a password,
  Transfer records). Anything in `api/auth.js` for the removed endpoints.
- The subtitle "Accounts, roles and the access queue - the only access control
  this system has" -> "Everyone who can sign in, what they can reach, and who
  is new."

### F2. The revamped screen (`pages/Users.jsx`)

Keep what works: the table, sort, search, role filter, the drawer with its
facts and recent activity, role change with its confirmation, deactivate /
reactivate, the deep links `?edit=`, `?new=1`, `?reset=`, the last-admin
guard, `useConfirm`, `useNotice`. Change:

1. **Overview strip** at the top of the card: tiles, each a button that sets
   the filter (and shows as pressed, `aria-pressed`): **Active** (with a small
   by-role breakdown line: "4 SW · 2 Psych · 1 Officer · 1 ISA" using
   `ROLE_META` short labels), **Setting up**, **Needs verifying**
   (psychologists with `verification_pending`), **New this week** (self
   sign-ups, `self_signup` and created within 7 days), **Not signed in 30+
   days** (active, `last_login` null or older than 30 days, created more than
   30 days ago - the console's "dormant" rule), **Deactivated**. A tile with 0
   is shown quietly, not hidden (so the layout does not jump). The existing
   status chips row is replaced by this strip; "All" is a plain "Show
   everyone" link when a tile is pressed. Four to a row from ~680px, two below,
   like the console.
2. **"Signs in with" column** replacing "Sign-in"/Google: Administrator or an
   account with `has_password` -> "Password" (non-admin with a password:
   "Code or password"); everyone else "Emailed code". Sort keeps working.
3. **"New" mark**: a small badge beside the name for a self sign-up created in
   the last 14 days (the console's `new_accounts` window). On those rows a
   visible **Remove** button (outlined, small) that runs the existing
   Deactivate confirmation - the owner's "remove the account if suspicious".
4. **Verify in the drawer and the menu**: a psychologist with
   `verification_pending` shows an amber line in the drawer ("Not verified yet -
   social workers cannot send this psychologist cases") with a **Mark as
   verified** button (`POST /users/<id>/verify/`, ask first with `useConfirm`,
   then reload, end with a toast), and "Mark as verified" in the row menu. The
   row shows a "Needs verifying" badge.
5. **Create account becomes "Invite someone"** (button label "Invite
   someone", drawer title "Invite someone"): fields Gmail address, first name,
   middle name (optional), last name, role (Staff, Psychologist, Officer,
   Administrator via `roleLabel`), mobile optional if the form already has it.
   Hint under the address: "They sign in with this Gmail address and a code we
   email them. No password." For Administrator the hint becomes "An
   administrator signs in with a password: you will get a temporary one to hand
   over." and the address need not be Gmail (let the server decide; show its
   400 beside the field). After success: for a non-admin an end dialog
   (`useNotice`) "Invitation sent" / "Account created - the email could not be
   sent; tell them to sign in at <site> with their Gmail" depending on
   `invitation_queued`; for an Administrator the existing temporary-password
   modal, unchanged. `?new=1` opens this.
6. **"Issue temporary password"** only where `has_password` is true (already
   so) - keep; the `?reset=` link keeps its rules.
7. Status labels: drop "Awaiting approval" and "Pending first sign-in" wording
   only where it no longer applies; keep "Setting up", "Active", "Deactivated",
   "Request declined" (older archived requests still exist and are filed under
   Deactivated's tile, with their own label in the row).

Accessibility as the rest of the app: tiles are real buttons with
`racco-btn`, counts in their accessible name, axe-core clean, no horizontal
scroll at 390px, rows stay usable as cards under 640px if they are today.

## Docs

CLAUDE.md: "Getting an account" (the old doors that stay: remove the access
request queue bullets, say 0024 deleted pending requests and the Google door
refuses unknown accounts), "The ISA's admin console" (no Access requests queue,
no "Review access" button, footer Accounts group), and a short "User
Management (revamped 16 Dec 2026)" section with the screen's rules above.

## Done means

- `manage.py test --parallel 4` green on SQLite AND on PostgreSQL 16
  (`DATABASE_URL=postgres://postgres:pg@localhost:5432/postgres`; start it with
  `pg_ctlcluster 16 main start`, stop it after).
- `makemigrations --check` clean; route table regenerated and its diff only
  removes the dropped routes.
- `npm run lint` 0 errors, `npm run build` OK, and the Users page, the
  Dashboard (ISA) and /login load in a browser with no console errors.
