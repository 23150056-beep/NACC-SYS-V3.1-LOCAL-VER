# Running NACC SYS V3 on your own machine

A local copy that behaves like the live system but touches none of it. Useful
for trying changes, working offline, and demonstrating without depending on a
free-tier service being awake.

## What is different from the cloud

| | Cloud | Local |
|---|---|---|
| Database | Neon (PostgreSQL) | SQLite, a file in `backend/` |
| Uploaded files | Cloudflare R2 | `backend/media/` on disk |
| Google Sign-In | on | off — the button hides itself ([turn it on](#google-sign-in-on-your-own-machine)) |
| Emails and sign-in codes | Gmail app password or Brevo | not sent; written to the API window ([send them for real](#sending-real-email-gmail-app-password)) |
| Text messages | the gateway `SMS_PROVIDER` names | written to the API window's log unless configured ([send them for real](#text-messages-semaphore)) |
| Addresses (PSGC) | seeded on deploy | seeded by the setup script |

Nothing local can reach the live database or the live bucket. Records you make
here exist only here.

## First time

Double-click **`setup-local.bat`** in the repository root.

It checks that Python and Node are installed, then creates the environment,
installs packages, builds the database, and loads the roles, the default
administrator and the 3,265 Region I barangays. Ten minutes or so, mostly
downloads.

If it stops, the message says which step failed. Re-running is safe — it reuses
what already worked.

### Prerequisites

- **Python 3.11+** — <https://www.python.org/downloads/>
  Tick **"Add python.exe to PATH"** during install. This is the step people
  miss, and everything afterwards fails with *"python is not recognized"*.
- **Node.js LTS** — <https://nodejs.org/>

## Every time after that

Double-click **`run-local.bat`**.

Two windows open (API and frontend) and your browser opens on
<http://localhost:5173>. Close the windows to stop.

Sign in as `admin@racco1.gov.ph` / `admin1234`.

## Filling it with something to look at

A fresh database has no children, which makes every cross-caseload screen look
broken rather than empty:

```
cd backend
.venv\Scripts\python manage.py seed_demo_data
```

Invents 40 children across the four Region I provinces, with roughly six months
of remarks, self-reports, appointments and problems behind them. Everyone in it
is fictional — names, notes and answers were all written for that file.

It refuses to run against a hosted database or with `DJANGO_DEBUG=False`, so it
cannot reach the live system. `--purge` starts clean, `--seed N` changes the
caseload, and the same seed always produces the same people — so a demo can be
reproduced exactly.

The notes deliberately mix English, Tagalog and Ilocano, because notes written
in Region I do.

It also makes these accounts, all with the
password `demo1234`:

| Role | Sign in as |
|---|---|
| Social worker (SW) | `e.pascua@racco1.gov.ph`, `r.santos@racco1.gov.ph` |
| Psychologist | `m.bulan@racco1.gov.ph`, `r.tolentino@racco1.gov.ph`, `a.suguitan@racco1.gov.ph` |
| RACC Officer (SWO IV/OIC) | `c.dizon@racco1.gov.ph` |

The RACC Officer holds no children of its own and is never dealt one: it sees
every child's record, and is for trying the casework desk on its Dashboard,
Records' Social worker filter, Transfer records and closing a case by outcome.

## The writing assistant

On by default, and entirely local — nothing about it reaches the network. The
system is still fully usable without Ollama running: every AI feature degrades
to a message the screen absorbs rather than an error, so a machine without it
is missing those features and nothing else.

1. Install [Ollama](https://ollama.com) and pull the model this was built and
   measured against:

   ```
   ollama pull qwen2.5:3b-instruct
   ```

2. Nothing. `run-local.bat` starts the model server itself, with these
   already applied — `start-ollama.bat` does it, and can be run on its own:

   ```
   OLLAMA_HOST=127.0.0.1
   OLLAMA_KEEP_ALIVE=-1
   OLLAMA_NUM_PARALLEL=1
   OLLAMA_MAX_LOADED_MODELS=1
   ```

   The first is the one with teeth: Ollama listens on every network interface
   unless told otherwise, which puts an unauthenticated model server on
   whatever network this machine has joined. The other three keep one model
   loaded indefinitely and one generation running at a time — reloading
   between calls and running generations concurrently were both measured
   slower on this hardware, not faster.

   Letting the Ollama tray app start at login instead applies none of them.
   `start-ollama.bat` stands aside when a server is already listening, and
   says so when that server is bound to every interface.

3. Confirm it is answering. Sign in as the administrator, open **Settings**,
   and use **Test connection** under "Local writing assistant" — the
   **Assistant enabled** switch there is already on, and exists so a
   misbehaving feature can be stopped without a deploy. Or from a terminal:

   ```
   cd backend
   .venv\Scripts\python manage.py ai_check
   ```

A short draft — polishing a remark — takes about 5 seconds. A pre-session
brief takes about 40 seconds, because it reasons over more text; briefs for a
day's schedule are generated in the background before anyone opens one, so in
normal use the brief button is instant rather than a 40-second wait.

## Google Sign-In on your own machine

Off by default. The login page asks the API whether the feature is configured,
gets `{"enabled": false}`, and renders no button at all — deliberately, so you
see the password form rather than a button that fails when clicked.

You do not need it: `admin@racco1.gov.ph / admin1234` and the demo accounts
cover everything. Turn it on only if you are changing the sign-in flow itself.

### Make a separate client — never reuse the live one

**Do not add `localhost` to the production OAuth client.** That client belongs
to the deployed app, and editing it puts a live sign-in path at risk to test a
local one. Make a second client instead. It costs nothing.

1. Google Cloud Console → **APIs & Services → Credentials**
2. **Create Credentials → OAuth client ID → Web application**
3. Name it something obviously local, e.g. `NACC SYS V3 (local dev)`
4. Under **Authorised JavaScript origins**, add exactly:
   ```
   http://localhost:5173
   ```
   Not `127.0.0.1`, not a trailing slash, not `https`. Google matches the
   origin string literally, and a mismatch fails as a silent, buttonless page.

   **Check the port the frontend window actually printed.** Vite takes 5174 if
   5173 is already in use — from an earlier window still running — and says so
   only in its own startup line. The origin then no longer matches and Google
   refuses, with nothing on screen to explain why. Add whichever port it
   reports, or close the stray window and restart.
5. Leave **Authorised redirect URIs** empty — Google Identity Services returns
   the credential to the page, so no redirect is used.
6. Copy the **Client ID**. The client *secret* is not used and is not needed.

### Point the local API at it

In `backend/.env`:

```
GOOGLE_OAUTH_CLIENT_ID=<the id you just copied>
```

Optionally restrict which addresses may sign in:

```
GOOGLE_ALLOWED_DOMAINS=racco1.gov.ph
```

Leave it unset while testing with a personal Gmail address, or that address is
refused before Google is ever consulted.

**Restart the API window.** `run-local.bat` does not reload on settings
changes, so a new client ID is not picked up until you restart it. Confirm:

```
curl http://localhost:8000/api/auth/google/config/
```

`{"enabled": true, ...}` means the button will render. `false` means the API
did not see the variable — check the file and the restart before touching
anything in Google.

### Three things that look like bugs and are not

- **Administrators are always refused**, with *"Administrator accounts sign in
  with email and password, not Google."* This is deliberate: the admin account
  is the recovery path, and tying it to a third-party identity provider means
  an outage or a lost Google account locks the agency out of its own records.
  Test with a **staff or psychologist** account.
- **An unknown Google address does not sign in.** It creates an *access
  request* for an administrator to approve, and the caller is told the request
  is pending. That is the intended flow, not a failure. To sign in directly,
  first create a user whose email is exactly your Google address, with role
  Staff or Psychologist.
- **A Google app left in Testing mode refuses every account** that is not on
  its test-user list, and does so in a way that looks exactly like a broken
  button. Either add your address under **OAuth consent screen → Test users**,
  or publish the app.

### Turning it back off

Comment the variable out of `backend/.env` and restart the API. The button
disappears again; nothing else changes.

## Sending real email (Gmail app password)

Since 16 Dec 2026 people sign up with a Gmail address and sign in with a
six-digit code mailed to it, so on a copy that other people use, mail has to
really go out. The quickest way needs no domain and no extra account: send it
from a Gmail account of the agency's through an **app password**.

1. In that Google Account turn on **2-Step Verification**
   (myaccount.google.com > Security).
2. Still under Security, open **App passwords**, make one (any name, say
   "NACC SYS"), and copy the 16 letters Google shows. It is shown once.
3. Put these in `backend/.env` and restart the API window:

```
GMAIL_USER=racco1nacc@gmail.com
GMAIL_APP_PASSWORD=abcdefghijklmnop
```

`GMAIL_USER` may be left out when it is the same as `BREVO_SENDER_EMAIL`. The
spaces Google prints in the password do not matter.

- **It is used in place of Brevo** whenever both variables are set. Unset
  them and Brevo is used if `BREVO_API_KEY` is set, and otherwise nothing is
  sent: each email, sign-in code included, is one `EMAIL (console)` line in the
  API window, which is how a copy only you use is meant to run.
- **Check it in the ISA's console**: the Email row says "Gmail · sends from
  ..." and its Test button mails you a message. A refusal there is nearly
  always the app password (typed the account's own password, or 2-Step
  Verification is off). The API window has Gmail's own words.
- **Gmail sending works on the local copy and on a paid Render instance,
  never on Render's free plan**, which blocks outbound SMTP: there Gmail only
  times out. If `BREVO_API_KEY` is also set, a message Gmail fails to send goes
  through Brevo instead (the ISA's Test button says so); on the free plan
  remove `GMAIL_APP_PASSWORD` and use Brevo alone.
- **Gmail limits what one account may send** (about 500 messages a day, fewer
  to a brand-new account). It is plenty for sign-in codes and case notices
  for one agency; it is not a mail service for more.
- A sign-in code is typed into the page, never clicked, so a mail that lands
  in Spam only costs a look there. Mail from a Gmail address through Gmail is
  signed by Google, which is the reason to prefer it to sending a gmail.com
  address through Brevo.
- The app password is a secret: it lives in `backend/.env` only, never in
  the repository, and the ISA can revoke it at any time under Security > App
  passwords.

## Emails (Brevo)

Off by default. With no `BREVO_API_KEY` in `backend/.env` nothing is sent: each
email is written to the **API window** as one line starting `EMAIL (console)`,
and the sign-up code is written there too, so the flows work without a mail
service. Real emails, from the same Brevo account the hosted copies use, need
the key (see `backend/.env.example`).

The button in an email opens the address in the `SITE_URL` setting, and the
emails about cases and sessions also print it in words under the button:

```
SITE_URL=https://nacc.example.gov.ph
```

- **Without it the links point at `localhost`**, which opens nowhere but the PC
  running the copy. A psychologist reading the email on a phone gets a dead
  button. `SITE_URL` is the address colleagues really open NACC SYS at, so set
  it whenever the copy is reached from another device, and leave it unset for
  a copy only you use.
- **Serve a copy that others reach over https.** On plain `http` a password
  typed into the sign-in page crosses the network readable by anyone on it.
  The setting is refused with `http` when `DJANGO_DEBUG` is `False`; on a local
  copy (`DJANGO_DEBUG=True`) it is accepted, but https is still the right
  address for anyone else.
- It must be the bare site: no path, no query, no user name. A value that is
  not is ignored, with a warning in the API window saying why, and the links
  fall back to the first non-localhost entry of `CORS_ALLOWED_ORIGINS`.
- It only changes the links in emails. It does not make the copy reachable
  from other devices; that is the network's and the frontend's business.

One account can cause only so many of these emails: 20 an hour to any one
colleague, 60 an hour in all and 150 a day (`EMAIL_LIMIT_PER_RECIPIENT_HOUR`,
`EMAIL_LIMIT_PER_HOUR` and `EMAIL_LIMIT_PER_DAY` in `backend/.env`; `0` turns
one off). Past a limit the email is held, written to the API window as
`EMAIL (held: limit)` instead of `EMAIL (console)`, and the colleague gets a
notice that more updates are waiting (at most one an hour, three a day); the
ISA's security log shows the account.

## Text messages (Semaphore)

Off by default. Every text is written to the **API window** instead —
including the six-digit code for verifying your own number, so the whole flow
works locally without a gateway. Look for a line starting `SMS (console)`.

To send real texts through Semaphore, in `backend/.env`:

```
SMS_PROVIDER=semaphore
SMS_API_KEY=<the key from your Semaphore dashboard>
SMS_SENDER_NAME=NACC
```

`SMS_SENDER_NAME` must be a sender name that is **Active** on the same
Semaphore account the key comes from, spelt exactly as Semaphore shows it,
capitals included. Leave it out and Semaphore may refuse every message with
"No active sender name found". Leave `SMS_ENDPOINT` unset.

**Restart the API window**, then, in this order:

1. **Settings → Text messages → Check the key.** Asks Semaphore for the
   account, the balance and the sender names, and sends nothing. It fails —
   rather than printing a zero under a green tick — when the account is
   inactive, has no credit, or `SMS_SENDER_NAME` is not one of its Active
   sender names; it lists the names it found and their status. Semaphore
   allows only one or two of these a minute; a second press can answer
   "wait a minute".
2. **Your profile → Mobile number**: the account menu at the top right, then
   **See your profile**. Every role has it, the ISA included. Add your own
   number and enter the code that arrives. Only a verified number ever
   receives anything.
3. **Settings → Text messages → Send a test text.** Goes to your own verified
   number and prints exactly what Semaphore replied, including its message id.

The next day's session reminders are sent by a command, not automatically:

```
.venv\Scripts\python manage.py send_session_reminders --dry-run
.venv\Scripts\python manage.py send_session_reminders
```

Safe to run twice: who was told is recorded in the database, so the second
run skips them. A text Semaphore refuses is not recorded, the command exits
with an error, and running it again retries only those.

### Testing the custodian texts

A child's custodian is texted about the child's appointments: when one is
booked, the day before, when it is moved, when it is cancelled, and when a
no-show is recorded the same day. Only once the record holds the custodian's
consent **and** a number. To see every one on your own
phone, make yourself the custodian of one demo child.

With `SMS_PROVIDER` unset all of this still works, free: each text
appears in the API window as a line starting `SMS (console)`.

1. **Sign in as a social worker**: `e.pascua@racco1.gov.ph` / `demo1234`
   after `seed_demo_data`. Only a social worker, the RACC Officer or the ISA can set a
   custodian's number; a psychologist sees it and cannot change it.
2. **Records → one of your Adoption, Foster Care, Kinship Care or Family
   Tracing children → Edit → Present Environment.** The other case types do
   not ask for a custodian, so the fields are not there.
3. **Contact Number**: type your own mobile. No code is sent or read back:
   the custodian agrees in person.
4. **Tick "The custodian agreed to receive appointment texts".** The line below
   should read *Appointment texts on*. **Save Record.** A confirmation text
   ("This number will now get appointment texts...") goes to the number once -
   in the API window as a line starting `SMS (console)` - and the record's
   drawer shows the number with "Texts on".
5. **Schedule**, for that child:

   | Text | How to make it go |
   |---|---|
   | Booked | **Book** a session for any time after now. |
   | Moved | Open the session and **Reschedule** it. |
   | Cancelled | Open it and **Cancel** it before its start time. |
   | Reminder | Book one for tomorrow and run `send_session_reminders --dry-run`, then again without `--dry-run`. Add `--today` to be reminded about a session later today instead. |
   | Missed | Book one for later today. Once its start time has passed, sign in as the child's psychologist (the seeded ones are `demo1234` too) or the ISA, open it and press **No-show**. A no-show recorded on a later day texts nothing. |

   Outside the psychologist's posted hours, book as the psychologist: their
   own calendar is not held to those hours.
6. **Clean up**: edit the record, clear the Contact Number and save. That
   clears the consent with it.

A text that should have gone and did not usually means the record is not
ready: the drawer says whether the consent or the number is missing,
and a closed case is never texted. What each text costs is below.

### What it costs, and what it refuses

- **1 credit per message; 2 for a verification code**, which goes by
  Semaphore's OTP route — kept apart from bulk traffic, so a ten-minute code
  is not held in a queue. A person can ask for a code once a minute and five
  times an hour.
- **Every message fits one segment.** A single character outside the GSM-7
  alphabet (an em dash, a curly quote) makes a segment 70 characters instead
  of 160, and the same text costs three credits. A test reads every message
  the system sends and fails if one does not fit.
- **A message beginning with the word TEST is refused before sending.**
  Semaphore silently discards those — accepted, not sent, nothing said.
- **No links.** Carriers block SMS containing a URL after the gateway has
  accepted and billed it. The messages say "Sign in" instead.

### "No active sender name found"

Semaphore's wording, and it can appear even when your sender name IS approved.
It means the name sent with the message is not an **Active** sender name on the
account the API key belongs to. In practice, one of:

- `SMS_SENDER_NAME` is not set, so no name was sent at all.
- It is spelt differently from the dashboard — `Nacc` is not `NACC`.
- The name is approved but not yet **Active** in Semaphore's Sender Names list
  (still Pending, or awaiting activation).
- The API key is from a different Semaphore account or sub-account than the
  one holding the name.
- The API window was not restarted after `.env` was changed.

**Check the key** tells you which: it lists every sender name on the key's
account with its status, and says whether `SMS_SENDER_NAME` matches an active
one.

## If the ISA cannot sign in

The ISA signs in with a password only (a mailed code never signs an
Administrator in), and only one Administrator can be active, so a forgotten
password has no way back through the screens. The way back is a server reset
key. Nothing is emailed.

1. Put a temporary value of **12 or more characters** in `backend/.env`:
   `ISA_RECOVERY_PASSWORD=pick-something-long`. Then run
   `python manage.py recover_isa` from `backend` (add `--dry-run` first to see
   which account it would reset; it prints the address masked, `i***@gmail.com`,
   and never the password).
2. Sign in with the ISA's email and that value, then choose a new password.
   The account is flagged, so the screen will not let you past that step.
   Every session the old password had is ended.
3. **Remove the variable.** The ISA's console shows an amber line under System
   health for as long as it is still set.

Details worth knowing:

- Each value works **once**. The server keeps only a keyed hash of it
  (`IsaRecoveryUse`), so a value left in `.env` cannot reset the ISA's new
  password again, and a fresh value is needed next time.
- With no active Administrator (an unfinished handover, say), also set
  `ISA_RECOVERY_EMAIL` to that Administrator's address and it is reactivated.
  With more than one active, the same variable says which. An address that is
  not an Administrator's is refused with one sentence.
- A sign-in lockout lives in the server's memory, so restarting clears it.
- The reset is one line in the ISA's security log: "Administrator password
  reset with the server recovery key".

## Backups

The local copy is one SQLite file (`backend/db.sqlite3`) plus the uploaded files
(`backend/media`). A dead hard drive would lose every record and report, so the
copy backs itself up: one encrypted file holding both, checked by decrypting it
again straight away.

**Set it up** in `backend\.env`:

```
BACKUP_PASSPHRASE=a long phrase of 12 or more characters
BACKUP_DIR=E:\NACC-backups
```

- **Write the passphrase down and keep it away from this PC.** It is the only
  key. A lost passphrase means every backup is unreadable, and nobody can
  recover them.
- With no passphrase, no backup is made, and the ISA console's System health
  says so (red).
- `BACKUP_DIR` should be on ANOTHER disk: a USB drive or a network folder. A
  backup on the same disk as the records does not survive a dead drive. Left
  unset, backups go to a `backups` folder beside the program and the console
  shows an amber warning that they share the disk.
- Restart the API window after changing `.env`.

**When it runs.** `setup-local.bat` registers a Windows scheduled task, "NACC SYS
backup", daily at 12:30 PM (it runs `backup-local.bat`, which appends to
`backups-log.txt`). The PC must be on at that time. `run-local.bat` also makes
one when it starts, if the newest backup is over 24 hours old. To register the
task by hand: `schtasks /Create /SC DAILY /ST 12:30 /TN "NACC SYS backup" /TR "C:\path\to\backup-local.bat" /F`.

The newest 14 backups are kept, plus the newest of each of the last 8 weeks.
Only files named `nacc-backup-YYYYMMDD-HHMMSS.naccbak` are ever deleted.

**Make one now:**

```
cd backend
.venv\Scripts\python manage.py backup_local
```

**Check a backup** (decrypts it, checks every file's checksum and the
database's integrity, prints when it was made and how many records it holds;
changes nothing):

```
.venv\Scripts\python manage.py restore_local E:\NACC-backups\nacc-backup-20261221-123000.naccbak --check
```

**Restore.** Close the API and frontend windows first, then:

```
.venv\Scripts\python manage.py restore_local <file> --apply
```

Type `RESTORE` when asked. A safety backup of the current data is made first, and
nothing is changed if that fails or if the database is in use (the check cannot
see an idle API window, so close it yourself first). The restored database is brought
up to date with `migrate`. Start `run-local.bat` again afterwards.

The console's System health has a "Backups" row: green with the time of the last
verified backup, amber for a same-disk or missing folder or a backup over 26
hours old, red for no passphrase, a failed run, or no good backup in 3 days.

## Starting over

Delete `backend/db.sqlite3` and run `setup-local.bat` again for an empty
database with just the roles, the administrator and the addresses.

## Running the tests

```
cd backend
.venv\Scripts\python manage.py test
```

666 tests. This is the local copy's real purpose: change something, prove it
still works, and only then send it to the live system.

## Manual setup, if you prefer

```
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
.venv\Scripts\python manage.py migrate
.venv\Scripts\python manage.py seed_initial_data
.venv\Scripts\python manage.py seed_psgc
.venv\Scripts\python manage.py runserver

cd ..\frontend
copy .env.example .env
npm install
npm run dev
```
