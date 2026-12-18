# Password or code: one sign-in page (18 Dec 2026)

Owner's request: people who cannot receive the emailed code, or do not want
to use it, can sign in with a password they made inside NACC SYS. A new
layout that is easier to understand.

## Owner's decisions (18 Dec 2026)

1. **Layout: a password box with a link.** One card: Email, Password,
   Sign in; under it "Email me a code instead". Not tabs, not a two-step
   chooser.
2. **A password is optional, made at set-up or later.** Set-up asks "Also
   make a password? (optional)". My Profile can make, change or remove one
   at any time. The emailed code always keeps working (except for the ISA,
   whose account never takes a code).
3. **Forgot password: code, then a new password.** "Forgot password?" emails
   a code; after it the person is signed in and asked for a new password,
   which they may skip.

## What exists already

- `POST /api/auth/login/` (`LoginView`, `LoginSerializer`) is the password
  door and already serves any ACTIVE account with a usable password; the
  lockout, `pwd` claim and role claim are shared with the code door.
- `POST /api/auth/change-password/` (current + new) is used by the
  `must_change_password` gate. Unchanged.
- A code-only account has `set_unusable_password()`. Users shows "Signs in
  with" from `has_password` ("Code or password" for a non-admin with one).

## Server

### The password door finds an inbox, not a spelling
`LoginSerializer.validate` resolves what was typed through
`gmail.email_key()` to the account's stored username before authenticating,
so `jdoe@gmail.com` signs in `j.doe@gmail.com` (the code door already does
this). `LoginView` keys its lock by the same normalised key (a non-email
value: lowercased as typed), so the two doors share one lock per inbox.
A SETUP account, an account with no usable password and a wrong password all
answer the same 401; nothing says which.

### Set-up may make a password
`POST /api/auth/setup/` accepts optional `password` and `password_confirm`.
Both blank: as today (code only). Otherwise they must match and pass
`validate_password(password, user)` (settings' four validators); errors come
back as `{"password": [...]}`. The password is set inside the same locked
transaction, BEFORE the session is minted (the `pwd` claim follows the hash).

### A password ticket after a code sign-in
`code/verify/` adds `password_ticket` to an ACTIVE account's answer:
`TimestampSigner(salt="accounts.password")` over `<id>:<session auth hash>`,
15 minutes. It proves "this person just read a code from this inbox" and
is good for `POST /api/auth/me/password/` only. It dies when the password
changes (the hash moves). Not issued for an Administrator (no code door).

### `/api/auth/me/password/` (signed in; own account only, no id)
- `GET` -> `{has_password, can_remove, needs: "current" | "code"}`.
  `can_remove` is false for an Administrator.
- `POST /api/auth/me/password/code/` -> mails a code of the new purpose
  `EmailCode.PASSWORD` to the caller's own address (choices-only migration),
  with the EmailCode limits (a minute apart, five an hour, ten minutes, five
  guesses). Refused (400) for an Administrator. Always 202 otherwise.
- `POST` `{new_password, confirm, current_password? | ticket? | code?}`.
  With a usable password: `current_password` or a ticket. Without one: a
  ticket or a `code`. Wrong proof: 400 naming the field; a wrong current
  password counts in the sign-in lockout (`register_sign_in_failure` with
  the account's key). New password validated as at set-up. On success the
  answer is a fresh session `{access, refresh, user}` for THIS tab (minted
  through `LoginSerializer.get_token`), because the hash change ends every
  other session, the one in this tab included.
- `DELETE` `{current_password}` -> `set_unusable_password()`, clears
  `must_change_password`, fresh session. 400 for an Administrator ("The ISA's
  account always signs in with a password.").
- Each write: one SECURITY line, `ActivityLog.kind` `password`
  ("<name> - made a password" / "changed their password" / "removed their
  password"), worded by kind in the ISA's security log; and one email to the
  account's own address ("Your NACC SYS password was added / changed /
  removed. Not you? Tell the ISA."), no child data, the usual safety line,
  not switchable off. Sent after commit.

### Unchanged on purpose
The ISA keeps the password door only and the recovery key. The code door,
one door for sign-up, lockouts, Google door, temporary passwords and the
`must_change_password` gate are as they were.

## Screen

### Sign in (`pages/Login.jsx`)
```
Sign in to NACC SYS
Email          [name@gmail.com          ]
Password       [••••••••          ] [Show]
                              Forgot password?
[ Sign in ]
──────────── or ────────────
[ ✉  Email me a code instead ]
New here, or never made a password? We'll email a
6-digit code to your Gmail. No password needed.
▸ How signing in works
```
- A wrong password reads inline, under the form, not only as a toast:
  "That email and password don't match. Never made a password? Use Email me
  a code instead."
- "Email me a code instead" uses the email typed above (asks for it if
  empty), then the existing code screen.
- "Forgot password?" is the same code request, remembered as a reset: after
  the code, "Make a new password" (Save / Skip for now) using the ticket.
- The ISA uses the same form; the separate "Administrator? Sign in with
  password" link goes.
- `?email=` still prefills. 44px targets, labels on every field, errors tied
  with `aria-describedby`, no horizontal scroll at 320.

### Set-up (`pages/login/AccountSetup.jsx`)
A section at the end: "Also make a password? (optional)" - a tick that
opens Password + Confirm with the live rules.

### Shared `components/auth/PasswordFields.jsx`
Password + confirm, Show/Hide, and a live list: at least 8 characters; not
only numbers; the two match. The server's own sentences (too common, too
like your name) appear under the field.

### My Profile: "How you sign in" card (every role)
- Emailed code: "Always on" (the ISA: "Not used for this account").
- Password: "Not made yet" + **Make a password** (emails a code to confirm,
  then code + new password), or "Made" + **Change** (current + new) and
  **Remove** (current password; not offered to the ISA). Each ends with an
  end dialog; the tab stays signed in with the fresh session.
