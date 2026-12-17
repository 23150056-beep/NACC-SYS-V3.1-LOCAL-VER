# One door for signing in and signing up

Owner's request, 17 Dec 2026: "improve the overall UI/UX of the sign-up / log
in page and make it more user friendly and able to avoid this kind of mistake
in the future". The owner chose ONE DOOR over two clearer doors.

## The mistake it removes

A new person typed their Gmail on **Sign in**, pressed "Email me a code", and
waited. The code door mails only an address that already has an account, and
answers every address with the same sentence on purpose (a stranger must not
learn who works at the agency), so nothing said why no code came. The demo's
log showed it on 17 Dec: `Sign-in code for ... not mailed: no account that can
sign in by code`. Clearer wording only makes the wrong door less likely; one
door makes it impossible.

## The rule

One page, `/login`: **"Your Gmail address" -> "Email me a code" -> type the
code -> (a new address only) choose role and details once -> in.**

The server decides what the code is for; the person never does.

### `POST /api/auth/code/request/` (existing route, wider meaning)

Body `{email}`. Still ALWAYS 202 with one fixed sentence, now:
"If this address can use NACC SYS, a code is on its way. Check your inbox
(and Spam)." What happens behind it:

| The address | Mailed |
|---|---|
| an ACTIVE or SETUP account, not an Administrator | a SIGNIN code (as today) |
| no account at all, and it is a Gmail address | a **SIGNUP** code (new) - unless `signup_limit.queue_is_full()` |
| an Administrator, archived, or leftover PENDING account | nothing (as today) |
| not a Gmail address, no account | nothing |
| IP over the resend budget, or sign-in locked | nothing (as today) |

- Every branch that mails nothing keeps its one INFO log line saying why.
- Both codes go out in the background, as today, so the answer takes the same
  time whichever it is.
- **Rate limits**: the door charges `register_resend` per IP as today, for
  every request. The sign-up per-IP budget (`register_attempt`) is NOT charged
  here: an office behind one address signs in every morning, and a small
  sign-up budget would lock colleagues out of signing in. New accounts are
  still bounded by `queue_is_full()` (outstanding SETUP rows), by the per-row
  code limits in `email_codes.issue` (a minute apart, five an hour), and by
  SETUP rows being pruned after seven days.
- The answer is the same for every address, including the non-Gmail one (the
  sign-up page's "Use a Gmail address" 400 is about the shape typed and stays
  on `signup/start/`; on this door a non-Gmail address with no account is just
  not mailed, because an existing non-Gmail account must still be able to ask).

### `POST /api/auth/code/verify/` (existing route, wider meaning)

Body `{email, code}`. As today for an existing account. **New**: when no
account uses the key, the code is checked as a SIGNUP code; if right, the
SETUP account is created exactly as `signup/confirm/` creates it (one shared
helper, same `self_signup` log line, same IntegrityError handling) and the
answer is the existing `{state: "setup_required", setup_ticket, email}`, so
the screen goes straight to the role-and-details step. No second code.

Lockout and failure counting are the same for both purposes: a wrong code
counts once toward the sign-in lockout and `register_confirm_failure`.

### Kept for compatibility

`signup/start/` and `signup/confirm/` stay, unchanged in behaviour: an old tab,
or the release still serving during a deploy, uses them. Nothing new calls
them. The route table does not change.

## The screen

- `/login` heading "Sign in or create your account". One field, "Your Gmail
  address", one button, "Email me a code". Under it, one plain line: "New to
  NACC SYS? Use the same button - you set up your account after the code."
- The "No account yet? Sign up with Gmail" link is gone. The administrator's
  password door stays as a quiet link: "Administrator? Sign in with password".
- **Code step**: "We emailed a 6-digit code to <address>" (the address shown,
  with "Change" to go back and fix a typo), the code box, "Continue", a resend
  button that counts down 60 s, and a "Didn't get it?" disclosure: check Spam
  and Promotions; check the address above is right; wait a minute and press
  resend; the ISA can add you if it still does not come. The hint added on
  17 Dec ("No code? A new address has to sign up first") goes: with one door
  it is no longer true.
- **Set-up step** unchanged except a line saying it happens once.
- `/signup` redirects to `/login` (keeping `?email=`), so old links, the
  invitation email's button and bookmarks still land on the one door.
- Every message on these screens says what to do next; no message relies on
  colour alone; the existing slow-server note (`SlowSignIn`) is kept.

## Not changed

The Google endpoints, the password door, the set-up step's fields and rules,
`EmailCode` limits, the ISA's console, and every log line added on 17 Dec.
