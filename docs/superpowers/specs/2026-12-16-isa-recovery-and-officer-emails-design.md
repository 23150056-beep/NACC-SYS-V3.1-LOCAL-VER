# ISA recovery key and the RACC Officer's emails

16 Dec 2026. Owner's choices (asked the same day):

- ISA recovery: **"Server reset key"**, nothing emailed.
- Officer emails: **"Declined, nobody holds it"**, **"Weekly unheld count"**
  and **"Transfer made by the ISA"**.

Pushing to the live repository is out of scope for this work (owner, the
same day).

## Part 1: the ISA recovery key

### Why

The ISA signs in with a password only. A mailed code never signs in an
Administrator, so a mail outage cannot lock out the person who would fix it.

There can be only one active Administrator. An invited successor archives the
old account at their first sign-in (`accounts/serializers.py
_complete_admin_takeover`), so a "second ISA" is not a backup.

A forgotten password therefore had no way back. The demo's free plan has no
Render shell, so `manage.py changepassword` cannot be run there either.

### The rule

`accounts/isa_recovery.py`, one function `recover_from_env(stdout)`, and two
callers:

- **`boot_tasks`** calls it as a new last step, `==> ISA recovery`. Only
  `boot_tasks.py` changes; `entrypoint.sh` already runs boot_tasks and must
  not be touched.
- **`manage.py recover_isa`** calls it on the local copy, where `run-local.bat`
  does not run boot_tasks. It reads the same variables from the environment
  or `.env`. It also takes `--dry-run`, which says what would happen and
  changes nothing.

What it does:

- **It reads `ISA_RECOVERY_PASSWORD`.** Unset or empty means do nothing and
  print nothing beyond the step line.
- **A value shorter than 12 characters is refused.** The deploy log says why,
  and nothing changes.
- **Each value is used once.** A new model,
  `IsaRecoveryUse(digest unique, used_at, user FK SET_NULL)`, is added by an
  additive migration, accounts 0025.
  - The digest is an HMAC-SHA256 of the value, keyed by SECRET_KEY. The value
    itself is never stored.
  - If the digest is already there, print "already used; remove
    ISA_RECOVERY_PASSWORD" and change nothing.
  - Without this rule, a variable left set would reset the ISA's new password
    on every wake-up of the free instance.
- **The target is the single ACTIVE Administrator.**
  - With exactly one, that is the target.
  - With none (for example after an unfinished handover), `ISA_RECOVERY_EMAIL`
    must name an Administrator account. It is moved back to ACTIVE through
    `USER_LIFECYCLE.move` with `extra=is_active`, the lifecycle's own door.
  - With more than one, `ISA_RECOVERY_EMAIL` must name which.
  - Anything ambiguous is refused, with one sentence in the log.
- **The effect on the target account:**
  - `set_password(value)`
  - `must_change_password=True`, so the gate forces a new password at the
    first sign-in.
  - Every session ends: `pwd` changes with the password hash.
  - Saved with `update_fields`.
- **It records the use:** the `IsaRecoveryUse` row, plus one SECURITY
  `ActivityLog` line.
  - The line has a new kind `recovery`, actor null, and the label
    "Administrator password reset with the server recovery key".
  - The console's security log words it by its kind and never by its text.
    Add the kind to that reader and to `utils/activity.js` if it reads kinds.
- **What it prints:** one line, `==> ISA recovery: password reset for
  a***@domain`, with the address masked. It never prints the password.
- **It never fails boot.** Any exception is printed as a single line and the
  server still starts. A recovery that cannot run must not take the whole demo
  down.
- **The lockout:** an address lock or a name lock lives in the per-process
  cache, so the restart that applies the key clears it anyway. No extra code
  is needed; say so in the docs.
- **Under `manage.py test`** it is called only by its own tests.

### The console says when the key is still set

`admin_overview` adds `recovery_key_set` (a bool, never the value).
AdminConsole shows an amber line under Health when it is true: "The recovery
key (ISA_RECOVERY_PASSWORD) is still set on the server. Remove it now that you
are back in."

### Docs

Add "If the ISA cannot sign in" to docs/LOCAL-SETUP.md, and to
docs/CLOUD-DEPLOYMENT.md as reference only. The steps:

1. Set `ISA_RECOVERY_PASSWORD` to a temporary value of 12+ characters. On
   Render: the API service, Environment, Save, then Manual Deploy → Restart.
   Locally: put it in `.env` and run `manage.py recover_isa`.
2. Sign in with the ISA's email and that value, then choose a new password.
3. Remove the variable.

Anyone with Render access can do this. That is the point, and it is the only
trust boundary.

Add a CLAUDE.md bullet under "Signing in" or "Getting an account".

### Tests (`accounts/tests/test_isa_recovery.py`)

- Unset does nothing.
- A value under 12 characters is refused.
- It resets the active Administrator: the new password works, the old one
  does not, the account is flagged, and an old token is refused.
- The same value a second time does nothing, even after the ISA has changed
  the password since.
- A different value works again.
- With no active Administrator and no email given, it refuses.
- With an email given, it reactivates that Administrator.
- Two active Administrators without an email are refused.
- `ISA_RECOVERY_EMAIL` naming a non-Administrator is refused.
- The log line has its kind, and the output never contains the password.
- An exception inside it does not escape `boot_tasks`; patch to prove this.
- The `recovery_key_set` flag in the overview.
- The new migration runs on PostgreSQL 16 too.

## Part 2: the RACC Officer's emails

### The new kinds

Three new `KINDS`, appended, for `Role.OFFICER`. Keys are never renamed.

| key | label | fired from |
|---|---|---|
| `declined_unheld` | A psychologist declines a record nobody holds | `assignment.decline` |
| `weekly_unheld` | Weekly: records with no social worker | the sweep |
| `isa_transfer` | The ISA moves records | `transfer.py` |

Every email goes to every ACTIVE Officer who `wants()` it. The usual rules
all apply:

- No child's name anywhere, only the case reference.
- No decline reason: free text can name people. The email says "Open the
  record to read why."
- The usual safety line.
- No sign-in link.
- `by=` is always passed.

### `declined_unheld`

Fired from `children/assignment.py decline` after the decline is saved.
Condition: the child has no `social_worker`, or the holder's account is not
ACTIVE.

When an active social worker holds the record, they already get
`case_declined`, so the Officer gets nothing. Never for the Officer's own
action; an Officer cannot decline anyway.

- `by` = the psychologist.
- Facts: case reference, psychologist's name (`entered_name`), when.
- Button: the child's page, using the same path the other emails use for a
  child.

### `weekly_unheld`

Sent once per ISO week per Officer: on or after Monday 8:00 AM in
`TIME_ZONE`, only when the count of ACTIVE children with no `social_worker`
is above 0.

- **Claimed by inserting a row** into a new table `WeeklyDigestSent(user,
  week "YYYY-Www", kind)`, unique (user, week, kind). This is an additive
  migration, accounts 0026. If the email does not queue, the row is deleted,
  the same way `claim_answer_mail` gives a claim back.
- **It is run by:**
  - `maybe_sweep()`, the activity feed's once-a-minute sweep.
  - `send_session_reminders`.

  The demo has no cron. The keep-awake pinger does not load the feed, but the
  first Officer or anyone else who opens the app on Monday does.
- **Wording:** "N active records have no social worker." Button "Open the
  casework desk", pointing at the Officer's Dashboard path where the desk
  mounts.
- **The count is computed once per sweep,** not once per Officer.
- **`by`:** the Officer themselves, or whatever the code's existing
  system-sent pattern is. Follow what the code already does and say which.
  The per-recipient limit must not be able to hold a weekly email forever.

### `isa_transfer`

Fired in `children/transfer.py` beside `records_transferred`, only when the
actor's role is Administrator. A move made by an Officer emails no Officer.

- `by` = the ISA.
- Wording: "<ISA name> moved N records from A to B."
- Button: "Open the casework desk".
- One email per move, however many records moved.

### On screen

My Profile's Email notifications card now mounts for every role. Simplify the
condition and its comment.

Check the RACC Officer section of CLAUDE.md and of the Officer design note:

- "receive any notification email (no `KINDS` entry, decision 9)" becomes the
  three kinds.
- "Left open" loses that line.
- The Email notifications section lists them.
- The Officer note's "Not done, suggested" marks them built.

### Tests

- The catalogue and role-order tests are updated, not loosened.
- **`declined_unheld`:**
  - Unheld record → Officers emailed.
  - Held by an active SW → no Officer email.
  - Held by an archived SW → Officers emailed.
  - Opted-out Officer → nothing.
  - Archived Officer → nothing.
  - The planted-text privacy test covers it, with the reason text planted too.
- **`weekly_unheld`:**
  - Sends on Monday after 8 AM (a pinned clock, never the wall clock).
  - Not on Sunday.
  - Not before 8 AM.
  - Not twice in a week, including two sweeps back to back.
  - Again the next week.
  - Not when the count is 0.
  - A failed queue gives the claim back.
- **`isa_transfer`:** an ISA's move → Officers emailed once; an Officer's move
  → no Officer email.
- The route table should not change. If it does, say why.

## Done means

- The full backend suite is green on SQLite and on PostgreSQL 16.
- `makemigrations --check` is clean.
- Frontend lint has 0 errors and the build is OK.
- Nothing is committed and nothing is pushed.
- `render.yaml`, `entrypoint.sh`, Dockerfile and `.github` are untouched.
