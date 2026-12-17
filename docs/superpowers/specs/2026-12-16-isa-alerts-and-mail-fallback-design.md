# ISA alerts and a mail fallback (16 Dec 2026)

Owner's go-ahead ("proceed on your recommendation, email setup and ISA
alerts"), after the Gmail code sign-in and the User Management revamp.

## Finding that changed part 1

Render's free web services block outbound SMTP (ports 25, 465, 587) since
26 Sep 2025 (Render changelog "free web services will no longer allow outbound
traffic to SMTP ports"; Render article "can I send email over SMTP from
Render"). So `GMAIL_APP_PASSWORD` on the free demo would make every mail - every
sign-in code - time out, because `mail_transport()` prefers Gmail when it is
set. Brevo works because it is an HTTPS API (port 443). The lasting fix for
deliverability is a sender on an agency-controlled domain verified in Brevo
(SPF/DKIM/DMARC), which is the owner's to arrange; nothing in code replaces it.

## Part 1: Gmail falls back to Brevo

- `children/notifications.py _post`: when the transport is Gmail and
  `_send_smtp` returns False, and Brevo is configured (`BREVO_API_KEY` set),
  log one WARNING ("Gmail <description> failed; sending through Brevo
  instead") and send the same payload through the Brevo path; return its
  result. Refactor the Brevo half of `_post` into `_send_brevo(payload,
  description)` so both paths call it and the attachment retry stays.
  With no Brevo key, Gmail's failure stands (False), as today.
- Mind the time: `_send_smtp` already has `EMAIL_TIMEOUT` (15 s). Mail is sent
  on background threads (sign-in codes since 25429c8), so 15 s + Brevo is
  acceptable; do not add a second timeout.
- The admin console's email health row / Test button (`children/notifications`
  test function near line 241): when Gmail is the transport, a failed test
  that then succeeded through Brevo should say so in words ("Gmail could not
  be reached; sent through Brevo instead. On Render's free plan Gmail cannot
  be used - remove GMAIL_APP_PASSWORD."). Read the existing function and keep
  its return shape.
- Docs: `docs/LOCAL-SETUP.md`'s Gmail app password section and CLAUDE.md's
  "Mail transport" bullet gain one sentence: Gmail sending works on the local
  copy and on a paid Render instance, never on Render's free plan, which
  blocks SMTP; there the fallback sends through Brevo.
- Tests: Gmail failing + Brevo configured -> Brevo called once, True; Gmail
  failing + no Brevo -> False and Brevo not called; Gmail succeeding -> Brevo
  never called. Patch the network calls; never reach the network.

## Part 2: the ISA is told when someone new finishes setting up

- **Two new catalogue entries** in `accounts/email_notifications.py KINDS`,
  `Role.ADMINISTRATOR`, appended at the end (keys are never renamed):
  - `psychologist_to_verify`, label "A psychologist waits to be verified",
    description "When someone signs up as a psychologist. Social workers cannot
    send them cases until you mark them verified in User Management."
  - `new_account`, label "Someone new signs up", description "When someone
    signs up with Gmail and finishes setting up as a social worker, so you can
    remove the account if it looks wrong."
  Update `kinds_for`'s docstring (the ISA now has two). The test that pins
  the list is updated, not loosened.
- **Fired from `SetupView.post`** (`accounts/code_views.py`), after the
  transaction commits and the account is ACTIVE (use
  `transaction.on_commit` or place it after the atomic block, as the existing
  log lines are), only for a self sign-up finishing set-up (that is the only
  thing SetupView does). Psychologist -> `psychologist_to_verify`; Staff ->
  `new_account`. Recipients: every ACTIVE account whose role is Administrator
  (`wants()` decides each; normally one ISA). Never for an account the ISA
  invited (that goes through `UserViewSet.create`, not here).
- **Through `notify(...)`** like every other kind, with `by=` the new account
  (the email limits count per actor; a script signing up repeatedly is held
  by them). Read `notify`'s signature and an existing caller
  (e.g. `request_withdrawn`) and follow it. Content - no child data exists
  here anyway:
  - subject: "A psychologist is waiting to be verified" /
    "Someone new signed up: <name>"
  - facts: Name (`accounts.display.entered_name`), Gmail address, Role (the
    on-screen label: "Psychologist" / "SW (Staff)"), Signed up (date in
    `TIME_ZONE`, 12-hour clock via `config.clock`).
  - paragraphs: for the psychologist, "Social workers cannot send them cases
    until you mark them verified. Open User Management, choose Needs
    verifying, and press Mark as verified if you know them."; for the social
    worker, "They can use NACC SYS now. If you do not recognise them, open User
    Management and press Remove beside their name - it deactivates the
    account and keeps anything they recorded."
  - button: "Open User Management" to `/users?tile=verify` (psychologist) or
    `/users?tile=new` (social worker), going through `render()`'s usual `for=`
    and the standard safety line. No sign-in link, ever.
  - Sending is fire-and-forget through the existing queue (`notify` already
    does what other kinds do); a mail failure must never fail set-up.
- **Frontend**: `pages/Users.jsx` reads `?tile=` once with the existing
  `useOpenFromLink` pattern: `verify` -> the Needs verifying tile pressed,
  `new` -> New this week pressed (use the strip's own keys; read
  `pages/users/OverviewStrip.jsx` / `accountTiles.js` for them), then clears
  the parameter. Unknown values are cleared silently.
  My Profile's Email notifications card: check it shows for the ISA now that
  `kinds_for` returns two entries (`GET/PUT /api/auth/me/email-notifications/`
  accepts the caller's role's keys only, which now include these two). If the
  card is hidden for administrators, show it.
- **Tests** (backend): a psychologist finishing set-up emails the ISA once with
  `psychologist_to_verify`; a social worker -> `new_account`; an ISA who opted
  out gets nothing; an archived ISA gets nothing; an invited account
  (`POST /api/users/`) emails no ISA alert; the email text contains no
  sign-in link and the button path is the `/users?tile=` one; set-up still
  answers 200 when the send raises. Run on SQLite AND PostgreSQL 16.
- **Route table**: no route changes expected; if the email-notifications
  endpoint's cells move, regenerate and read the diff.
- **CLAUDE.md**: Email notifications section - the ISA now gets these two kinds
  (replace "The ISA and the RACC Officer get none yet"), and the fallback in
  "Mail transport".

## Done means

Backend full suite green on SQLite and PostgreSQL 16 (start with
`pg_ctlcluster 16 main start`, user postgres password `pg`, stop after);
`makemigrations --check` clean (no model change is expected - EmailOptOut
stores the key as text; if a choices change needs a migration, make it
choices-only); frontend lint 0 errors and build OK.
