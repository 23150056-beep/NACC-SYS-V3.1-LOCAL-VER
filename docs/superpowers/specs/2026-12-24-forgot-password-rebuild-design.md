# Forgot password, rebuilt (24 Dec 2026)

Owner: "Fix the forgot password whole structure because I cant change
passwords" - every kind of account. He also decided the ISA may reset a
forgotten password with a code sent to the ISA's own email.

## The dead ends found by reading the code

1. **The ISA never got a code.** `code/request/` answers "a code is on its
   way" and mails an Administrator nothing.
2. **Whoever just forgot it is locked.** Five wrong tries lock the sign-in
   for 15 minutes; "Forgot password?" pressed then says a code is on its way,
   mails nothing, and the verify door answers 429.
3. **My Profile > Change needs the current password**, with no way on for
   somebody signed in by code who forgot it.
4. **The temporary-password gate needs the temporary password.** Signed in by
   code with one outstanding (or "Skip for now"), the person is asked for a
   password they do not have, with no other way and no sign-out. The gate also
   strips spaces, so a password holding one never matches.
5. **A save could sign the person out.** The write kills the old tokens; a
   background request (bell, presence) answered 401 before the write's own
   reply arrived ended the session and jumped to /login.

6. **On PostgreSQL every My Profile change or removal answered 500**
   (`FOR UPDATE cannot be applied to the nullable side of an outer join`).
   SQLite ignores the lock, so no local test showed it. Reproduced on
   PostgreSQL 16; the lock is now `of=("self",)`.
7. **The account menu's "Change password"** always asked for a current
   password, which an account that signs in by code does not have.

## Server

Three open endpoints in `accounts/reset_views.py`, no session anywhere:

- `POST /api/auth/password/forgot/ {email}` -> always 202, one fixed sentence
  (`RESET_SENT`: "If this address has a NACC SYS account, a reset code is on
  its way. Check your inbox (and Spam)."). Mails an `EmailCode` of the new
  purpose `reset` to any ACTIVE account with a known role, **the
  Administrator included**, background send, found by `gmail.email_key`. Charged
  to the per-IP `register_resend`. **Not refused while sign-in is locked.** Not
  mailed: no account, SETUP, archived, pending - one INFO line each.
- `POST /api/auth/password/forgot/verify/ {email, code}` -> `{reset_ticket}` or
  400 `email_codes.REFUSAL` for every failure. Works while locked. A wrong
  code counts in `register_confirm_failure(ip)` only, never in the sign-in
  lockout (EmailCode burns after five guesses, five codes an hour).
- `POST /api/auth/password/reset/ {reset_ticket, new_password, confirm}` ->
  200 `{detail, email}` and **no token**. The page then signs in through
  the ordinary password door, so an Administrator's takeover rule, the lockout
  and the `pwd` claim are all the usual ones, and a code still never signs an
  Administrator in. Sets the password under a row lock (re-reading the ticket's
  hash and ACTIVE status), clears `must_change_password`, `clear_failures`, one
  SECURITY line of kind `password` ("reset their password with an emailed
  code"), the password notice email. Weak -> `{new_password: [...]}`, mismatch
  -> `{confirm: [...]}`, same as the old one -> `{new_password: ["That is
  already your password. Sign in with it, or choose another."]}`; the ticket
  survives all three. Bad ticket -> `{reset_ticket: ["This reset has expired.
  Ask for a new code."]}`.
- Ticket: `TimestampSigner(salt="accounts.reset")` over `<id>:<session auth
  hash>`, 15 minutes, dead once the hash moves. Its own salt: a password
  ticket or set-up ticket is never accepted here, nor this one there.

`/api/auth/me/password/`:
- `POST` accepts `code` (purpose `password`) from an account that HAS a
  password too, the Administrator included; `current_password` still works. The
  lock applies to the current-password proof only.
- `POST me/password/code/` serves an Administrator who has a password. It is
  allowed while `must_change_password`.
- `GET` unchanged. `DELETE` unchanged.

## Screens

- **Sign in > Forgot password?**: code screen ("Reset your password", what to do
  when no code comes: Spam, then ask the ISA for a temporary password), then
  "Make a new password", then signed in by the password door. No "Skip": nobody
  is signed in until the password is saved; "Back to sign in" is always there.
  Expired ticket -> back to the code step saying so.
- **Code sign-in with a temporary password outstanding** -> straight to
  "Set a new password" with the `password_ticket`, no current password asked.
- **PasswordChangeGate**: uses `PasswordFields` and `POST me/password/`
  (fresh session back, no second sign-in), no space stripping, "I don't have
  the temporary password - email me a code", and Sign out.
- **My Profile > Change**: "Forgot your current password? Email me a code".
- **The race (5)**: `savePassword`/`removePassword` store the fresh tokens
  before they resolve, and the client holds any other request's 401 until the
  write in flight settles; it then ends the session only if the tab still
  holds the tokens that request was sent with.

## Settled while building

- The Administrator is mailed at most 5 reset codes per 24-hour window
  (everyone else 5 an hour): with 5 an hour, 600 guesses a day were possible
  from one address, about a 20% chance a year; now about 1%. The cost is that
  somebody can use the 5 up and block the emailed reset until the window
  ends. The server reset key remains.
- `forgot/` does its lookup and send on a background thread, so a known address
  is not answered slower than an unknown one.
- A reset ticket also names the account's `email_key`: changing the email kills it.
- The email+IP lock carries a digest of the password hash, so changing the
  password ends old locks in every gunicorn worker. The address-wide lock stays.
- Sign-in trims the typed password, so a password that starts or ends with a
  space is refused wherever one is set.
- The ISA cannot issue a temporary password to their own account: the reload
  after it signed them out before they could read it.
- `/auth/change-password/` stays for pages opened before a deploy, with the same
  lock, notice and audit line. No screen calls it.
- The header's own Change Password box is gone; the menu opens
  `/profile?tab=notifications&password=1`.
