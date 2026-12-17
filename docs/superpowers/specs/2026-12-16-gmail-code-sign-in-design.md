# Gmail sign-up and emailed-code sign-in

Owner's request, 16 Dec 2026: sign-up needs only a Gmail address, proved by a
code mailed to it; after sign-up the person signs in, and a NEW account first
picks its role and fills in its details before it reaches the system. Later
sign-ins go straight in.

## Decisions (owner, 16 Dec 2026)

- **Gmail only.** `@gmail.com` (and `@googlemail.com`, folded to gmail.com).
- **No passwords for Social Workers and Psychologists.** Every sign-in mails a
  fresh 6-digit code.
- **No approval queue for new accounts.** A Social Worker is in as soon as
  setup is finished. A Psychologist can sign in and work, but is NOT offered in
  the psychologist picker (and cannot be asked to take a child) until the ISA
  ticks "License checked" against their PRC number.
- **The ISA reviews after the fact**: an admin-console tile "New accounts"
  (self sign-ups in the last 14 days) with Remove (= archive; an archived
  address can never sign up again) and, for psychologists, "License checked".
- **The Google button is removed** from /login and /signup. The backend Google
  endpoints stay untouched (live infrastructure, CLAUDE.md "Scope").
- **The ISA (Administrator) keeps password sign-in**, so a mail outage cannot
  lock out the person who would fix it.
- **Existing accounts with a usable password keep password sign-in** (H a).
  They may also use a code if their address is Gmail.
- **Requests already PENDING stay in Access Requests** and are finished there
  under the old rules (F). The old typed sign-up form is gone, so no new ones
  arrive; the old verify/resend endpoints stay for those applicants.
- **Mail goes through a Gmail app password when one is set**, else Brevo, else
  the console log line (unchanged).

## Flow

```
/signup   email  -> code  -> "Account created. Sign in to finish setting up."
/login    email  -> code  -> (new account) Set up your account -> in
                           -> (set-up account) in
          "ISA or older account? Sign in with a password" -> the old form
```

## Backend

### Address rules - `accounts/gmail.py`
- `normalise(raw) -> str | None`: strip, lowercase; domain must be `gmail.com`
  or `googlemail.com` (-> `gmail.com`); local part: drop everything from the
  first `+`, remove dots; what remains must be 6-30 of `[a-z0-9]` (Gmail's own
  rule). Anything else -> None.
- `User.email_key` (new, `CharField(max_length=254, null=True, unique=True)`):
  for a Gmail address the normalised form, for any other address the address
  lowercased. Set in `User.save()` from `email` every save. Migration backfills
  every row; a collision during backfill leaves the LATER row's key NULL
  (logged) rather than failing the migration.
- The account stores the address as typed (lowercased); `email_key` is what
  uniqueness and lookups use. `j.doe@gmail.com`, `jdoe@gmail.com` and
  `jdoe+x@googlemail.com` are one inbox and one account.

### Codes - `accounts/email_codes.py`, model `EmailCode`
- Row keyed by (`email_key`, `purpose`) unique, purpose `signup` or `signin`.
  Fields: `email` (where it was mailed), `code_hash` (HMAC-SHA256 with
  SECRET_KEY; the code itself is never stored), `tries`, `expires_at`,
  `last_sent_at`, `window_started_at`, `sent_in_window`, `created_at`.
- Code: 6 digits, `secrets`. Life 10 minutes. 5 wrong guesses burn it. Resend
  at most once a minute and 5 an hour per row; a resend while a code is still
  live mails a NEW code (we no longer hold the old one) and resets tries.
  Used once: a correct guess deletes the row.
- Per-IP counters: reuse `signup_limit` (`ip_is_throttled`/`register_attempt`
  for sign-up requests, `resend_is_throttled`/`register_resend` for sign-in
  code requests, `confirm_is_throttled`/`register_confirm_failure` for wrong
  codes).
- The mail: subject "Your NACC SYS code: 123456" (sign-in) / "Confirm your
  email for NACC SYS" (sign-up); body says the code, that it expires in 10
  minutes, "If you did not ask for this, ignore this email - nobody can sign in
  without the code.", and the standing safety line. No link, no button.

### Endpoints (all `AllowAny`, `authentication_classes = []`)
1. `POST /api/auth/signup/start/` `{email}`
   - Not a Gmail address -> 400 `{email: "Use a Gmail address (name@gmail.com)."}`
     (this is about the shape, so saying it leaks nothing).
   - Otherwise ALWAYS 202 `{detail: SIGNUP_SENT}` where SIGNUP_SENT = "If that
     address can be registered, a code is on its way to it. Check your inbox
     (and Spam)." A code is mailed only if no User has that `email_key`
     (taken, archived, pending: nothing is sent - the one-refusal rule) and
     the per-row and per-IP limits allow, and `signup_limit.queue_is_full()`
     (now also counting SETUP accounts) is not hit.
2. `POST /api/auth/signup/confirm/` `{email, code}`
   - Right code -> creates the User: `email`, `username=email`,
     `status=SETUP` (new status, see below), `role=None`,
     `set_unusable_password()`, `email_verified=True`, `self_signup=True`
     (new BooleanField default False). 201 `{detail: "Account created. Sign
     in to finish setting up.", state: "created"}`. Security ActivityLog line,
     kind `self_signup` (new `ActivityLog.KIND_SELF_SIGNUP`), label
     "<email> - signed up".
   - Anything else -> 400 `{detail: REFUSAL}` - one sentence for every
     failure (wrong, expired, burned, address now taken).
3. `POST /api/auth/code/request/` `{email}`
   - ALWAYS 202 `{detail: "If that address has an account, a sign-in code is
     on its way to it."}`. Mails a `signin` code only to a User found by
     `email_key` (normalise if Gmail, else lowercase) whose status is ACTIVE
     or SETUP and whose role is not Administrator. Respects `lockout.is_locked`
     (locked -> send nothing, same answer).
4. `POST /api/auth/code/verify/` `{email, code}`
   - `lockout.is_locked(email, ip)` -> 429 with the same sentence LoginView
     uses.
   - Wrong -> `lockout.register_failure` (and log lines exactly as
     `LoginView._register_failure` writes them - factor that into a shared
     function), 400 REFUSAL.
   - Right, user ACTIVE -> `clear_failures`, 200 `{refresh, access, user}`
     exactly like LoginView (tokens via `LoginSerializer.get_token`, so `pwd`
     and role claims are identical), `ActivityLog.LOGIN` line, `last_login`
     stamped.
   - Right, user SETUP -> 200 `{state: "setup_required", setup_ticket,
     email}`. The ticket is `django.core.signing.TimestampSigner(salt=
     "accounts.setup")` over `"<user.id>:<user.get_session_auth_hash()>"`,
     valid 30 minutes. No JWT: a roleless account is refused by
     `authentication.py` on purpose and stays refused.
5. `POST /api/auth/setup/` `{setup_ticket, role, first_name, middle_name,
   last_name, phone, license_number, license_valid_until}`
   - Bad/expired ticket, or user no longer SETUP -> 400 "This set-up link has
     expired. Sign in again to get a new code."
   - `role` must be "Staff" or "Psychologist" (the stored names). Administrator
     or anything else -> 400.
   - first and last name required, `refuse_unreadable` on all names;
     middle optional. `phone` optional, validated by the existing
     `accounts/phone.py` normaliser if given (stored unverified - verification
     stays on My Profile). Psychologist: `license_number` and
     `license_valid_until` required (date, not in the past); Staff: optional
     (the SCSR prints it). Stored on `UserProfile`.
   - Then: role set, `status=ACTIVE`, 200 `{refresh, access, user}`, ActivityLog
     line kind `self_signup`, label "<name> - finished setting up as <role>".
6. Password sign-in (`/api/auth/login/`) unchanged.

### New status `SETUP`
`User.SETUP = "setup"` in STATUS_CHOICES ("Setting up"). `is_active` stays
`status == ACTIVE`, so a SETUP account can never authenticate. Everything that
lists people must not show SETUP accounts as staff: check UserViewSet list
(show them on the Users screen with status "Setting up"), PsychologistListView,
admin_overview workload/dormant counts, email/SMS recipients. Grep for
`User.PENDING` and `status=User.ACTIVE` and decide each.

### Psychologist licence check
- `UserProfile.license_checked_at` (DateTime null) and `license_checked_by`
  (FK User null, SET_NULL). Migration marks every EXISTING psychologist checked
  (`license_checked_at=now`, by NULL) so nothing changes for them.
- `User.is_offerable_psychologist()` / a queryset helper: role Psychologist,
  ACTIVE, and (not `self_signup` or `license_checked_at` set).
- `PsychologistListView` lists only offerable ones. The server refuses asking
  an un-checked psychologist: wherever `children/assignment.py` and the child
  serializer validate the picked psychologist (assignment.py ~line 45,
  serializers.py ~line 354), an un-checked one is 400 "This psychologist's
  licence has not been checked yet." The picker and the refusal use the SAME
  helper.
- `POST /api/users/<id>/check-license/` (Administrator only): psychologist
  with a license number -> sets the fields, ActivityLog kind
  `license_check`. Idempotent.
- An un-checked psychologist sees a banner on their Dashboard: "Your PRC
  licence has not been checked by the ISA yet. Until it is, social workers
  cannot send you cases."

### Removing a suspicious account
Use the existing `archive` action. An archived `email_key` can never sign up
again (start sends nothing) and cannot request a code.

### Admin console
`accounts/admin_overview.py` gets two queues in "People waiting on you":
- `new_accounts`: users with `self_signup=True`, created in the last 14 days,
  not archived - name/email, role or "Setting up", created when. Count
  exact, rows cut to ten, newest first.
- `licence_checks`: self-signed-up ACTIVE psychologists without
  `license_checked_at` - name, licence number, valid until.
Front end (`AdminConsole.jsx` QUEUES map and the 'people' group keys): rows
carry "Open" (-> `/users?edit=<id>`), and for licence rows a "Licence checked"
button (confirm, then POST check-license, then refresh with `fresh: true`).
Remove is done from the Users drawer (existing Archive). The `temp_passwords`
tile stays.

### Cleanup
`accounts/signup_cleanup.py prune()`: delete `EmailCode` rows expired more
than a day; delete SETUP users created more than 7 days ago that never
finished (they hold nothing: no role, no records - assert no related rows of
consequence, or skip them). Run at most hourly per process from the sign-up
start / code request paths (same pattern as `assistant/retention.py`), and as
`manage.py prune_signups [--dry-run]`.

### Mail transport
`children/notifications.py _post(payload, description)` is the one door every
email uses. Add: if `GMAIL_APP_PASSWORD` (and `GMAIL_USER`, default
`BREVO_SENDER_EMAIL`) are set, send via Django `EmailMultiAlternatives` over
`smtp.gmail.com:587` STARTTLS (settings `EMAIL_HOST`, `EMAIL_PORT`,
`EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` set from those env
vars, `EMAIL_TIMEOUT=15`), converting the Brevo payload (sender, to,
subject, htmlContent, textContent, attachment[{name, content(base64)}]) -
the `.ics` attachment must keep `text/calendar; method=REQUEST`. Same return
contract as the Brevo branch (True/False, never raises). Else Brevo; else the
console WARNING line. The admin console's email health row and EmailConfigTest
say which transport is in use ("Gmail" / "Brevo" / "off").
`docs/LOCAL-SETUP.md` gets a "Sending real email (Gmail app password)"
section; `.env.example` (if present) gets the two variables.

## Frontend
- `pages/Signup.jsx`: rewritten. Step indicator "1 Email - 2 Code - 3 Done".
  Email box with Gmail hint and client-side shape check (mirror of
  `normalise`), Send code -> code box (6 digits, numeric keypad, paste
  friendly), "Send a new code" (disabled 60 s with countdown, aria-disabled
  pattern), Confirm -> done card with "Go to sign in" (to `/login?email=`).
  No Google button, no password, no name fields.
- `pages/Login.jsx`: default door is email -> code. Step indicator "1 Email -
  2 Code (- 3 Set up for a new account)". Link "ISA or older account? Sign in
  with a password" switches to the existing password form (kept as is,
  forced-password-change gate included). Google button and its role prompt
  removed. On `setup_required` show the setup step (new
  `pages/login/AccountSetup.jsx`): role as two big choices (Social Worker /
  Psychologist, through `roleLabel` wording "SW (Staff)" is NOT used here -
  plain words), names, mobile (optional), PRC licence number and valid-until
  (required for Psychologist, optional for SW), Finish -> tokens stored the
  same way a password login stores them (AuthContext gets
  `loginWithTokens(data)` or similar, shared with the existing paths), then
  navigate as a normal login does (`returnPath`). Keep the `SlowSignIn`
  waking-server note working on the code request too. Keep `/login` never
  borrowing a session.
- `api/` helpers for the five endpoints.
- `AccessRequests.jsx` stays (legacy queue). Users screen shows "Setting up"
  status, and hides "Temporary password" for accounts without a usable
  password (UserSerializer gains `has_password`).
- Psychologist Dashboard banner for an unchecked licence (`user.license_pending`
  from UserSerializer/me).

## Tests (backend, new files under `accounts/tests/`)
gmail normalise table; one account per inbox; start never reveals a taken
address (identical responses, no mail sent); code life/guesses/resend limits;
code hashed at rest; confirm creates SETUP; SETUP cannot get a JWT by any door
(password login, refresh, code verify returns ticket only); ticket expiry and
tamper; setup refuses Administrator; psychologist licence required; setup
returns working tokens; ISA cannot request a code; lockout applies to codes;
archived address can neither sign up nor sign in; picker and assignment
refuse an un-checked psychologist and accept after check-license; existing
psychologists are checked by migration; admin overview queues; prune;
Gmail SMTP transport with `locmem` backend (attachment kept); a test that no
response body differs between taken and free addresses.

## CLAUDE.md
Replace "Getting an account" and the start of "Signing in" with the new rules;
mention `EmailCode`, `SETUP`, licence check, Gmail transport.

## Revised 16 Dec 2026: verification instead of a licence check

Written after merging `cloud-setup` into this work. The owner removed the PRC
licence from the product on 17 Nov 2026 (accounts 0019 dropped
`license_number` and `license_valid_until`), and decided the same day this
design was merged: **the ISA verifies a self-signed-up psychologist; nobody
checks a licence.** Everything above about the licence is superseded by this
section; the rest of the design stands.

- **Nothing about a licence is asked or stored.** Set-up takes the role (Staff
  or Psychologist), names and an optional mobile. The set-up screen has no
  licence fields, the endpoint ignores any it is sent, there is no
  duplicate-licence check and no "changing the number resets the check".
- **`UserProfile.verified_at` and `verified_by`** replace
  `license_checked_at/_by` (the migrations were never deployed, so 0021
  creates the new columns directly). Migration 0022 marks every psychologist
  that exists when it runs as verified, so nothing changes for them; only a
  psychologist who signs up on their own afterwards waits.
- **One rule, `accounts/verification.py`**: `offerable_psychologists()`
  (active psychologists who are not self-signed-up, or are verified),
  `is_offerable_psychologist(user)`, `verification_pending(user)` and
  `NOT_VERIFIED`, "This psychologist has not been verified by the ISA yet."
  The picker, the child serializer and `assignment.request_assignment` use it,
  as before.
- **`POST /api/users/<id>/verify/`**: ISA only, idempotent, a psychologist
  only (400 for anyone else), activity kind `verified` ("<name> - verified";
  the security log words it "Verified the psychologist <name>"). Replaces
  `check-license/`.
- **`UserSerializer.verification_pending`** replaces `license_pending`. The
  psychologist's Dashboard banner reads "The ISA has not verified your account
  yet. Until then, social workers cannot send you cases." The set-up screen's
  info box says the same in the future tense.
- **Console queue `psychologists_to_verify`** replaces `licence_checks`: label
  "Psychologists to verify", hint "Not offered to social workers until
  verified" (or "Every psychologist is verified"), rows with the name and when
  they signed up, an "Open" link to the account and a "Verified" button (confirm,
  POST verify, refresh).
- **The RACC Officer.** Set-up offers only `capabilities.CLAIMABLE_AT_SIGNUP`
  (Psychologist and Staff). The code door serves every ACTIVE account except
  the Administrator's, so an Officer, or an account approved earlier as a Google
  request, can sign in by a mailed code now that the Google button is off the
  screens. The Google endpoints are untouched.
- **Demo reset (accounts 0023)** removes every account but the Administrator,
  Officers included, and depends on the latest migration of every app with a
  relation to the user model on the merged tree. The case study app is gone, so
  it is no longer in the list of apps whose authorship is moved to the ISA.
