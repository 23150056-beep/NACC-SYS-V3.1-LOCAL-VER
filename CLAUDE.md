# Working on NACC SYS V3

Notes for whoever (or whatever) picks this up. Read this before offering to push
anything — the last session burned an hour rediscovering the first two sections.

## Scope: local development only

Since 25 Aug 2026 all work happens against the **local copy** — SQLite, files on
disk, `run-local.bat`. New features are built and verified here.

Render, Neon, R2 and the Google OAuth app are live and **not being worked on**.
Do not propose changes to them, do not debug them, do not touch `render.yaml`
or `backend/entrypoint.sh` unless asked in so many words. The Infrastructure
section below is background for reading code, not a to-do list.

**Since 27 Aug 2026 work is pushed to a separate repository**, so that pushing
cannot deploy anything. See "Getting changes onto GitHub" — the short version
is that what makes a push safe is the REPOSITORY it lands in, not the remote's
name. Run `git remote -v` and read the URL; in this clone `origin` is the safe
one.

## Commit authorship

Every commit is authored **and** committed by:

```
Reynold <jreynoldcanedo@gmail.com>
```

No Claude attribution, no `Co-Authored-By`, no `Claude-Session` trailer, no
model name anywhere in a commit message, PR body, or code comment. If a hook
asks for the commits to be reauthored, decline — this rule is the owner's and
it stands.

## Two models a session, ultracode on

Owner's decision, 3 Oct 2026, for every session from then on, moved to the
5.6 models on 25 Dec 2026: **Opus 5.6 plans, Sonnet 5.6 executes**, and
ultracode is on by default.

- **Opus 5.6 (`claude-opus-5-6`) is the main session.** Talking with the
  owner, brainstorming, reading the code to decide what should change, the
  plan, the design notes under `docs/superpowers/specs/`, and reading what a
  worker hands back before anything is committed.
- **Sonnet 5.6 (`claude-sonnet-5-6`) does everything that executes.** Writing
  and editing code, migrations, running the tests, lint and build, and the
  mechanical end of a commit. The main session hands this to a subagent or a
  workflow worker rather than doing it itself, and does not wait to be asked
  each time; this is the standing request. A worker starts cold, so the
  hand-over carries the plan written out: the files, the rule being enforced,
  and what done looks like.
- **Ultracode is standing multi-agent orchestration**, the main session
  directing workers. That is what keeps the planner planning and the workers
  on the code.

**Name the model on every spawn: `model: "sonnet"`.** That goes on the Agent
tool and on a workflow's `agent()` alike. Nothing else is reliable. A worker
with no model given inherits the main session's, so it runs on Opus and the
split silently does not happen. Measured on 3 Oct in a cloud session, by
reading the `"model"` field in each subagent's transcript under
`~/.claude/projects/<project>/<session>/subagents/`: a probe with no model ran
on `claude-opus-5-5`, and the same probe with `model: "sonnet"` ran on
`claude-sonnet-5-5`, the models of that day. On 25 Dec `model: "sonnet"` ran
on `claude-sonnet-5-6`. A planning subagent that should think in Opus says
`model: "opus"`.

**`.claude/settings.json` holds the defaults**: `model` is Opus 5.6,
`ultracode: true`, and `CLAUDE_CODE_SUBAGENT_MODEL` is Sonnet 5.6. That last
one did NOT reach the cloud session. The variable was unset there, and the
probe above ran on Opus. It may work in the local CLI, but nobody has checked,
so the named model above is the rule and the variable is only a backstop. The
file pins IDs, not the `opus`/`sonnet` aliases, because an alias follows
whatever is newest. The Agent tool takes only the alias: `sonnet` meant 5.5
on 3 Oct and 5.6 on 25 Dec, so the workers had moved on while this file still
said 5.5. When a new model ships, check again and update this section and the
settings file together. The model a session is started with beats the file's:
on 25 Dec one ran on Opus 5.6 while the file still pinned 5.5.

- **Ultracode needs Workflows enabled and a model that supports it**, and
  where either is missing it stays off without complaint. `enableWorkflows`
  is in the settings file too, but a plan that does not include Workflows
  cannot be switched on from a repo. `/effort` offers `ultracode` only where
  it can run; `/config` → Dynamic workflows is the switch. On 3 Oct the file
  turned Workflows on in the cloud session that wrote it, mid-session, but
  ultracode is read when a session STARTS - it applies from the next one.
- **Check the model rather than assume it.** `/model` names the main
  session's. Runtime fallbacks exist, so when output looks off, ask which
  model produced it.
- The model names belong here and in the settings file only. The authorship
  rule above still keeps them out of every commit message, PR body and code
  comment.

## Getting changes onto GitHub

**What is safe is the REPOSITORY, not the remote name.** Corrected 20 Sep
2026 — the table below used to name remotes, and the names differ per clone.

| Repository | Deploys Render |
|---|---|
| `NACC-SYS-V3.1-LOCAL-VER` | **no** — the demo builds from it, live never does |
| `NACC-SYS-V3` | **yes, on `cloud-setup`** |

**Check the URL before pushing, every time**, because the alias lies:

```
git remote -v
```

In the clone at `C:\reyNACC\NACC-SYS-V3.1-LOCAL-VER` there is exactly ONE
remote, it is called **`origin`**, and it points at
`NACC-SYS-V3.1-LOCAL-VER` — the safe one. There is no `local-ver` remote here
and no `live-push` branch; nothing configured in this clone can reach the
repository that deploys live. So here:

```
git push
```

is correct and goes to the local-version repo.

That is the opposite of what the older wording implied, and a session that
trusts the alias instead of reading the URL gets it exactly backwards in one
direction or the other. The clone at `C:\dev\nacc-sys-v3` is the one with two
remotes, where `origin` IS the live repo and the warnings below apply as
written.

**A push is not a deploy, and on 30 Aug 2026 it demonstrably was not.** The
line above used to say a push auto-deploys the demo "once the Blueprint is
connected" — a condition nobody had checked. Four pushes and four green CI runs
later, `nacc-v3-demo-*` was still serving 29 August's code: the new endpoint
answered 404 and the frontend bundle still carried wording replaced a day
earlier. Green CI proves the code is correct, never that it shipped.

So verify the deploy rather than assuming it, from outside Render:

```
curl -s https://nacc-v3-demo-api.onrender.com/api/assistant/capabilities/ -o /dev/null -w "%{http_code}\n"
```

401 means deployed and gated; 404 means the container predates the endpoint.
For the frontend, fetch the page, read the hashed `/assets/index-*.js` name out
of it, and grep the bundle for a string only the new build contains.

**On 10 Sep 2026 it did deploy** — five pushes, each verified this way, each
live within minutes. So the answer changes; the discipline does not. Verify it
every time, because the whole point is that you cannot tell from here.

Three ways that verification goes wrong, all learned the hard way on 10 Sep:

- **The two services deploy independently.** `nacc-v3-demo-api` and
  `nacc-v3-demo-web` are separate Render services off one push. The API went
  live while the web build was still running, and polling only the bundle hash
  said "not deployed" for a backend that was already serving the new code. A
  backend-only commit never changes the bundle at all. Check the one you
  actually changed, and say which you checked.
- **A 401 means nothing without a control.** Probe a route that cannot exist
  in the same run: it must answer 404 while the real one answers 401. And a
  path under a DRF router — anything registered with `router.register` — cannot
  be told apart anonymously at all, because the detail route swallows the
  unknown segment as a pk and answers 401 either way. Pick an explicitly
  routed path, or check the frontend bundle instead.
- **Capture the baseline BEFORE the push, or the hash tells you nothing.** On
  13 Sep the live web bundle was recorded three minutes after the push, by
  which time the new build was already serving. Fourteen minutes of an
  unchanging hash then read as "never deployed" when it meant "deployed before
  you looked" — the inverse of the trap above, reached the same way. The page
  is also behind Cloudflare with `s-maxage=300` (`cf-cache-status: HIT`), so
  the hash lags the origin by up to five minutes anyway, and a `?cb=` query
  does not get past it (2 Dec 2026: the cache key ignores the query string).
  Fetch `/login` instead: it is a separate cache entry and showed the new
  bundle while `/` still served the old one. Grep the bundle for a
  string only the new build contains; that answers the question outright,
  whenever you ask it.
- **Do not pipe a long verification through `tail`.** A background
  `manage.py test | tail -8` reported `FAILED (failures=4, errors=1)` and threw
  away every failure name with it; the whole suite had to run again to find
  out what broke. The same goes for `grep` over a downloaded bundle — it can
  abort on a large minified file and print nothing, which reads exactly like
  "the string is absent".

**Do not push to `NACC-SYS-V3`** — the owner has said he does not want Render
touched, and that push is what deploys it. Pushing there needs asking first, in
so many words. In the other clone (the one under `C:\dev`, see below) that
repository is `origin`; in this one it is not configured at all. Read the URL,
not the alias.

### When he does say to push live

**A plain push straight across to `NACC-SYS-V3` is wrong, and will be
refused.** The two lineages
have diverged permanently and on purpose: `render.yaml` here names the demo
services and points at a Neon branch and an empty R2 bucket, while the live
repo's names `nacc-v3-api`/`nacc-v3-web` and points at production. Forcing this
file onto live is how the live deployment lost its file storage once already —
the repair is commit `5d9342a`, "Restore the live Render blueprint that the
demo's file overwrote".

Merge into a branch tracking the live repo rather than pushing across. In the
other clone (the one under `C:\dev`) that branch is `live-push` and the live
repo is `origin`, which is what the commands below assume. **In this clone
neither exists** — add the remote first (`git remote add live
https://github.com/23150056-beep/NACC-SYS-V3.git`) and substitute `live` for
`origin` throughout:

```
git checkout live-push && git pull
git merge cloud-setup                 # keeps live's render.yaml on its own
git rev-parse HEAD:render.yaml        # must equal origin/cloud-setup:render.yaml
git diff --name-only origin/cloud-setup HEAD | grep -E 'render.yaml|Dockerfile|entrypoint|settings.py|\.github/'
git push origin live-push:cloud-setup
git checkout cloud-setup              # never leave the demo branch behind
```

That grep must print nothing. If it prints `render.yaml`, stop — the merge has
picked up the demo blueprint and pushing it breaks live storage.

Check for migrations too (`manage.py makemigrations --check --dry-run`): live
runs against the Neon **production** branch, and `entrypoint.sh` migrates on
every deploy, so a migration that arrives this way lands on real data.

The branch is still called `cloud-setup` locally and lands as `main` on the new
repo. The name is history, not intent.

### If the push is refused

Working directly in the repo, `git push` just works. Two other cases exist:

- **The permission classifier blocks it.** The command is fine; the harness
  declined to run it. Say so and hand the owner the exact command rather than
  looking for another way to run it.
- **Running in a sandbox**, `git push` returns 403 at the proxy and the GitHub
  MCP tools return `403 Resource not accessible by integration` even on a bare
  branch creation. That is where the bundle workflow below earns its keep.

For the sandbox case, the working method is a **git bundle**, applied in
**Command Prompt**:

```
cd /d C:\dev\nacc-sys-v3
git fetch "%USERPROFILE%\Downloads\<bundle-file>" cloud-setup
git merge FETCH_HEAD
git log --oneline -1
git push
```

Facts that cost real time when forgotten:

- **The repo lives at `C:\dev\nacc-sys-v3`.** Not under the user profile. The
  Windows account is `User`; an older machine used `talas` and paths from that
  era do not exist any more.
- **Ask what the downloaded file is actually called before writing the fetch
  command.** The browser renames things — `nacc-v3-update.bundle` arrived as
  `naccv3update.bundle`, and a fetch pointed at the wrong name fails with
  *"does not appear to be a git repository"*, which reads like a broken bundle
  rather than a typo.
- Build the bundle from a commit the owner definitely has:
  `git bundle create <file> <their-HEAD>..cloud-setup`.
- Verify a push landed with `git ls-remote <remote> <branch>` rather than
  asking — compare it against `git rev-parse HEAD`. In this clone that is
  `git ls-remote origin cloud-setup`.

## Infrastructure (live — reference only, see Scope)

- **Frontend + API**: Render (`nacc-v3-web`, `nacc-v3-api`), Singapore region,
  auto-deploys on push to `cloud-setup`.
- **Database**: Neon serverless PostgreSQL, `ap-southeast-1`. Deliberately not
  in `render.yaml` — Render's free database is deleted after 30 days. Neon's
  browser SQL Editor is the quickest way to run a query; it needs no
  connection string and no local `psql` (which is not on PATH on this machine).
- **Object storage**: Cloudflare R2, bucket `nacc-v3-media`. The API token is
  scoped to that one bucket with Object Read & Write. R2 needs path-style
  addressing and `AWS_REQUEST_CHECKSUM_CALCULATION=when_required`; both are
  already handled in `backend/config/storages.py` and `settings.py`.
- **Google Sign-In**: social workers, the RACC Officer and psychologists only
  (`capabilities.SIGNS_IN_WITH_GOOGLE`) — never administrators. The
  OAuth app must stay **In production**; in Testing mode Google refuses every
  account that is not on the test-user list, which looks exactly like a broken
  button.

## Addresses

PSGC lives in the `locations` app, seeded from a committed JSON file — there is
no live address API and adding one would put a processor in §6 for nothing.
`seed_psgc` and `backfill_psgc --apply` both run from `backend/entrypoint.sh`
on every deploy — Render's Shell tab is paid-only, so nothing here may depend
on running a command by hand. Both are idempotent, and the backfill skips
records that already carry codes so it can never undo an address someone picked
in the form.

**The three levels hold together** (29 Sep 2026). The form's municipality and
barangay lists each remember which place they were fetched for and show
nothing else - "Loading…" until it arrives; taken in whatever order replies
came, a slow line had Ilocos Sur offering Ilocos Norte's municipalities. The
server refuses a municipality outside its province or a barangay outside its
municipality, and takes the names from the codes (`_check_address`), only
when a code is being set, so an older address is not refused on an unrelated
edit. An address typed before the lists existed stays on screen while it is
re-picked, and "— Select province —" puts it back.

## Health check

`https://nacc-v3-api.onrender.com/healthz/` returns
`{"status": "ok", "database": "ok"}`. It proves the database credential and
nothing else — a wrong `DJANGO_SECRET_KEY` still boots the app fine and only
shows up as broken sign-in.

## Local copy

`setup-local.bat` then `run-local.bat` from the repo root — SQLite, files on
disk, no Google sign-in, no email. Verified from an empty database: migrate,
seed_initial_data, seed_psgc, sign in, every screen renders. Details in
docs/LOCAL-SETUP.md.

```
API       http://localhost:8000      Frontend  http://localhost:5173
Health    http://localhost:8000/healthz/
Sign in   admin@racco1.gov.ph / admin1234
```

`run-local.bat` opens two windows and does not reload on backend dependency
changes — restart the API window after touching requirements or settings.

## Demo data

`manage.py seed_demo_data` invents 40 children with six months of history —
remarks, self-reports, appointments — so cross-caseload features have something
to work on. Three cohorts: steady, declining, and one whose self-reports drift
toward distress while the case notes stay reassuring. That last group is the
point; it is what a divergence detector would be built to find.

Refuses to run against a hosted database or with DEBUG=False, and the guard
runs before anything opens a connection.

**Seeded data must satisfy the rules the endpoint enforces.** Three times
now. No seeded psychologist had a bookable hour, so the calendar refused all
forty children; then the referral gate shipped and refused them again, because
the test fixtures had referrals and the seeder did not; then the same two
faults turned up on the HOSTED path, where `import_demo_data` loads the
fixture. A rule and a seeder maintained separately drift, and the tests do not
notice.

The hosted one was the worst of the three, because the repair was unreachable:
a referral is a file and availability belongs to the branch's own accounts, so
the fixture can carry neither, and `fix_demo_schedule` — which fixes exactly
this — refuses hosted databases by design. `import_demo_data` now installs
both itself. Every one of these paths is covered by a test that goes through
`booking.bookable_slots`, the real rule; asserting rows exist passes while the
calendar stays empty.

**A fixture's user ids are the exporting machine's**, so none is loaded.
`import_demo_data` deals each child a psychologist and a social worker from the
branch's own accounts in the rows, before `loaddata`, and every record's user
links move with its child (`rehome_people`): the child's local psychologist or
SW becomes its new one, a different psychologist - the one before a transfer -
becomes whoever got that psychologist's own caseload, and anyone else the
child's psychologist. `forget_custodian_contacts` leaves custodian numbers and
consent behind. Rehearsed on 29 Sep 2026 against a stand-in branch numbered
differently: before, a fresh export failed the load outright (`social_worker_id`
6 did not exist there), and once it loaded, all 198 sessions sat with somebody
other than the child's psychologist, 68 of them with a Staff account; after,
198 of 198 with the child's psychologist and every author a psychologist.
Without `--clear` only the fixture's children are dealt; a child already there
keeps its psychologist.


## Status lifecycles: one door each

Built 18 Nov 2026. The owner asked for every implicit state machine to be
found and the best change made. An inventory found about ninety. The
commonest fault was the same one three times: a status could be written
through the ordinary edit endpoint, which skipped the action that guards
the move. An archived administrator came back by a PATCH, a case closed
with no TerminationRecord, and a completed session moved into the future
and still counted as held.

- **`config/lifecycle.py` holds `Lifecycle`**, and each lifecycle declares
  its states and legal moves as a table in its own app:
  `accounts/lifecycle.py` (User: pending -> active/archived, active ->
  archived, archived -> active), `children/lifecycle.py` (Child: active <->
  inactive) and `scheduling/lifecycle.py` (Appointment: scheduled ->
  completed/no_show/cancelled; completed <-> no_show and either -> cancelled
  as a correction; cancelled is terminal). Read the table before adding a
  button that changes a status.
- **The edit endpoint never changes a status.** `refuse_edit` accepts the
  same value (forms resend everything) and refuses a different one with 400
  naming the real door ("They finish setting up themselves, when they sign in.", "Close a case
  with Terminate, which records why."). An edit also saves only its own
  columns (`edit_fields`), so an edit in flight cannot write an old status
  back over a move that won. Users.jsx no longer sends `status`: a drawer
  opened before an approval in another tab used to undo it.
- **Every move is a conditional UPDATE on the status the caller saw**
  (`move()`). A lost race answers 409 and sends nothing: no second
  TerminationRecord, email, custodian text or log line. `QuerySet.update`
  skips `save()`, so a User move passes
  `extra={"is_active": is_active_for(status)}` - forgetting it is the one
  trap.
- **A guard test per table** (`check_table()`) fails on a status choice the
  table does not list. A new status is a decision, never a default.
- **Rules this made explicit** (18 Nov 2026):
  - A social worker, and so the RACC Officer, can cancel only a SCHEDULED
    appointment. A completed or no-show one is the psychologist's record
    (403, "Only the psychologist can change a recorded outcome."); the
    psychologist and the ISA can still correct an outcome, cancelling
    included. One exception, from the Officer branch: a Staff account that
    holds the session as its own psychologist (a psychologist whose role was
    changed) corrects and cancels its own outcome
    (`scheduling/tests/test_officer_calendar.py`
    `RecordedOutcomesStayTheirPsychologistsTest`).
  - Only a scheduled appointment can be moved (start, length,
    psychologist). An appointment stays with the child it was booked for,
    whatever its status. This also closed a way around the referral gate:
    moving a booking onto a child with no referral.
  - A closed case cannot ask a psychologist ("Reopen it before asking a
    psychologist.").
  - Signing in with Google while `must_change_password` is set: the
    branch's own fix (make the password unusable) was NOT taken when it
    merged on 3 Dec 2026. `cloud-setup` had closed the same hole on 8 Nov
    (`da8ce2b`), after the branch forked: a Google sign-in clears the flag
    only for an account with no usable password, so a temporary or
    reactivated password stays and the gate still forces its change. See
    "Signing in"; `GoogleKeepsTempPasswordFlagTest` pins it.
  - Deactivating an account twice answers 400, not 500.
- **Round two** (19 Nov 2026), the same pattern on four more:
  - **PreAssessment** (`clinical/lifecycle.py`: in_progress -> completed,
    completed is terminal; pending is legacy, nothing writes it). `complete()`
    locks the consent, moves, then re-checks the consent is still signed and
    the instruments are still there, rolling back if not - one rule,
    `completion_problems(pa)`, which the demo seeder's completed rows are
    tested against. A completed one keeps its consent and instruments
    (notes stay editable) and cannot be deleted; the consent it was completed
    with cannot be deleted or un-signed. Everyone, the ISA included.
    The abandoned-open-row rule lives once, `live_open_pre_assessments()` in
    `children/models.py`, read by the progress, the care gaps and resume.
    The wizard: Review is step 6 of 6 (it printed "5.5"), going back to the
    picker starts over (asking first if notes are unsaved), resume loads the
    problems on file, and a resumed re-assessment is not called "new".
  - **Survey links** (`clinical/survey_lifecycle.py`, `INVITE_DAYS` = 7 is
    the expiry AND the unanswered gap). Submit is a conditional UPDATE on
    pending and unexpired - the one move not through `move()`, because it
    filters on expiry too. Already sent is 409 (thank-you screen), expired
    mid-submit is 410, questions changed under the page is 400 and the link
    stays open. A lost race flags nothing. An answered survey cannot be
    deleted (it would take the child's flags with it). Survey.jsx keeps the
    answers on a failed send. First acknowledgement of a flag wins.
  - **Document summaries** (`assistant/summary_state.py`): none / draft /
    confirmed. A draft is stored only if the summary is still what it was
    before the model call; a confirm that landed meanwhile wins (409, the
    page reloads). A deliberate re-summarise still replaces, after the
    screen's warning. Left open: the server reads "what was seen" just
    before the call, not from the page. A legacy report read for the first
    time is now checked too (`report_check.check_as_author`).
  - **Pages**: ChildProgressReport clears the old child on an id change and
    drops a late reply (sequence number), and the "assistant off" flag no
    longer sticks across children. Signup is one `step` value (form / code /
    recover / waiting), so an unconfirmed address cannot reach "Request
    sent", and Change it -> Back restores the address the code went to.

## Booking and the calendar

Every rule about whether a booking can exist lives in `scheduling/booking.py`,
not in the viewset. `perform_update` was never written, so rescheduling — the
thing a busy office does most — reached the model with nothing checked: an
appointment could be moved outside availability, on top of another one, or into
last week. A rule enforced on one verb is not enforced.

**Three tiers, and the difference is load-bearing:**

- The **availability window and its capacity are a preference.** A psychologist
  working outside their own posted hours is their business, and
  `own_calendar=True` waives those.
- **Overlaps are not.** Nobody is in two places at once, whatever their role.
- **Leave is not either.** `Unavailability` is a date range, inclusive at both
  ends, and unlike the referral it blocks MOVES as well as new bookings — a
  referral arriving late is paperwork catching up, but putting a session on a
  day somebody is away is wrong whenever it is done.

**The slot grid runs the same `errors_for()` the endpoint runs** — not a
cheaper approximation. `test_everything_it_offers_can_actually_be_booked` takes
every slot the grid offers and books it until the day empties. The moment the
offer and the refusal are computed two different ways the screen starts lying,
and a booking screen that lies is worse than a blank time field because it
looks authoritative.

**One rule, two ways to feed it** (3 Nov 2026, `booking.Diary`). `errors_for`
asked the database per candidate time, about six queries each: fine for a day,
thousands for a month on the hosted PostgreSQL, and the temptation was a
cheaper look-alike for the month. Instead `Diary.load(psychologist, child,
first_day, last_day, duration_minutes=, exclude_id=)` reads what the rule needs
once (the psychologist's active windows, leave overlapping the range, their
sessions and the child's, whether the referral exists: five queries, four when
moving) and `Diary.errors_for` is the ONLY place the rule is written, with the
same messages, order, `own_calendar` waiver and `exclude_id` rule. The module
function `errors_for()` loads one day and asks it; `bookable_slots`,
`why_empty`, `next_openings` and the month all read a diary and put every
candidate through the same method. A moved appointment is left out of the
sessions at load (the same as ignoring it in both clash checks and in
capacity) and lifts the referral rule. A diary raises `ValueError` for a time
or a length it was not read for rather than answering from data it lacks.
`test_month.py` holds the equivalence: every half hour of December, with and
without `own_calendar`, gives the same dict from the diary and from a fresh
`errors_for`, and every day of the month equals `/slots`. One `/slots` request
went from 37 queries to 9.

**The month endpoint** (`GET /api/availability/month/?psychologist=&month=YYYY-MM`,
optional `child`, `duration` 15-480, `exclude`): the booking drawer's calendar.
Access is `/slots`: a psychologist asks about themselves only (anyone else
404), a child must be one the asker can see (404), anonymous 401. A malformed
month, one before this month and one more than 12 months ahead are 400, the
two range refusals carrying `today` (the agency's date) so a browser on another
clock re-aims at the month the server takes instead of showing an error. One
entry per day, `state` being past (before today), leave (outranks off, so an
away weekend is shaded), open (a bookable start exists), full (a window
applies, nothing is bookable) or off (no window); `slots` are exactly what
`bookable_slots` returns, so a day marked open books. Today is judged on the
times still ahead. `reason` is one sentence only when no day is open (no
referral, no availability posted, away all month, a length no window fits,
fully booked, else "no open time in <Month>"). It carries times only: a clash's
message names a case number, and none of those messages is ever sent. A missing
referral shows every working day as "full" with the reason saying why, and the
answer says `blocked: true` so the screen can lead with that sentence. The answer also carries `reason_kind` (empty when a day is open, else referral, no_availability, away, too_long, full or none), set in the same branches as the sentence, so the screen never matches text. `today` is
the server's date in `TIME_ZONE`, which the screen uses for its "today" mark. Query count is pinned at five and tested to
stay put as windows, leave and sessions are added.

**A child needs a case referral on file before any session is booked**, checked
for every role. **A typed referral counts** (21 Dec 2026): a `CaseReferral` row with
no file (see "Reports"), so `referral_on_file`, the care gap, Needs booking and
Records all count it with no second rule. Moving an appointment that already exists is exempt, so
children booked before the rule are not stranded by it.

**One availability window a day** (9 Nov 2026, owner). Adjacent windows were
allowed, so Mon 8-12 (2) + Mon 1-5 (2) meant four sessions for a psychologist
who meant two. Now a day holds one window and its slot count ("Sessions that
day") is the day's limit: `AvailabilityBlockSerializer.validate` refuses a
second ACTIVE weekly window for a (psychologist, weekday) or a second ACTIVE
one-off for a (psychologist, date), on create, on a PATCH that moves a window
onto a taken day and on switching an inactive one back on. The 400 carries a
sentence AND `existing_id` (an integer; `DayAlreadyHasWindow` is not a
`ValidationError` precisely so DRF does not stringify it), and the Schedule
form PATCHes that window instead of POSTing (days already held are "updated",
old -> new, in the confirmation; one picked day that exists prefills the form
and the title says Edit). The target owner is checked in the serializer too,
so a colleague's day is never described to someone who may not touch it.
**A one-off window REPLACES that weekday's weekly window for that date only**
(`availability.blocks_for_day`, used by `Diary.blocks_on`, `_window_for`, the
slot grid, the month, `free_windows` and the Dashboard's "today"; a weekly
window's `booked_ahead` skips dates with an override). Capacity is read from
that one block, so the two never add up. **Databases that already hold two
windows on a day keep working and are never merged on their own**: they stay
editable (an edit that keeps the day is not refused) and the Schedule screen
offers "Combine into one" - `POST /api/availability/combine/ {ids}` keeps the
lowest id, takes the earliest start and latest end and SUMS the capacities,
under `select_for_update`; bookings are untouched. The demo installs one
8:00 AM-5:00 PM window a day with 8 slots (`demo_schedule`), and leaves a day
that already has a window alone.

Declaring leave never cancels what is booked inside it, and removing an
availability window never does either. Those sessions were agreed with
somebody; both screens report the count and change nothing.

**The redesign, phase 1** (owner, 18 Dec 2026; design
`docs/superpowers/specs/2026-12-18-calendar-booking-redesign-design.md`, all
three phases built). Frontend only. `Schedule.jsx` is now the composition and
shared state; the parts live in `pages/schedule/` (`useScheduleData`,
`ScheduleToolbar`, `ScheduleCalendar`, `BookingForm`, `AvailabilityForm`,
`LeaveForm`, `AppointmentCard`, `AvailabilityPanel`, `DayList`, `AwayBanner`,
`scheduleHelpers`).
- **One header row**: the psychologist select, status chips (`aria-pressed`,
  cancelled hidden by default), "Only my children" for `HOLDS_RECORDS` (a row
  with `name_hidden` false), Book. With more than one psychologist shown each
  event has a 5px left edge in that psychologist's colour (`psychologistColor`,
  by id); the status stays the fill. "Away this week" (Sunday-Saturday, the
  calendar's week) names each person as a button that filters to them.
- **Month cells draw no events**: "N sessions" plus up to 6 status dots (3 under
  400px, the number alone under 640px), a button whose name starts with that
  text and then the date; it opens `DayList` (a Modal, `DayListBody` is for the
  phase 2 panel). It carries `rbc-show-more` and the calendar is
  `selectable="ignoreEvents"`, or the click also opened the booking drawer.
  Week/Day scroll to 8 AM; Agenda added (its scroll box is made focusable, axe
  `scrollable-region-focusable`). Under 480px the toolbar shows "Dec 2026" and a
  View select. Height `calc` of the window, never under 520px.
- **Corrections on the card**, by the lifecycle table: completed -> "Correct to
  No-show", no-show -> "Correct to Completed", either -> "Cancel as a
  correction"; offered to the ISA or a `RECORDS_OWN_SESSION_OUTCOMES` role on
  its own session (`sel.psychologist === user.id`), which also now gates
  Completed/No-show on a scheduled one. The Officer and a SW get none on a
  recorded outcome. A 400/409 shows the server's sentence and reloads.
- Leave and Record leave show with no availability blocks; the cards are built
  from `/psychologists/` plus the blocks, and a holder of windows missing from
  `/psychologists/` reads "Not offered for booking". A card sets `?psy=<id>`,
  filters the calendar and opens the page; Back returns. Psychologists see their
  own availability as patterns. Dates written out (`weekdayDate`). Blocked
  submits are `aria-disabled` and say why in a toast (the faded look is scoped
  to `.racco-schedule`). `?availability=1` opens only for `MANAGES_AVAILABILITY`.
  The two booking care gaps link to `/schedule?book=1&child=<id>`.

**Phase 2: the side panel** (owner, 18 Dec 2026; "Phase 2 decisions" in the
design note). `DayList` is gone; the day click opens that day in Today.
- **`GET /api/schedule/needs-booking/`** (`scheduling/needs_booking.py`,
  explicitly routed, `KEEPS_RECORDS`: a psychologist 403, anonymous 401) is
  `alerts_for` over `scope_to_visible` active children, kept to
  `no_upcoming_appointment` and `follow_up_overdue`. It never restates the
  rule, and a test holds its ids equal to the Dashboard's booking care gaps
  for a SW, the Officer and the ISA. Rows: child, case number, psychologist,
  `has_referral`, `last_completed`, `overdue`, `bookable` (referral AND
  psychologist), sorted bookable, overdue, never seen, oldest. Query count
  pinned (`NeedsBookingQueryCountTest`: 11 / 11 / 8, flat with rows).
- **Layout**: from 1100px a grid, the calendar beside a panel (320px, 360 from
  1280) with Today / Needs booking / Availability; under 1100 a tab strip that
  adds Calendar, one at a time (`SchedulePanel.jsx`, `role="tablist"`, arrows,
  Home/End). `?panel=` (replace history) keeps the tab; Today is the default
  on wide screens, Calendar on narrow ones. The Calendar tab has no
  `aria-controls` (no panel element exists then; axe `aria-valid-attr-value`).
  `?psy=` opens the psychologist page INSIDE the Availability tab.
- **Today** (`TodayTab.jsx`) reads its own `todayAppointments` (the calendar may
  be paged elsewhere) through the same chips and filters, a "Next: ..., in N
  min" line (no live region: it changes every minute) and "Away today".
  Completed/No-show on a past scheduled row come from `canRecordOutcome`, the
  card's own rule, and `useOutcomeConfirm` is the one confirm and action for
  both. A cancel or an outcome also refreshes Needs booking (`loadAll`).
- **Needs booking** (`NeedsBookingTab.jsx`, `useNeedsBooking.js`): "Find a
  time" asks `/availability/next-slots/?child=` for that row on press; a time
  opens the form preset. "Can't book yet" links a missing referral to
  `/reports?upload=1&child=` (Records reads no `upload`) and a missing
  psychologist to `/children?edit=`. The tab's count is the bookable rows.
- **Booking sits in the panel from 1100px** (a Drawer below). Every opener
  goes through `startBooking()`, which asks "Close without saving?" before
  replacing a form that CHANGED (compared with what it opened with, so a
  preset is not a change): with no scrim, the toolbar, a slot click and
  Reschedule are all live while it is open. Focus goes to the heading per
  opening (`openKey`), and back to the `data-return-focus` row, else the
  opener, else `[data-schedule-book]`. A psychologist not in `/psychologists/`
  (unverified) shows as "<name> (not offered for booking)" rather than a blank
  select. The refusal sits in an always-mounted `role="alert"` wrapper.

**Phase 3: shading, who is free, drag, live refresh** (owner, 18 Dec 2026;
"Phase 3 decisions" in the design note). No backend change.
- **Shading** (`useMonthShading.js`): Month view only, and only when ONE
  psychologist is shown (their own calendar, the filter, `?psy=`). One
  `/availability/month/` per (psychologist, month) with NO child - `Diary`
  treats no child as referral-ok, pinned by
  `test_with_no_child_every_day_matches_the_slot_endpoint`. Cells say "N times open" (the count is bookable half-hour start times, not sessions; "Open" in a narrow cell)
  / "Full" / "Away" / "Day off" (the word is `aria-hidden`; it is in the day
  button's name after the visible text), past days nothing, a legend below.
  Months before this one or past 12 ahead are never asked (a 400 each).
  `loadAll` invalidates it; a failed refetch shows nothing rather than the old
  picture.
- **Who is free** (`WhoIsFree.jsx`, Availability tab, `KEEPS_RECORDS`): one
  `/availability/psychologists/` with no child or day, open first, "Next open:
  <day>" or the server's label, "(not offered for booking)" for anyone missing
  from `/psychologists/`; a row sets `?psy=`. Non-open rows are a dashed
  border, never dimmed text (opacity failed axe contrast).
- **Drag** (`useDragMove.js`, react-big-calendar's own dragAndDrop addon):
  Week and Day only, no resize. `canDragReschedule` = the card's
  `canReschedule` (one helper for both) plus a future start. A drop asks,
  PATCHes `start` with the stored `duration_minutes`, and moves nothing on
  screen before the 200; a refusal is the server's sentence in a toast. The
  card's Reschedule stays the keyboard path.
- **Live refresh** (`useLiveRefresh.js`): every 60 s while visible and on
  becoming visible, a quiet re-read (no toasts, no alert lines) of the range,
  today, leave, availability, the shading and Needs booking when its tab is
  open. Paused until the first load lands and while the booking form, a
  drawer, the card, an outcome question, any `useConfirm` dialog
  (`confirmIsOpen()`) or a drag is open. "Updated N min ago" in the toolbar,
  not a live region. `window.__RACCO_LIVE_REFRESH_MS` shortens it for a
  browser test. Week scroll is kept (a Playwright click on an off-screen
  event scrolls the grid itself; click a visible one when checking).

**The calendar screen** (`pages/Schedule.jsx`, tested in a browser as a SW, a
psychologist and the ISA on 2 Oct 2026):

- **Away days are shaded** (`dayPropGetter`), but only on ONE person's
  calendar - a psychologist's own, or the one picked in "Show one
  psychologist". With everyone showing, a day is not closed because one person
  is away, so there it is only NAMED ("Away: M. Bulan") in the month cell. Only
  upcoming leave is fetched (`?upcoming=true`), so past leave is not shaded.
- **A psychologist records their own leave** from "Away & leave" on their
  availability card, which opens the same page the ISA gets for them
  (`canRecordLeave`: the ISA for anybody, a psychologist for themselves - the
  server's rule). That page used to be admin-only, so they could not record
  leave or see what the ISA had recorded for them. The leave serializer does
  not require `psychologist`; the view fills in the psychologist's own and
  asks anybody else "Whose leave is this?".
- **The booking drawer's Day field is a month calendar** (3 Nov 2026,
  `pages/schedule/MonthSlots.jsx`, the asking and month state in
  `monthSlots.js`). It replaced a native date box and five "next working day"
  chips worked out from the weekly pattern, which gave a fully booked day a chip
  and showed about a week. One `GET /availability/month/` per psychologist,
  child, length (the standard hour, or the moved appointment's own), moved appointment and month (stale answers are never drawn:
  the answer carries the key it was asked for); the Time grid reads the chosen
  day from that same answer, so no second request, and a day or time the answer
  no longer offers is cleared. Sunday-first like the Calendar. Only an "open"
  day can be chosen; full, away, day-off and past days are `aria-disabled`, not
  `disabled`, so the keyboard still lands on them and hears why ("Tuesday,
  November 17, away on leave"). Arrows, Home/End and PageUp/PageDown move
  (roving tabindex; a key that crosses a month pages first, then focuses).
  Months run from this one to twelve ahead, the server's own window. **No day
  is chosen until somebody picks one**, except where the drawer opens WITH one
  (moving an appointment, or a click on a Calendar day): it opens on that month
  with the day chosen, and a move passes `exclude` so its own time is offered; a
  day that is not open (a past one) is cleared. Paging a month keeps the pick (the chosen day's times are held for the same psychologist, child and length, and only the month a day belongs to can say it is no longer open).
  A month with nothing open puts the server's reason in an amber alert ABOVE
  the grid, with "Next month" only when `reason_kind` is away, full or none (a missing referral, no posted hours or a length no window fits read the same next month); when `blocked` (no case referral) the working
  days carry no "Full" word and their names say a referral is needed. The month
  the drawer opened on is remembered, so a preset day that turns out not to be
  open clears with a line ("Dec 6 is not open for ...") and the month stays.
  Non-open cells have a hover title. A cell's accessible name STARTS with its
  visible text ("5 14 open, Thursday, November 5, ..."), or voice control says
  what it sees and misses (axe `label-content-name-mismatch`, WCAG 2.5.3). A
  refusal is scrolled into view, since it sits at the top of a tall drawer. After a refused booking (400 or
  409) the month is asked again. Under 360px the word "open" goes and the count
  stands alone. Measured locally, the month answer takes 70-350 ms.
- **The booking Length field is gone** (owner's notes, 14 Nov 2026, Social Workers and Psychologist columns). Every door that books (the Calendar drawer, the record drawer's next slots, the dialog after accepting a case) sends `SESSION_MINUTES` (60, `utils/child.js`), and `DURATIONS` is deleted. **A move keeps the appointment's own stored `duration_minutes`**: the drawer still asks the month endpoint and the psychologist picker with it and sends it back unchanged, since a 30 or 90 minute session from before would otherwise be judged and saved as 60. The card subtitle and agenda rows show minutes only when not 60 (`lengthNote`). The API is unchanged (`duration_minutes` still accepted, default 60; `BookingWithoutALengthTests`).
- **A fully loaded psychologist cannot be picked** (9 Nov 2026,
  `GET /api/availability/psychologists/`, `booking.psychologist_picker`,
  `pages/schedule/psychologistPicker.js`). The drawer's Psychologist select asks
  which active psychologists have a bookable time on the chosen day (or a day
  that came with the drawer), else in the WHOLE booking window (10 Nov 2026):
  today to the last day of the month 12 months ahead, `booking.last_bookable_day`,
  the same `MONTHS_AHEAD` the month endpoint and the day check use. It reads one
  `Diary` per psychologist for that whole range and puts every candidate through `slots_on`, the booking
  rule itself, never a count of places: states open / full / away / off, with
  `next_open` and a short date-only `label` ("Fully booked on Thursday,
  November 12"; "No open time in the next 12 months" for a range). With no day
  the walk starts today and STOPS at the first open day, which is `next_open`,
  so an open psychologist is cheap; `open_days` was dropped because it forced a
  full scan. Five psychologists full all year measured 0.3 s locally. Staff, the RACC Officer and the ISA only (a psychologist 403, nobody
  signed in 401); a child the asker cannot see, or an `exclude` that is not an
  appointment of that child, is 404; a missing referral answers `blocked: true`
  and judges nobody (state "unknown"). The select greys non-open names with
  their reason in BOTH modes (it used to grey nobody in range mode, when the
  range was shorter than the window), never the chosen one, and fails open on an error or `blocked`;
  the booking refusal stays the authority, and a refused booking asks again.
  The Calendar's "Show one psychologist" filter is unchanged.
- **The drawers and the appointment card are the shared `Drawer` and `Modal`**
  from `ui`, so Escape, a close button, a focus trap and focus return come
  with them. Hand-built overlays had none of those. The card closes when
  Reschedule opens the drawer, or the first click only dismissed it.
- **An edit says it is an edit.** A weekly pattern is edited with no block id
  (`blockForm.byDay`), so "is there an id" read as "add": the title, button and
  toast said "Add Availability". `editingBlock` covers both. The weekday
  ticks still key off the id - editing a pattern needs them.
- **An edit is checked against whose it is BEING MADE, not only whose it
  was** (`perform_update` on availability and leave). It checked the current
  owner only, so a psychologist could PATCH their own window or leave onto a
  colleague - and mark THEM as away. Naming themselves again stays fine: the
  pattern editor resends the owner with every block.
- The "Away" tag in a month cell becomes a dot under 640px (`.racco-away-tag`):
  the cell is ~50px wide and the word showed as a lone "A".
- Refusals read as sentences (`firstError`), never `{"end_time": [...]}`.
- axe-core on `/schedule`: what remains is react-big-calendar's own Week/Day
  markup (`aria-required-children`/`-parent`, the unfocusable `.rbc-time-content`);
  see "Accessibility". The drawers and the availability page audit clean.

## Removed: the adoption tracker and SAMD readiness

Both were removed on 17 Sep 2026 at the owner's request — the `adoption` and
`samd` apps, their API routes, and the `/adoption`, `/adoption/case/:id` and
`/samd` screens.

- **The "Adoption" CASE TYPE was not removed and must not be.** It is a
  different feature that happens to share the word: `Child.case_type`,
  `type_of_adoption`, `TYPES_OF_ADOPTION` and the "Adoption finalized"
  termination reason are all core case management and all still in use. Same
  for `NACC-SAMD-GF-000` — that is the agency's paper certification form, which
  the Agency Summary still mirrors; it was never the `samd` app.
- **The teardown migration lives in `children`, not in either departing app**
  (`children/0019_drop_adoption_samd`). A migration inside `adoption` would have
  been deleted along with it, so a database that already had the tables would
  never be told to drop them — the code goes, the tables stay, forever.
- **It deletes the `django_migrations` rows too**, and that is the point rather
  than tidiness: leaving `adoption.0001_initial` behind means an app called
  `adoption` created later is read as already migrated, skipped, and its tables
  never created. That is exactly the `ai` app trap described under "The
  assistant app". Deleting the rows makes both names genuinely free again.
- The models used explicit `db_table` names (`tbl_adoption_*`, `tbl_samd_*`),
  not the `app_model` names Django would generate. A `DROP TABLE` written from
  the app label would have silently dropped nothing.
- Data dumped to `adoption-samd-backup.json` before the drop (312 rows, all
  adoption; SAMD had never had a single assessment).

## Getting an account

Rebuilt 16 Dec 2026 (owner's request; design
`docs/superpowers/specs/2026-12-16-gmail-code-sign-in-design.md`). **Gmail only,
no password, no approval queue for new people.** The flow:

```
/login   email -> code -> (no account yet) pick role + details -> in
                       -> (set-up account) pick role + details -> in
                       -> (active account) straight in
/signup  redirects to /login, keeping ?email=
```

- **One door since 17 Dec 2026** (owner; design
  `docs/superpowers/specs/2026-12-17-one-door-sign-in-design.md`). People
  typed a new address into the sign-in form, were mailed nothing (no account)
  and read it as a broken email. Now `code/request/` mails a SIGNIN code to a
  mailable account and a SIGNUP code to a Gmail address no row uses (unless
  `queue_is_full`); any existing row it cannot serve (administrator,
  archived, pending) and a non-Gmail address with no account get nothing.
  Every branch answers the same 202 sentence, and each "not mailed" branch
  writes one INFO line saying why. `code/verify/` checks a SIGNUP code only
  when no row at all uses the key, and creates the SETUP account through
  `_create_setup_account` (shared with `signup/confirm/`), answering
  `setup_required` with no token. The request door charges `register_resend`,
  not `register_attempt`. `signup/start/` and `signup/confirm/` stay for
  compatibility; the route table did not change. The screen: "Sign in or
  create your account", "Email me a code", "We emailed a 6-digit code to
  <address>" with Change, one "Didn't get it? Check Spam, or send a new code" line (trimmed 18 Dec 2026: no step dots, no tip list, no second Back link), and the ISA's quiet
  "Administrator? Sign in with password". `Signup.jsx` is gone.
  `accounts/tests/test_one_door.py`.

- **A password is optional, made inside NACC SYS** (owner, 18 Dec 2026; design
  `docs/superpowers/specs/2026-12-18-password-or-code-sign-in-design.md`,
  `accounts/password_views.py`, `accounts/tests/test_password_option.py`). The
  emailed code always works (not for the Administrator); a password is a second
  door for someone who cannot or does not want to use it. Made at set-up
  (`auth/setup/` takes optional `password` + `password_confirm`, judged by
  `validate_password(password, user)` after the names are on the account, errors
  `{"password": [...]}`, set before the session is minted) or later from My
  Profile. **`code/verify/` adds `password_ticket`** to an ACTIVE non-admin
  answer: `TimestampSigner(salt="accounts.password")` over `<id>:<session auth
  hash>`, 15 minutes, good for `POST /api/auth/me/password/` only, dead once the
  hash moves, never issued for an Administrator (`read_password_ticket`). The
  routes, own account only, no id: `GET auth/me/password/` -> `{has_password,
  can_remove, needs}`; `POST auth/me/password/code/` mails an `EmailCode`
  purpose `password` (the ISA too, since 24 Dec 2026; accounts 0028, choices only);
  `POST auth/me/password/ {new_password, confirm, current_password | ticket |
  code}` (with a usable password: current, ticket or code; without: ticket or code;
  the new password is judged BEFORE the proof so a weak one does not burn a
  code; a wrong current password or code counts in the sign-in lockout);
  `DELETE auth/me/password/ {current_password}` (400 for the ISA, who always
  signs in with a password; clears `must_change_password`). **Every write
  answers `{access, refresh, user}`**: the hash change ends every session, this
  tab's included. Each write is one SECURITY line of `ActivityLog.kind`
  `password` (no migration, no choices), worded by kind in the ISA's security
  log ("<name> made a password / changed their password / removed their
  password"), and one notice email to the account's own address after commit
  (`children.notifications.send_password_notice`: no child, no password, no
  link, the usual safety line, "Not you? Tell the ISA.", not switchable off).
  **The password door matches Gmail spellings now**: `LoginSerializer.validate`
  resolves what was typed through `gmail.email_key()` to the stored address, and
  `LoginView` keys its lock by that key, so both doors share one lock per inbox.
  A SETUP account, a code-only account and a wrong password all answer the same
  401.
- **Forgot password is its own flow, for every account, the ISA included**
  (owner, 24 Dec 2026: "I cant change passwords"; design
  `docs/superpowers/specs/2026-12-24-forgot-password-rebuild-design.md`,
  `accounts/reset_views.py`, `accounts/tests/test_forgot_password.py`). Three
  open endpoints and no session: `POST auth/password/forgot/ {email}` (always
  202, one sentence; `EmailCode` purpose `reset`, accounts 0030; lookup and send
  on a background thread), `auth/password/forgot/verify/ {email, code}` ->
  `{reset_ticket}` (15 minutes; id, `email_key` and hash), and
  `auth/password/reset/ {reset_ticket, new_password, confirm}` -> **no
  token**: the page then signs in through the password door, so a code still never
  signs an Administrator in and a takeover completes at that sign-in. None of
  the three is refused while sign-in is locked.
  - **The Administrator gets 5 reset codes per 24-hour window**, others 5 an
    hour: at 5 an hour the ISA's code could be guessed 600 times a day. Somebody
    can use the 5 up; the server reset key is the fallback.
  - **A lock dies with the password it was about**: the email+IP keys in
    `lockout.py` carry a digest of the password hash, because locks live in each
    gunicorn worker's memory and a reset reaches one worker only. The
    address-wide lock stays.
  - **A password cannot start or end with a space**
    (`password_rules.NoEdgeSpaceValidator`): sign-in trims what is typed, so one
    could be saved and never used.
  - **`select_for_update()` on a user with `select_related("role")` needs
    `of=("self",)`.** PostgreSQL refuses to lock the nullable join, SQLite
    ignores it: every My Profile password change answered 500 on the hosted copy
    while the suite passed. `test_row_locks.py` guards `accounts`; run the
    password tests on PostgreSQL when touching these writes.
  - Screens: `Login.jsx` views for the reset code and new password; the
    temporary-password gate and My Profile > Change both offer "email me a
    code"; the account menu's "Change password" opens
    `/profile?tab=notifications&password=1` (its own box is gone). While a
    password write is in flight `client.js` holds other requests' 401s, or
    one of them signed the person out before the fresh tokens arrived.
    `auth/change-password/` stays only for pages opened before a deploy.

- **One account per inbox** (`accounts/gmail.py`, `User.email_key`, unique).
  `j.doe@gmail.com`, `jdoe@gmail.com`, `jdoe+x@googlemail.com` are one account:
  the key drops dots and a `+tag` and folds googlemail.com. The account stores
  the address as typed (lowercased); every lookup goes by the key. `save()`
  derives it, including on a partial save that names `email`. A non-Gmail
  address keys as itself lowercased, which is how older accounts stay unique.
  Migration 0022 backfilled the keys; of two rows that collided the LATER one
  keeps a NULL key and a log line. `google_auth.py` was not changed and does not
  look the key up: a dotted Google address that is another account's inbox
  would hit the unique constraint instead of being matched.
- **`EmailCode`** (accounts 0021) is the code, keyed by (`email_key`,
  `purpose` signup|signin), in a row and not the cache, for the reason the
  phone code is. Only an HMAC of the code (SECRET_KEY) is stored. Ten minutes,
  five guesses (the fifth wrong one burns it), used once, a minute apart and
  five an hour per row; asking again mails a NEW code and resets the guesses.
  The per-IP counters are `signup_limit`'s: `register_attempt` when a sign-up
  code is really mailed, `register_resend` for sign-in code requests,
  `register_confirm_failure` for wrong codes at either door.
- **Five open endpoints** (`accounts/code_views.py`): `signup/start/` and
  `code/request/` ALWAYS answer 202 with one fixed sentence - a taken,
  archived, pending, set-up or administrator address is mailed nothing and
  reads like a free one (the only 400 is "Use a Gmail address", which is about
  the shape typed). `signup/confirm/` creates the account, `code/verify/` signs
  in, `auth/setup/` finishes a new account. Every wrong or expired code reads
  as one refusal sentence.
- **`User.SETUP`** is a new status: a confirmed address with no role, no
  password and no way to authenticate (`is_active` follows status). Confirm
  creates it (`self_signup=True`, `email_verified=True`, unusable password).
  Verifying a code for one returns `{state: "setup_required", setup_ticket}` and
  **never a token**: a roleless account stays refused by `authentication.py`.
  The ticket is a `TimestampSigner(salt="accounts.setup")` over
  `<id>:<session auth hash>`, thirty minutes, good for `auth/setup/` only, and
  dead once the account is not SETUP. Setup takes `capabilities.CLAIMABLE_AT_SIGNUP`
  (Staff or Psychologist, never Administrator and never the RACC Officer: the ISA
  gives those), the names (`middle_name` is stored as an initial, since
  `middle_initial` is five characters) and an optional mobile (stored UNVERIFIED).
  **No PRC licence is asked** - the licence was removed from the product on
  17 Nov 2026; a psychologist is vetted by the ISA instead (next bullet).
  `SETUP` is in `USER_LIFECYCLE` (SETUP -> ACTIVE by finishing set-up, SETUP ->
  ARCHIVED by the ISA's Archive).
- **The ISA keeps the password door** and a code can never sign an
  Administrator in or be requested for one: a mail outage must not lock out the
  person who would fix it. (A mailed RESET code is another thing: it only lets
  the ISA choose a new password, above.) The code door serves every other ACTIVE account
  (Staff, Psychologist and the RACC Officer: `capabilities.EVERY_ROLE` less the
  Administrator), whatever the address, so an Officer or an account that used
  to sign in with Google can sign in by a mailed code as well as by its
  password. A new SETUP person only ever chooses Staff or Psychologist.
- **No approval, but a psychologist is held back until the ISA verifies them**
  (`accounts/verification.py`, `UserProfile.verified_at/_by`; replaced the
  licence check on 16 Dec 2026, once the PRC licence was gone). A
  self-signed-up psychologist can work at once but is not in `/psychologists/`
  and cannot be asked to take a child: the SAME helper
  (`offerable_psychologists`, `is_offerable_psychologist`) feeds the picker, the
  child serializer's refusal and `assignment.request_assignment`, so offer and
  refusal cannot drift. "This psychologist has not been verified by the ISA
  yet." One already holding or already asked passes an edit that resends them.
  `POST /api/users/<id>/verify/` (ISA only, idempotent, psychologists only,
  activity kind `verified`). Migration 0022 marked every psychologist that
  existed. `UserSerializer` gains `has_password`, `verification_pending`,
  `self_signup`; the psychologist's Dashboard says "The ISA has not verified
  your account yet. Until then, social workers cannot send you cases."
- **The ISA reviews after the fact**: the console's `new_accounts` queue (self
  sign-ups of the last 14 days, not archived) and `psychologists_to_verify`
  (label "Psychologists to verify", hint "Not offered to social workers until
  verified", a "Verified" button on each row). Remove is
  the existing Archive; an archived `email_key` can never sign up or ask for a
  code again. Unfinished SETUP accounts are deleted after 7 days and spent codes
  a day after expiry (`accounts/signup_cleanup.py`, hourly per process from the
  two request doors, or `manage.py prune_signups [--dry-run]`).
- **Failures count once, for both doors**: `lockout_log.register_sign_in_failure`
  is what `LoginView` and the code door both call, so the lockout line is written
  the one way the console recognises. Both doors key the lock by the normalised
  address (`gmail.email_key`), so two spellings of one Gmail address share one
  lock across the code door and the password door (since 18 Dec 2026). The sign-up and set-up lines carry
  `ActivityLog.kind` `self_signup` and are worded by kind, never by their words;
  they are a bulk kind in the ISA's security log (newest five, the rest counted).
- **The access-request queue is gone** (owner, 16 Dec 2026; design
  `docs/superpowers/specs/2026-12-16-user-management-revamp-design.md`).
  **accounts 0024** deleted every PENDING account on every database, through
  the historical models so each `on_delete` applied (an account that owned
  something protected is skipped and printed, never a failed deploy), and wrote
  one security line when it removed any. Declined (archived) addresses stay
  archived and blocked. Removed: `approve/`, `decline/`, `users/pending-count/`,
  `auth/signup/` and the verify-email pair, `SignupSerializer`,
  `email_verification.py`, `send_access_approved_notification`, the console's
  `access_requests` queue. The `EmailVerification` table stays, unused.
  `User.PENDING` stays a choice for history and in the lifecycle table only as
  PENDING -> ARCHIVED; an edit trying to approve one is 400 "Access requests are
  gone; this account cannot be approved." Old audit lines (`approval`,
  `decline`, `request`) are still read by the security log.
  - **The Google door only signs in.** An address that matches no account (or
    a leftover PENDING row) is 403 "No account uses this Google address. Sign
    up with Gmail on the sign-up page."; nothing is created, and a claimed
    `requested_role` is ignored. An ACTIVE account it matches still signs in as
    before; archived, wrong-role and another-subject refusals stay the generic
    401.
  - **`User.save()` derives `is_active` from `status`.** Never set `is_active`
    directly.
  - **The RACC Officer cannot be claimed, and only the ISA grants it**
    (`CLAIMABLE_AT_SIGNUP` is Psychologist and Staff, and the Gmail set-up step
    reads the same list). The ISA gives it by inviting someone as Officer or by
    changing a role. A Staff account that holds active records cannot change
    role (`accounts/role_change.py`).
  - **The outstanding-rows ceiling** (`signup_limit.queue_is_full`) counts SETUP
    accounts only.
- **Invite by Gmail** (`POST /api/users/`, `UserViewSet.create`, 16 Dec 2026).
  Any role but Administrator: the address must be Gmail
  (`gmail.normalise`, 400 `{"email": ["Use a Gmail address (name@gmail.com)."]}`
  otherwise, checked in `UserWriteSerializer.validate`); the account is created
  ACTIVE with that role, `set_unusable_password()`, `must_change_password`
  False, `self_signup` False, `email_key` from `save()`; a second spelling of
  an inbox is the usual "Another account already uses this address." 400. A
  Psychologist is marked verified at once (`UserProfile.verified_at/_by`, the
  ISA vetted them by inviting). The Officer can be invited. The person is
  mailed `children.notifications.send_account_invitation` ("Your NACC SYS
  account is ready", who invited them, the role, the site address, "Sign in
  with this Gmail address; we will email you a six-digit code. There is no
  password.", the safety line; the button is `/login?email=<address>` and signs
  nobody in). Response: the user plus `invitation_queued`; no `temp_password`.
  **An Administrator is unchanged**: temporary password, `must_change_password`,
  `admin_takeover_pending` while another is active, `temp_password`,
  `email_queued` and `sms_queued` in the response, any address - a code never
  signs an Administrator in.
- **Mail transport** (`children/notifications.py mail_transport`): Gmail's SMTP
  with an app password (`GMAIL_APP_PASSWORD`, `GMAIL_USER` defaulting to
  `BREVO_SENDER_EMAIL`, `smtp.gmail.com:587`, STARTTLS, `EMAIL_TIMEOUT` 15)
  when set, else Brevo, else the console line. `_post` is still the one door and
  converts Brevo's payload; the calendar invite keeps `text/calendar` with its
  METHOD. Empty under `manage.py test`. The console's email row and the
  Settings test say which transport. docs/LOCAL-SETUP.md has the steps.
  Gmail sending works on the local copy and on a paid Render instance, never
  on Render's free plan, which blocks outbound SMTP (since 26 Sep 2025); when
  Gmail fails and `BREVO_API_KEY` is set, `_post` logs a warning and sends the
  same message through Brevo (`_send_brevo`, from `BREVO_SENDER_EMAIL`), and
  the Test button says "Gmail could not be reached; sent through Brevo
  instead". With no Brevo key Gmail's failure stands. Design:
  `docs/superpowers/specs/2026-12-16-isa-alerts-and-mail-fallback-design.md`.
- **A SETUP account must never read as staff.** It has no role, so every role
  filter drops it; `status=User.ACTIVE` filters drop it too. Check a new list of
  people the same way.
- **Demo reset** (accounts 0023, owner 16 Dec 2026): runs once on `nacc-v3-demo-api` only (`RENDER_SERVICE_NAME` guard), removing every account but the Administrator - staff, psychologists and the RACC Officer alike, whatever their status - so the Gmail sign-up can be tried with fresh addresses; children kept with no holder, records repointed to the ISA. Every relation to the user model is found from the historical models and depends on the latest migration of every app that has one (admin, activity, assistant, children, clinical, scheduling), so a migration added later to one of them must not be missed: check `User` relations when the migration graph changes. A no-op everywhere else.

## User Management (revamped 16 Dec 2026)

Owner's request; design `docs/superpowers/specs/2026-12-16-user-management-revamp-design.md`.
The Credential Handoffs and Access Requests tabs are gone; `/users` is one
screen with no tabs.

- **Backend**: see "Getting an account" (the queue is gone, 0024, the Google
  door only signs in, "Invite by Gmail"). `UserSerializer` already carries
  `has_password`, `verification_pending`, `self_signup`, `last_login`,
  `created_at` and `google_linked`; the strip and the "New" mark are counted in
  the browser from `/users/`.
- **Overview strip** at the top of the card: Active (with a by-role line),
  Setting up, Needs verifying, New this week, Not signed in 30+ days (the
  console's dormant rule) and Deactivated. Each is a button that sets the
  filter (`aria-pressed`); a zero is shown quietly, never hidden.
- **"Signs in with"**: Administrator, or any account with `has_password` ->
  Password (a non-admin with one: "Code or password"); everyone else "Emailed
  code".
- **"New" mark** on a self sign-up of the last 14 days (the console's
  `new_accounts` window), with a visible Remove that runs the Deactivate
  confirmation.
- **Verify in the Directory**: a psychologist with `verification_pending` shows
  an amber line and "Mark as verified" in the drawer and the row menu
  (`POST /users/<id>/verify/`, asked first, then reloaded).
- **"Invite someone"** replaces Create account: Gmail address, names, role
  (an Administrator shows the temporary-password modal as before; anyone else
  an end dialog reading `invitation_queued`). `?new=1` opens it.
- **Issue temporary password** stays, only where `has_password` is true, and
  never for the ISA's own account (400; the reload signed them out before they
  could read it) - that row points to My Profile.

## Signing in

- **A new person signs in by a mailed code** (see "Getting an account"): email,
  then the six digits, then - once, for a new account - the role and details.
  No password exists for them (`set_unusable_password()`), so the Users drawer
  hides "Temporary password" (`has_password`). The code door mints tokens through
  `LoginSerializer.get_token`, so `pwd` and the role claim are exactly a
  password sign-in's, and it counts failures in the same lockout. **It serves
  every ACTIVE account but the Administrator's, the RACC Officer's included**
  (a code door that skipped a role in `EVERY_ROLE` would strand it now that the
  Google button is off the screens); `SIGNS_IN_WITH_GOOGLE` is still the list
  for the old Google endpoints.
  **A password is the optional second door** (18 Dec 2026). Anyone may make one
  at set-up or from My Profile (`/api/auth/me/password/`, the code-verify
  `password_ticket`); "Forgot password?" is its own flow; the password door matches Gmail spellings and shares the code door's
  lock. See "Getting an account" for the routes and rules.
- **The sign-in page is one glass card inside the drawing's heart** (owner,
  28 Dec 2026; `AuthLayout.jsx`, `pages/login/login.css`). From 1100px the
  card's centre follows the heart (x=960 of the 1440x900 drawing) and the seal,
  name and motto lie on the sky beside it; under that, a brand row above the
  card. It replaced the navy and white split box, so notes below about a brand
  panel are history. "Create an account" (`/signup` lands on `/login?new=1`) is
  presentational: its own heading and Email / Code / Set up steps, the same
  `sendCode`, and each side works for either kind of person. The code is ONE
  input drawn as six cells, never sent by itself (a wrong digit costs one of
  five guesses); "Open Gmail" shows for Gmail addresses only and carries no
  address. The password gate and "server is waking" use the same card.
- **The sign-in card is email first** (owner, 21 Dec 2026, `Login.jsx` view
  `email`, styles `pages/login/login.css`). It shows the Email field and two
  buttons side by side: "Email me a code" (primary, the form's submit, so
  Enter in the email field asks for a code: it works for everyone, new people
  included) and "Use password". They stack under 460px. Both say "Type your
  Gmail address above first." when it is blank.
  - "Use password" sets `method` to `'password'`. The password field opens
    in place (`.racco-signin-reveal`, a 0fr -> 1fr grid row, 220 ms, none
    under reduced motion) and takes the focus. Then come "Forgot password?",
    "Sign in", the "or" divider and "Email me a code instead". The API calls
    and every other view (code, setup, newpw, forced) are unchanged.
  - **The browser remembers the method**: `localStorage`
    `nacc-signin-method` holds `password` or `code`, written after a
    successful sign-in by that door. It holds the word only, never the
    address. `password` opens the card with the field already open. Focus
    goes to it only when `?email=` filled the address; otherwise the email
    field keeps its autofocus.
  - **The password input stays mounted while shut**, with `inert` and
    `aria-hidden`, so Tab skips it and a password manager can still fill it.
    A value appearing while no method is chosen opens it. Checked with a
    scripted fill only. Chrome may not autofill an `inert` field: if a real
    password manager does not, drop `inert` and keep `aria-hidden` plus
    `tabIndex={-1}`.
  - Verified 21 Dec 2026 in Playwright with the API mocked, at 1440 and 390,
    and live on the demo (bundle `index-DHQItpc9.js`).
  - **axe-core is clean on it** (22 Dec 2026): nine views (email, empty-email
    error, password, wrong password, remembered password, code, wrong code,
    setup, forgot-password code) at 1440 and 390, WCAG A/AA plus
    best-practice, no violations. The two it had, `landmark-one-main` and
    `region`, came from `AuthLayout.jsx`: the form panel is now `<main>` and
    the brand panel `<section aria-label="About NACC">` (not `aside`/`header`,
    which index.css hides in print). Screenshots before and after are
    pixel-identical.
- **The ISA has a way back: the server reset key** (owner, 16 Dec 2026; design
  `docs/superpowers/specs/2026-12-16-isa-recovery-and-officer-emails-design.md`,
  `accounts/isa_recovery.py`). `ISA_RECOVERY_PASSWORD` (12+ characters) is
  applied by `boot_tasks` as its last step (`==> ISA recovery`) and by
  `manage.py recover_isa [--dry-run]` locally. It sets the single ACTIVE
  Administrator's password, flags `must_change_password` and ends every session
  (`pwd` follows the hash). With none active, or more than one,
  `ISA_RECOVERY_EMAIL` must name the Administrator (an archived one is moved to
  ACTIVE through `USER_LIFECYCLE.move` with `is_active`); anything ambiguous is
  refused with one sentence. **Each value works once**: `IsaRecoveryUse`
  (accounts 0025) keeps an HMAC of it under SECRET_KEY, never the value, so a
  variable left set cannot reset the new password at every wake-up. It never
  raises, so boot never fails over it, prints the address masked and never the
  password, and writes one SECURITY line of `ActivityLog.kind` `recovery` that
  the console words by kind. The overview's `recovery_key_set` (a bool) makes
  System health show an amber "remove it" line. A lockout lives in the process
  cache, so the restart clears it. Steps: docs/LOCAL-SETUP.md "If the ISA cannot
  sign in". Local work only; the hosted note in CLOUD-DEPLOYMENT.md is reference.
- **Every token carries `pwd`**, Django's `get_session_auth_hash()`, checked on
  the access path and on refresh. Changing a password now ends the sessions
  that used the old one; without it a refresh token kept renewing for a day and
  "please sign in again" was theatre. **A token with no `pwd` claim is
  refused**, so everybody signs in once after that ships. Expected, not a fault.
- **Tokens live in `sessionStorage`**, via `api/session.js` so the client and
  AuthContext cannot disagree about where they are. Closing the browser ends
  the session. Each tab holds its own copy.
- **A new tab borrows the sign-in from an open one** (owner, 26 Oct 2026; design
  `docs/superpowers/specs/2026-10-26-shared-tab-session-design.md`): a
  notification email's button opened the form beside a signed-in tab. A tab
  with no token asks over the `nacc-session` BroadcastChannel (same origin,
  same browser profile) and waits at most 400 ms.
  - **Whose a session is comes from the token's own `user_id` claim**
    (`heldUserId()`), never from screen state. A tab still loading knows it,
    and a share cannot be mislabelled.
  - **An email's button (and the calendar invite's link) carries
    `for=<recipient id>`**, and such a tab borrows only that user's session.
    `for` is stripped from the address at start-up, so bookmarks never carry
    it. Without it, the tab borrows only if every answer names the same user.
  - **`/login`, `/signup` and `/survey/` never borrow**, and neither does a
    tab that has just dropped a signed-out session. `/login` must always
    reach the form: a dead session is sent there and must not come up as
    whoever else is signed in. The temporary-password email's button goes to
    `/login` for that reason.
  - **Signing out signs out every tab of that account in this browser**, a
    password change included. Tabs are matched by the refresh token's last 24
    characters or its `user_id`, so a tab still loading is caught.
    `{tail, userId}` is also listed in `localStorage` for 24 hours, for a tab
    that was discarded or navigated away at the time. Signing in again blanks
    the user's id in those entries but keeps the tails, so an old tab stays
    dead.
  - **The start-up drop is decided once, at module load**, like `for`. React
    StrictMode runs effects twice in dev (`run-local.bat`). A flag kept
    inside the effect was forgotten by the second run, which then borrowed
    somebody else's session.
  - A tab told by ANOTHER tab clears only its tokens, its Recent list and its
    user. It leaves the drafts alone, because a late message would delete
    what the next person typed.
  - Only a refused refresh (401) ends the session in every tab. A network
    failure ends it in one tab, as before.
  - Still `sessionStorage`, never `localStorage`.
  - **It relies on refresh tokens NOT rotating**: turn on
    `ROTATE_REFRESH_TOKENS` and one tab's refresh kills the token the others
    hold.
  - **Script on any page of the origin can now ask for every tab's tokens**,
    which rests on nothing being able to run script here.
- **A Google account has `set_unusable_password()`.** Never flag one
  `must_change_password`: the gate asks for the CURRENT password and
  `check_password()` is False for an unusable one, so it locks them out with no
  way back. `reactivate` guards this with `has_usable_password()`.
- **An edit never changes a status** (4 Oct 2026, `UserWriteSerializer`): a
  different one is a 400 naming the right door, the same one is accepted
  because the edit form resends it. The only status doors are archive and
  reactivate (and finishing set-up); archive locks the row and re-checks its
  status, so two answers racing cannot both win, and it may deactivate a
  leftover PENDING row. Emails are stored lowercase and are unique
  case-insensitively (also against another row's username); `username` is
  never writable and always equals the email. A Google sign-in clears `must_change_password` only when the account
  has no usable password; the reactivate dialog reads `has_password`, not
  `google_linked`.

## The assistant app

Restored 26 Aug 2026 — pre-session briefs, document summaries, remark polish, a
census narrative, usage metrics. On by default; one administrator switch in
Settings, no per-feature flags.

- **Never rename `assistant` to `ai`.** A previous `ai` app was deleted but its
  rows are still in `django_migrations`. Create an app called `ai` again and
  Django sees `ai.0001_initial` already applied, skips it, reports success, and
  the tables are simply never created.
- **Prompts are assembled static-prefix-first.** A fixed instruction block, a
  module constant identical on every call, then the dynamic facts — never the
  other order. That keeps Ollama's prefix cache warm: ~0.37s cached versus
  17-20s cold. A stable prefix is worth roughly 17 seconds a call.
- **No per-request model options.** `generate()` sends `model`, `prompt`,
  `stream` and `system` only. Each distinct option set makes Ollama evict and
  reload the model; an explicit `num_ctx` measured 6x slower end to end.
- **`qwen3.5:2b` does not load on this machine** — it fails allocating a ~2 GB
  buffer. `qwen2.5:3b-instruct` is what everything was built and measured
  against, and it is the default in `AssistantSetting`.
- **Set `OLLAMA_HOST=127.0.0.1`.** It binds `0.0.0.0` by default, which puts an
  unauthenticated model server on the local network. Also
  `OLLAMA_KEEP_ALIVE=-1` (avoids a ~12-16s cold load, costs 1.9 GB resident) and
  `OLLAMA_NUM_PARALLEL=1`. **`start-ollama.bat` sets all of these and
  `run-local.bat` calls it**, so the local copy starts the model server itself.
  The trap is the Ollama tray app: it starts its own server at login, bound to
  every interface, and the script can then only stand aside and warn. The four
  variables are asserted in a test, because losing the first one is silent.
- **The notes are Taglish, and that breaks things.** Measured: remark polish
  drifts into Tagalog on 67% of Taglish inputs and 0% of English ones, so a
  drifted draft is now rejected rather than shown. Briefs are far better —
  0/60 invented names, 3% drift, median 11.6s. One brief in the wild did invent
  a child's name, so this is not theoretical.
- **`manage.py ai_eval` measures all of that**; `manage.py ai_check` says
  whether the runtime is reachable. Neither runs in the test suite — both need
  a live Ollama. Never claim the output is fine without running `ai_eval`.
  `ai_eval` sends real notes and reports to the model and writes no
  `AssistantJob`, so its reads are not in the access log below.
- **A brief opens with facts from plain queries** (4 Oct 2026,
  `assistant/brief_facts.py`, `GET /api/assistant/brief/child/<id>/facts/`,
  shown by `components/BriefFacts.jsx` above the prose): next session and
  purpose, days since the last completed one, open problems, the active plan's
  objectives, the COUNT of unreviewed self-report answers (never their words),
  and the child's care gaps by the viewer's role. Not gated, not throttled, no
  model, so they show when the assistant is off, hosted or slow. The prompt is
  unchanged; feeding these facts INTO it is next step 5 and needs `ai_eval`.
  The modal keys every reply to the child it was opened for: a page that stays
  mounted across children once showed one child's facts on another's page.
- **The written brief is the psychologist's only** (owner, 8 Oct 2026).
  `PreSessionBriefView`, `LatestBriefView` and prefetch answer 403 to Staff, the
  RACC Officer and the ISA BEFORE `gate()`, so nothing reaches the model and no job is written.
  Its instructions say "for a licensed psychologist" and it is built from
  remarks, which a SW or the Officer cannot write - for them it was always empty. The ISA is
  the agency's IT support and has no case reason to have the model read a
  child's notes. **All three get the "Case brief"**: the same facts endpoint with
  `kind: "case"` and rows made for a SW - the case referral and its CONFIRMED
  summary, the psychologist (assigned / asked n days ago / declined and why /
  none), consent, custodian texts (`custodian.status_of`, never the name or
  number), the newest survey; every care gap a row already says is
  dropped, for both role lists (the ISA's consent gap is `consent_missing`
  from `compute_alerts`, a SW's `no_signed_consent`; a guard test fails on a
  gap type nobody has decided). `/assistant/capabilities/` says `brief: "clinical" | "case"`.
- **No AI-written case brief for social workers** (owner, 12 Oct 2026). It was
  built (job type `case_brief`) and measured on the owner's PC with
  `ai_eval --feature case_brief`: 2/30 drafts invented dates, and drafts the
  checker passed invented RELATIONSHIPS a SW could act on ("next home visit by
  the social worker" for a psychologist session, "pending survey results", a
  real date pinned to the wrong event). The endpoints and the screen are
  gone; the prompt builder and the eval feature stay so it can be measured
  again (e.g. once referral summaries are confirmed). Do not bring it back
  without a passing eval AND reading the samples.
- **Instead, "What to do next" by rules** (`brief_facts.next_steps`, for whoever
  works the record as its social worker: its own SW, or the RACC Officer on
  any active record, `works_record`): file the referral, ask a psychologist / chase one
  silent 7+ days / ask another after a decline, consent, book, custodian
  texts, an unanswered survey, survey answers to read - each
  with a link to where it is done, firing at the same moment as its Dashboard
  gap (thresholds imported from `care_gaps`, pinned to the second). The SW's
  leftover care gaps drop what a step says (`_NEXT_STEP_GAPS`, guard test), but only a gap whose step FIRED that time (19 Dec 2026: with no psychologist or referral the book step is silent, so the booking gap stays, as on the Dashboard).
  No model, so nothing can be invented; works on the demo too.
- **Every model text a SW can still get is checked first**
  (`assistant/guards.py checked_draft`, built on `evaluation.py`): the census
  narrative (names, dates, numbers vs the figures) and a case-referral summary
  (names vs the text the model saw) answer 422 "The assistant's draft
  mentioned something that is not in the source…" and store nothing; a
  self-report flag's model reason that fails becomes "flagged by the local
  model" (the flag is kept). Known limits: numbers are compared as a set, a
  name opening a sentence is not seen, and invented relationships are not
  caught at all - which is why the model text a SW can reach is kept small.
- **`STAFF_DRAFTING` decides, for every `AssistantJob` type, what a Staff
  account gets**: refused (brief, case_brief, remark_polish), guarded
  (doc_intelligence, census_narrative, self_report) or tool_only (chat).
  `test_staff_drafting.py` fails on a job type nobody has decided, and
  exercises each as a Staff account against a model that invents a name, a
  date and a number. **The RACC Officer is treated exactly as Staff**
  (no assistant door names Staff alone: the refused ones are gated on
  `WRITES_CLINICAL`, the psychologist-only check or `is_admin_or_assignee`,
  and `checked_draft` runs for every role): `EveryEntryHoldsForAnOfficerTest` runs every entry as an
  Officer on a child another worker holds. Building it found two claims the code did not keep:
  remark Polish answered ANY signed-in account (now Psychologist and ISA
  only), and a self-report flag showed the model's own words unchecked.
- **Record polish is a second door, and guarded** (29 Oct 2026, owner's
  request). `POST /api/assistant/polish-record/` (`RecordPolishView`, job type
  `record_polish`) puts "Polish writing" on Referral Reason, Medical Notes and
  Recommendation in the record form and on the closing summary when
  terminating (`components/PolishWriting.jsx`). Social workers, the RACC Officer,
  the ISA and psychologists may use it; remark polish keeps its own rule. Same prompt as
  remark polish, same Tagalog-drift refusal, then `checked_draft` for names,
  dates AND numbers against the typed text, for every role. **It runs on the
  hosted model where one is configured** (owner, 29 Oct 2026, "Allow on demo
  only"; `run_job(allow_hosted=True)`): the model gets only the typed text,
  never the record, and the live deployment configures none. So the button is
  no longer gated on `drafting`. `save` and `terminate` in `Children.jsx` resolve true
  only on a real save, so a failed one keeps "Revert to my text". Not measured
  with a live model: `ai_eval` has no feature for it.
- **The checker no longer counts a "Part 2" / "Step 1" heading as an invented
  number** (`evaluation.py`); "Part 2 sessions" still counts.
- **The ISA can see who had the model read a child**: the Assistant log tab
  on the child's page, administrators only (`ChildAccessLogView`). Briefs,
  report and referral summaries, the self-report check; who, when, what kind,
  status, never the text. `AssistantJob.child` (assistant 0006, nullable,
  backfilled from `input_ref`) says whose record it was, because a summary's
  `input_ref` names a document and documents are hard-deleted. **A new feature
  that sends a child's record to the model must pass `run_job(..., child=)`**,
  or its reads silently stay out of the log; nothing checks this
  automatically. A check refused before anything was sent (hosted, or the
  assistant switched off) is not attributed: a read that never happened is
  not a read.
- **A brief belongs to whoever drafted it** (27 Sep 2026). It is written from
  what its requester may see, so `LatestBriefView` and prefetch look up
  today's brief by user AND child. Keyed by child alone it handed an ISA's
  full-history brief to a psychologist whose screen hides that history. Where
  history is hidden, a brief older than the child's `updated_at` is drafted
  again (`_current_brief`): it may predate the ISA hiding it.
- **Summarising and confirming are writes to the document**, checked by
  `_document_to_summarise`: reports by `is_admin_or_assignee`, referrals by
  `writes_case_referrals` (`KEEPS_RECORDS`: the ISA, the RACC Officer and social
  workers) — the documents' own viewset rules — plus the
  carry-history check. Checked as reads, a social worker could replace a
  psychologist's confirmed summary for good. The buttons are hidden to match,
  and the serializers return an UNCONFIRMED draft only to those same writers.
- **`get_ai_client()` refuses a hosted model unless the caller passes
  `allow_hosted=True`.** Only the chatbot, the two administrator probes,
  `ai_check`, `ai_eval` and `RecordPolishView` (via `run_job`'s `allow_hosted`
  keyword, default False) do. Everything else drafts from case records and
  answers 503 on a hosted deployment. There `/api/assistant/capabilities/`
  says `drafting: false` (`services.drafting_available()`, the same
  condition), and the screens hide Polish, both AI summary buttons and the
  census narrative card (`useAssistant().drafting`). The brief button stays and
  shows its facts with one line saying a written brief is not available. The
  flag fails open until the answer arrives; the server stays the authority.
  Audit and next steps:
  `docs/superpowers/specs/2026-09-27-assistant-role-access-design.md`.

## The chatbot

Built 26 Aug 2026. A docked panel on every protected screen, backed by
`POST /api/assistant/ask/`. Design in
`docs/superpowers/specs/2026-08-26-assistant-chatbot-design.md`.

- **The model's only output is a tool name and its arguments.** It never sees a
  result. The server runs the queryset and returns plain data, which the panel
  renders. That is why a child's name cannot be invented on the way out, and
  why a turn costs ~2s rather than ~20s.
- **Scope never comes from the model.** No tool declares a "which children"
  parameter; `_visible_children(request)` answers that from `request.user`,
  using the same rule as the clinical viewsets. An invented argument is
  discarded by the validator before it can reach a queryset.
- **Stateless — no conversation history.** History would sit after the cached
  prefix and be re-prefilled at CPU speed every turn.
- **Children's names never reach the chat model** (20 Oct 2026,
  `assistant/redact.py`). A question is masked before it is sent - full names,
  first+last and last names of the children in the asker's OWN
  `visible_children` become `CHILD` / `CHILD 1`, phones `PHONE`, emails
  `EMAIL` - and the server puts the name back into the tool's arguments. Only
  the asker's own children are known, so another SW's child is never
  recognised (and the model never learns it is a child). A first name alone is
  not masked, and a last name alone only from four letters ("Ang" is Tagalog).
  The stored question and tool call are the masked ones. CHAT_SYSTEM's
  examples are in the token form; that change needs the owner's
  `ai_eval --feature chat`.
- **A reply the runtime drops is read from its tokens** (`recover_tool_call`
  in `services.py`): the local model writes `"arguments": []`, Ollama's parser
  rejects the whole call, and the user was told "I can't answer". `choose_tool`
  asks for `logprobs` (top level, so nothing reloads) and reads the call from
  them only when `tool_calls` is empty. Arguments that are not an object are
  `{}` in both clients.
- **A name that only partly matches is offered, never answered about**. A
  stranger's "Kim Ulep" used to show the asker's Genoveva Ulep: the masker now
  keeps the typed words around a name (`Masker._typed_name` before it,
  `_words_after` behind it: "Kim Ulep", "Ulep Kim", "Ana Reyes Cruz", "Jr.";
  a typed middle name the record contradicts too), and
  `get_child_summary` answers `near: true` ("No child of yours is named ...
  Did you mean") when the record lacks a word of the name asked for, even for
  one child.
- **The words typed settle what the model left out or misread**
  (`tools.correct_from_words`, after `validate`, before the guards, in the
  view and `ai_eval`): the period, "by/per/kada" breakdown and measure said
  outright, and a few re-routes (every tool is read-only and scoped by
  `request.user`), among them: one child named, nothing picked and the wording
  asks about somebody ("how is", "kumusta", "tell me about"; never a request
  to change something, a how-to or `general_knowledge`) is about that child, a
  plain breakdown only the children have is not closures, and a missing
  follow-up is a care gap. A re-route that could take a right call away is
  kept to a list of plain words. "Today" never narrows flags the asker still
  has to read. Literal words only; a question that needs
  guessing gets no rule, and a range, a negation or a longer phrase ("the day
  after tomorrow", "not closed", "bukas pang slot", "as of today") keeps what
  the model sent. Measured by replaying recorded replies of the local 3B; the
  hosted model was not measured. `CHAT_SYSTEM` and the tool payload are
  unchanged.
  **Round two** (25 Dec 2026): the rules read shorthand spelled out (`_plain`:
  tmrw, nxt wk, w/o; the model is still sent what was typed); a question about
  the weather or a bus is declined, one that only mentions it is not; the
  change-request guard reads past "pls", "can you", "paki"; an unlisted `by` or
  `status` is dropped, not refused. **A new rule is attacked before it is
  kept**: two reviews found about 60 right answers the first drafts broke. On
  questions nobody had tuned to, wrong replies went 20 -> 16 of 160, then 8 ->
  5 of 60: about nine in ten right, and each round buys less.
- **What counts as another name** (same day): "K. Ulep", "Baby Ulep", "about
  kay ulep", "kim genoveva ulep" and a whole middle name the record does not
  hold are offered, not answered. A middle initial with none recorded still
  answers. An opening word missing from `_NOT_A_NAME` ("hanap genoveva ulep")
  costs a "Did you mean", so new verbs go there.
- **Round three** (25 Dec 2026): "naka-book sa akin" is the diary, cases
  "falling behind" are care gaps whatever figure the model guesses (it guesses
  a different one each run), "catch me up" is the child only where the words are
  attached to the child or the rest says you are meeting them, and "kumusta kim
  genoveva ulep" is a "Did you mean". A pattern that says when a rule acts beat
  a list of exceptions, which two reviews kept adding to. `_FOND` (redact.py)
  holds pet words read only after kumusta / how is / who is: in `_NOT_A_NAME`
  they opened Ana Reyes's record for "Tito Reyes".
- **English and Tagalog only** (owner, 25 Dec 2026): the assistant's wording rules,
  tests and measuring cover those two, mixed included. Ilocano is set aside
  for now: no new Ilocano work. The Ilocano distress words already in the
  self-report check stay, because children write them.
- **The model runtime stays on this machine**: `ollama_url` must be loopback
  unless `ASSISTANT_ALLOW_REMOTE_RUNTIME=true`, checked by the Settings API,
  the Django admin AND `get_ai_client()`, so an address saved any other way is
  never used. Every change of address or model is a security ActivityLog entry
  (hosts only).
- **Assistant text is kept only as long as it is used**
  (`assistant/retention.py`, run at most hourly per process from `run_job` and
  the chat path, or `manage.py prune_assistant_text [--dry-run]`): chat text 30
  days; brief and polish output 2 days; a summary once confirmed, after 30 days
  or when its document goes; a self-report reason 30 days. Rows and their
  metadata stay - the access log and metrics read them - and a non-chat
  `input_ref` is never blanked. The admin view of `AssistantJob` is read-only
  and shows no text. The ISA's unanswered-questions list shows the masked
  question and names a role only when 3+ active users hold it.
- **A starter question or chip never goes through the model** (20 Oct
  2026). `/assistant/capabilities/` gives each example as `{label, tool,
  args}` and the panel runs it through `/assistant/followup/`, so it works with
  the model stopped and sends nothing outside. A schema entry marked
  `internal` (`child_id` on `get_child_summary` and `list_care_gaps`) is left
  out of what the model sees and dropped from a typed question; only
  `validate(..., allow_internal=True)` on the follow-up path takes it, and it
  is looked up in `visible_children`, so another SW's child is "none". "Ask
  about this child" sends only the id: the name never leaves the system.
- **"Tell me about CHILD" answers with the brief facts** (`brief_facts`, the
  same scope and carry-history; next steps only for whoever works the record: its own SW or the RACC Officer), and
  `list_care_gaps` answers "what do I need to do" grouped by child, 15 shown
  with totals. That description change and four CHAT_CASES (`todo en`, `todo
  left en`, `todo tl`, `consent tl`) await the owner's `ai_eval --feature
  chat`; "Sino ang walang consent?" has the shape that once pulled questions
  into `list_unassigned_children`.
  **Measured on the owner's PC, 20 Oct 2026** (47 cases x 2, local 3B,
  median 4.2 s): the three to-do cases and both `CHILD` cases 2/2 clean, so
  the masking and the to-do wording hold. `consent tl` 0/2 (unassigned, then
  concern search) - the words now settle it (below); the three guards
  themselves still only DECLINE. `stats pending tl` went to
  `list_care_gaps` 1/2 - possibly the new wording; watch it on the next run.
  "What did I do last week?" (`get_statistics`) and "Caseload per
  psychologist?" (`count_people`) failed 2/2 before this work too. A runner
  that cannot reach Ollama mid-run dies with a traceback: leave
  `start-ollama.bat`'s window open, and check the run says 47 cases.
- **"any" on an optional enum is "not given"** (`_means_no_restriction` in
  `tools.py`): the model sent `period: "any"` to `get_statistics` and the call
  was refused. Only for an argument that is optional, has an enum, and does
  not list the word itself, and only after the aliases have had their turn -
  `status: "any"` and `role: "any"` -> `anyone` are unchanged, and a required
  `when` still refuses it.
- **The RACC Officer is answered over every record, with no prompt change**
  (26 Nov 2026; the "stage" wording left every role's "what you can ask" on
  2 Dec): its "what you can ask" sentence and four starters are
  server-side tables in `assistant/tools.py` (`_CAN_ASK`, `_EXAMPLES`), every
  starter label a question already in `CHAT_CASES`, and a starter never
  reaches the model. `list_my_appointments` gives it the agency's sessions
  with names, `list_care_gaps` the SW's rules over every record, and
  `count_people` counts Officers only within "anyone"; an "officer" choice
  would change the tool array and need the owner's `ai_eval` run.
  `CHAT_SYSTEM` still says the user is "a psychologist, a staff member or an
  administrator", on purpose. `manage.py ai_eval` prints a `Caller: Officer` line ending `none — NOT MEASURED`
  for a role it has no account for.
- **The panel is a dialog** (`components/AssistantPanel.jsx`): one toggle with
  `aria-expanded`, Esc returns focus to whatever opened it, modal below 640px,
  a polite log, the input readOnly (not disabled) while answering. The header
  has a status line only when something is wrong; a 503 carries a fixed
  `reason` (`switched_off`, `runtime_unreachable`, `hosted_not_allowed`) that
  the panel says in words. Doors: the header button (1024px+), Ctrl+/ (not
  while another modal is up), the launcher, "Ask about this child", and the
  header search's "Ask the assistant" row, which sends only when chosen.
- **It opens simple** (owner, 1 Jan 2027: "too much details when I open it"):
  the orb, a greeting, ONE blue button, two questions, the box. About 25 words,
  where it was 98 to 119. The list is behind the button, the rest behind More.
  Keep it so: a new thing goes in the list, More or an answer, not the opening.
  Design: `docs/superpowers/specs/2027-01-01-assistant-group-one-design.md`.
- **One number** (`utils/nowBoard.js`, pure): the button, the list's heading and
  the badge are `items.length`, and only what THIS person can finish is an item.
  A social worker's children waiting on the psychologist, sessions still ahead
  and the ISA's "Good to know" are listed, never counted. The Officer's
  follow-ups are one row. A failed or unfinished load shows no number: a failure
  must never read as "nothing waiting".
- **The ISA and the Officer read the Dashboard's own overview**
  (`context/DeskContext.jsx`, one copy, one request): `/admin/overview/` or
  `/casework/overview/`, asked on opening the Dashboard, every 5 minutes and
  after a save. `utils/deskHealth.js` judges a health row for the card and the
  list; only a row the ISA can fix counts, and the server says which clear by
  themselves (`waits`), never the sentence. Links used once on the Dashboard:
  `/?do=transfer`, `/?do=caseload` (`&from=`), `/?queue=<key>`, `/?section=health`.
- **"How do I...?" is a table, not the model** (`assistant/howto.py`, 24 topics
  by role). Matched before the model is asked, so the match is strict: an
  opening plus the topic's own action, never a looking word. A wrong match takes
  away an answer that works; `test_howto.py` holds the look-alikes that must
  still reach the model. Each quoted button is stored with the file that draws
  it and a test looks there: rename a button and that test fails. A request to
  change something is still refused, with the steps when they surely fit.
- **"Did you mean"** (`assistant/suggest.py`) offers up to three ready questions
  after a declined or unreadable turn, from a fixed list, so no typed word is in
  a button. "child" or "case" alone offers nothing: a sentence about a child
  being hurt must never be met with a count.
- **The line about the outside service stays in sight** under the box on a
  hosted deployment, with Details. Shorten it if needed, never hide it.
- **One child at a time** (`utils/childRun.js`, `RunCard.jsx`): a walk through
  the children with something this person can close. A task is ticked only when
  a SUCCESSFUL refresh no longer lists its gap, never on a click, and it says
  "No longer waiting", not who did it. `nacc-run` in sessionStorage holds ids
  and gap types, never a name, and `clearTokens` drops it. A new gap type needs
  a decision in `PSYCHOLOGISTS_TO_DO`: closable by a social worker or not.
- **A save refreshes the figures by itself**: `api/client.js` raises
  `nacc:write` after a successful write and `CensusContext` asks again 1.5 s
  later. A new endpoint that posts on a timer, or posts without saving, belongs
  in `NOT_A_SAVE` or every open screen refetches the Dashboard.
- **Kept beside the page** (the pin, from 1180px, off by default, remembered
  per user in localStorage): a real column in the shell row, not an overlay. It
  takes the right rail's place and `paneWidth` subtracts it, so a table fold
  keyed on `paneWidth` stays right and one keyed on the window does not.
- **A tap has its own allowance** (`assistant_lookup`, 120 an hour,
  `ASSISTANT_LOOKUP_RATE`) apart from typed questions (30): chips, filters and
  the record's chips run no model. An answer carries `args` and `filters`
  (`tools.filters`); every option offered must resolve, and a test runs each.
- **Who is free is the booking rule** (`free_windows` on `booking.Diary`): it
  counted capacity only, so the assistant offered psychologists on leave.
- **Full screen** (owner, 28 Dec 2026; from 640px, a phone's panel is full
  already): the same element fills the window, opaque in every glass strength,
  modal. Esc closes the suggestions, then full screen, then the panel; a link
  followed leaves full screen; it never reopens full.
- **Every route must render `ProtectedRoute` > `Shell` directly.** A component
  between them on one route makes React rebuild the shell there, and the
  conversation is lost on the next link (the homepage did this for a day).
- **`ai_eval` against a hosted model** runs only the fixed chat and
  self-report cases; the features that send real records are refused unless
  `--allow-hosted-records` AND DEBUG.
- **Concern search matches words, not the whole phrase.** The model says
  "school refusal"; this agency records "School attendance difficulty".
  Whole-phrase `icontains` returned **zero children for every real question**
  and its unit test passed anyway, because the fixture invented text that
  agreed with the assumption. Write fixtures from what the live database
  actually contains. When nothing matches, the tool returns the recorded
  vocabulary rather than an empty list.
- **Tagalog works.** 55/55 clean over 5 reps x 11 cases, median 2.4s, both
  registers landing on identical answers. `ai_eval --feature chat` reproduces
  it, and scores whether the answer was *empty* as well as whether the routing
  was right — the unmeasured half is the half that broke. It also scores the
  ARGUMENTS, and it scores the tool AFTER the guards run: `kahapon` routed to
  the right tool, asked for the wrong day, and passed; and a guard doing its
  job read as a 3/3 failure.
- **Ten tools as of 30 Aug 2026**, and the count is asserted in a test so an
  eleventh cannot be added on a hunch. Every addition since the sixth came with
  its own `ai_eval` run.
- **A tool description is routing logic, not documentation.** Four separate
  bugs, all the same root cause. An example is copied VERBATIM into arguments:
  `'trouble sleeping'` matched nothing because the record says "Sleep
  disturbance", and `'withdrawn'` matched nothing because it says "Withdrawal".
  A Tagalog example ATTRACTS by shape: `'sino ang walang psychologist'` pulled
  every "sino ang mga bata na…" question into the wrong tool 3/3. A "do NOT use
  for anxiety, emotions" clause measured WORSE, because the router reads the
  keywords and drops the negation. And a description that under-claims loses
  the question: appointments never said it answered about the past, so "what
  did I do last week?" went elsewhere. A test now reads the examples out of the
  description and fails if any matches nothing in the live vocabulary.
- **Descriptions interact globally.** Changing only the appointments
  description flipped an unrelated Tagalog case from 3/3 right to 3/3 wrong.
  The tool array is one prompt; nothing in it is tuned in isolation, so batches
  stay small and each earns its own eval run.
- **The tool ceiling is the model's, not the design's.** At ten tools the local
  `qwen2.5:3b` scores 3/87 wrong tool and 3/87 wrong argument, and four rounds
  of description tuning could not hold it. `@cf/meta/llama-4-scout` scores
  **0/87 on everything at median 565ms**, against 4465ms local. The demo runs
  hosted and a developer's machine runs the 3B, so the two now disagree on the
  same questions — when someone reports a bad answer, ask which model answered.
  `manage.py ai_check` says, and says HOSTED or local.
- **One generation at a time, process-wide.** A question asked while a brief is
  generating waits for it: measured 1.7s idle, ~19s under that contention.
  Deliberate — concurrent runs on four cores are slower, not parallel.

## Self-report concerns

Built 27 Aug 2026. Flags distress in a child's own words. Design in
`docs/superpowers/specs/2026-08-27-self-report-concerns-design.md`.

- **The children write Ilocano, not only Taglish.** The agency is RACCO 1 and
  the self-reports include `mabutbuteng` (scared) and `adda … problema` (there
  is a problem). A Tagalog-only list passes both.
  `self_report_detection.LEXICON_REVIEWED["ilo"]` is **False** — the Ilocano
  entries have not been read by a speaker. That gates launch, not building.
- **Detection reads the (question, answer) pair, never the answer alone.** 62 of
  122 reports answer "Who do you talk to when you are sad?" with "Nobody" or
  "Ako lang" — the largest signal in the data, invisible to anything reading
  answers on their own.
- **The lexicon is the floor; the model can only add.** Measured
  `ai_eval --feature self_report`: the model **missed 28%** (10/36), including
  the Ilocano disclosure 3 times out of 3 and "Lagi akong umiiyak sa gabi"
  once. The lexicon caught every string the model missed. Never make the model
  the primary detector.
- **No recall figure exists and none may be quoted from demo data** — 366
  answers are only 17 distinct strings, so any number measures the seeder.
- **Self-reports are exempt from the carry-history control.** The child's own
  words are not a colleague's prior opinions. Case notes are unaffected: they
  still follow `assignee_sees_history`, which defaults to True and filters at
  read time rather than deleting anything.
- **That filter is `accounts.scoping.hide_earlier_history`**, applied after
  `scope_to_visible` by every reader of the six opinion records (remarks,
  reports, interviews, treatment plans, result entries, pre-assessments): the
  record endpoints, the child's page and Monitoring. Until 27 Sep 2026 only the
  child's page applied it, so `/api/remarks/?child=` served the notes it hid,
  and the next psychologist could even edit them. The record base class hides
  by default; problems and consents opt out, as the page always had them.
  What is worked out FROM pre-assessments (status, instruments used,
  Monitoring's count and last activity) reads the prefetch, so every screen
  that shows it prefetches through `visible_pre_assessments`; care-gap alerts
  deliberately do not. `clinical/tests/test_carry_history.py`.
- `manage.py scan_self_reports` backfills and is idempotent; re-run it after
  adding a phrase.

## Reports

Built 23 Sep 2026. Psychologists upload their own report files, each in their
own format; there are no report templates in the system yet, on purpose -
none of the real ones has been seen.

- **A case referral is a file, typed details, or both** (owner, 21 Dec 2026).
  `CaseReferral.file` is nullable; `referrer_name` (1-150, no U+FFFD), `referrer_role`
  (stored `SW` / `Psychologist` / `SWO` / `Guardian`), `referred_on` (not future in
  `TIME_ZONE`, not before the birth date) and `referrer_office` (150) are new
  (clinical 0017, additive). The server's rule (`CaseReferralSerializer.validate`): a
  file OR name AND role; any typed detail makes name and role both required; neither
  is `{"file": ["Attach the case referral file or type who referred the child."]}`.
  The serializer adds `kind` (`file` when a file exists, else `typed`) and
  `referrer_role_label`. A typed-only row has no file, text or summary: download is
  404 "This referral has no file.", summarise is 400 and asks no model, remove-duplicate
  deletes it along, the seeder files one for every 7th child through the same
  serializer (`demo_referrals.install_referrals(typed_every=7)`). Details are set at
  filing and never edited (replace = file a new one, delete the old).
- **One upload form, two doors.** A report is filed from Results & Reports or
  from the child's own record (Results & reports tab; a referral from
  Casework), both through `components/UploadDrawer.jsx`. The check before
  filing lives in that component, so it cannot be on one screen and missing
  from the other - keep it that way rather than copying the form.
  **A case referral has two modes** (21 Dec 2026): `UploadDrawer kind="case_referral"`
  opens with "Upload the file" / "Type the details" (a `Segmented` choice), so every door
  (record window, child page, Results & Reports `?upload=1`, header search) gets both
  from the one component; `replacing` swaps a referral out. Report mode is unchanged.

- **A typed case referral downloads as a form** (owner, 21 Dec 2026).
  `GET /api/case-referrals/<id>/document/?format=docx|pdf` (default pdf; any
  other value is 400 `{"format": ["Choose docx or pdf."]}`; a file-only referral
  is 404 "This referral has no typed details to put in a form.") answers an
  attachment named "Case referral C-0042.docx/.pdf" (case number only, never the
  child's name), `Cache-Control: no-store`. Same queryset as `download`, so
  whoever can see the referral gets the form (SW own child, Officer, ISA, the
  assigned psychologist; others 404, anonymous 401). One page: the agency's name,
  address and contact (`AgencyProfile`, a blank one prints a line to complete),
  "Case Referral", the child (case number, name, date of birth, case type), Referral
  Source, who referred (name, role, office, date), Referral Reason, "Entered by ...
  on <date>" (named by `entered_name`, never the username, which is the address; a nameless uploader reads "Entered on <date>") and two signature lines. `clinical/referral_document.py`: `collect()`
  gathers the fields once, `render_docx` (standard library only, hand-written
  WordprocessingML, read back by `extract_docx_text`) and `render_pdf` (PyMuPDF
  `insert_htmlbox`, A4, all text escaped TWICE for ampersands, because it decodes entities
  again and "&amp;" typed by someone must print as typed) only lay them out. Nothing is stored, no
  assistant job, no email. The action opts out of DRF's `?format=` renderer
  suffix (`_TakeFirstRenderer`), or an unknown suffix would 404 before the view.
  The two buttons (`ReferralDocumentButtons`, `utils/referralDocument.js`) sit on
  any card with typed details (`referrer_name`, so a file plus details too) in `CaseReferralList`, so every screen has them, and in the Add
  Record end dialog from the referral POST's own answer. The browser cannot read
  Content-Disposition across origins, so it builds the same name itself.
  `clinical/tests/test_referral_document.py`.
- **A record stays with the child it was filed for** - the owner's decision,
  24 Sep 2026. An update that changes `child` is refused for everyone,
  administrators included (`_ChildScopedClinicalViewSet.perform_update`, all
  eight clinical record types; naming the same child again is fine). Before
  that, one PATCH could put a psychologist's report on a child who was not
  theirs. No screen ever sent a change of child; a record filed for the wrong
  child is filed again for the right one. A report's file cannot be replaced
  by an update either. Case referrals follow the same two rules through their
  own viewset (`_refuse_a_move` is shared) - a moved referral would unlock one
  child's calendar and lock another's. The screens replace a referral by
  filing a new one and deleting the old.
- **Word files are read now, not only PDFs** (`clinical/services.py`, standard
  library only). `.doc` (Word 97-2003) still cannot be; the screen says so.
  Reports uploaded before this are read the first time something needs their
  text (`ensure_text`), because the hosted copies have no shell for a
  backfill; `manage.py check_reports` does it locally.
- **Headings are found from the file itself** and marked `## `, the agency
  form convention. Measured against the two real Word forms in
  `docs/agency-forms/`: neither uses a heading style or bold - one marks
  headings in capitals, the other as plain Roman-numbered lines - so all four
  signals count. Arabic numbering does not: that is a recommendation list.
- **The check before filing is deterministic** (`clinical/report_check.py`):
  another child's full name, another case number, an age, birthday or sex that
  is not this child's. It never blocks. It compares against the children the
  **uploader can see** - comparing against every child would tell a
  psychologist whether the agency holds a record for a name. The same goes
  for whoever reads the report later: a psychologist a child is reassigned to
  is not shown a finding naming a child who is not theirs, and with no reader
  known those findings are left out. Tests hold both.
- **Summaries are fitted** (`prompts.fit_document`): the whole text used to go
  to a model whose window is a few thousand tokens. 8,000 characters is
  arithmetic, not a measurement - `ai_eval --feature summary` measures it,
  fitted against whole, on the machine that runs the model.
- **Reports are read on screen too** (24 Sep 2026, staff asked): a PDF in a
  frame, and a Word file as its text, headings kept, through
  `/report-files/<id>/text/`. Same object and queryset as the download, so it
  shows nobody anything the Download button would not.
- **A PDF frame must NOT be sandboxed** (`components/PdfFrame.jsx`, shared with
  the consent-scan preview). Chrome refuses a PDF in a sandboxed frame outright
  - its viewer is a plugin and no sandbox flag allows one - and shows a grey
  broken-file icon. The consent preview did exactly that from 2 Sep to 24 Sep,
  unnoticed, because headless checks never looked at the frame. The lock is
  the blob's type instead: `utils/pdf.js` types every framed blob as
  `application/pdf` itself, so it reaches the PDF viewer and never renders as
  a page. Measured: an HTML file uploaded as `.pdf` shows "failed to load" and
  runs nothing. Check a frame in headful Chromium (`xvfb-run`), not headless.
- **Print on a child's record prints a psychological report**
  (`components/PsychReportPrint.jsx`), not the screen: identifying
  information, reason for referral, background, procedures, observations,
  results, summary, recommendations, signature block. It is a STANDARD layout
  until the agency's template is seen, filled only from what the reader could
  already see; remarks and self-report flags are left out, and anything not
  recorded prints as lines to complete by hand. index.css hides every
  `<header>` when printing, which is why it uses none.
- **Demo reports come in three layouts** (`clinical/demo_reports.py`), turned
  over within each psychologist's children - turned over across the list they
  fell in step with the seeder's round-robin and each psychologist saw one.
  Exactly one carries another child's name, for the check to find.

## Removed: the case study (SCSR)

Removed on 17 Nov 2026 at the owner's request: the `case_study` app, its
`/api/case-studies/` routes, the Case study tab on the child's page, the SCSR
print (`ScsrPrint`), `config/scsr.js` and the brief's two case-study next
steps.

- **The teardown is `children/0035_drop_case_study`**, not a migration in the
  departing app, for the reason given under "Removed: the adoption tracker":
  it drops `tbl_case_study_final`, `tbl_case_study_section` and
  `tbl_case_study` (IF EXISTS) and deletes the `case_study` rows from
  `django_migrations`, so the name is free again. Irreversible. Nothing was
  dumped by this session, because no session can reach the owner's database:
  back up first with `manage.py dumpdata case_study` BEFORE pulling, since the
  command needs the app that is now gone.
- **Kept on purpose**: the record form's fields that were modelled on SCSR
  Part I (alias, health condition, whereabouts, legal status date and the
  rest; see "The record form"), which are intake, not the case study; and
  the `finalized`/`reopened` activity actions with their old lines, which are
  history. Those lines now open the child's page.
- **Its two readers went with it** (owner, same day): the PRC license on My
  Profile (`UserProfile.license_number`, `license_valid_until`) and the Head
  of Office on Settings (`AgencyProfile.head_of_office_name`, `_title`),
  dropped by an accounts migration. The rest of AgencyProfile stays - the
  calendar invite carries its office address - and so does UserProfile,
  which holds the social links.
- `import_demo_data` drops any `case_study.*` rows from an older fixture
  before loading it.
- **Print still needs the print fix** (found 8 Oct 2026). The app shell is a
  fixed 100vh with hidden overflow, and on paper that clipped everything
  after page one. index.css lets `#root`, `.racco-shell` and
  `.racco-shell-row` go to auto height in print. Check a printed page COUNT,
  not just the first page.

## The record form (Add Record)

Rebuilt 24 Sep 2026 at the owner's request: Identity and Case merged into one
"Child's Profile" step with the Category first, a street address, the whole
middle name, a date found, and every question that applies made mandatory.

- **Step 3 is "Case Referral"** (owner, 21 Dec 2026; was "Recommendation"): Referral
  Source, the case referral (file and/or typed details) and Referral Reason. Medical
  Notes and Recommendation left the form; their columns and API fields stay, the form
  never sends them (an edit cannot wipe an old value), and a record that holds them
  shows them read-only under "From the old form".
  **The screens** (21 Dec 2026): step 3 holds the attach button (moved from
  Assignment) and "Or type who referred the child" (`TypedReferralFields`, state
  `refer_name/_role/_on/_office`, kept in the draft, never sent with the child):
  once any is typed, name and role are in `needed`, so Save is held like any other
  blank; the date is checked against today and the birth date. `Children.jsx save()`
  files the referral after the child exists (multipart: file and/or typed) and the
  end dialog says "The case referral was not saved" when either fails. On an edit
  step 3 lists the existing referrals (`CaseReferralList`) and a new one filed there
  is added, not swapped. `medical_notes` and `recommendation` are deleted from the
  payload; the record window and the child's page show them in a "From the old form"
  group under "Show all details", and the printed report still prints them.
  **`components/CaseReferralList.jsx` is the one list** (record window, child page
  Casework, Results & Reports, edit step 3): the newest referral in full (a file link,
  or a card "Maria Santos · SW (Social Worker) · MSWDO Agoo · Referred Dec 21, 2026"),
  older ones under a closed "Earlier referrals (N)" with no Replace. Replace opens
  `UploadDrawer` with `replacing=<row>`: the new one is filed (file or typed), then
  the old one deleted. `config/referral.js` holds roles, labels and the typed checks.
- **The rules live in `children/intake.py`**, the browser's copy in
  `config/caseData.js`, and `children/tests/test_intake.py` pins the two
  together. Change one and not the other and that test fails, which is the
  point: a form that lets something through the server refuses is a dead end.
- **One date, never both.** A Regular adoption, Residential Care and
  Independent Living record the Date of Admission; every other adoption type,
  Foster Care, Kinship Care and Family Tracing record the Date of Placement to
  Custodian. An adoption shows neither until its type is picked. The save
  sends the date no longer asked as `null` - Records used to leave an empty
  date OUT of the request, which kept the old value on the record.
- **Changing the case type hides answers; it never deletes them** (29 Sep
  2026). Switching back brings them back. What the final case type does not
  ask is sent blank where the case changed (`caseData.js caseChanged`: the
  case type, or the type of adoption where one is asked), and exactly as the
  record held it where it did not (`unaskedAnswers`) - so a detour through
  another case type changes nothing, and an older record's hidden values go
  back as they came. The form's own checks judge what is sent, as the server
  does. Deleting on the spot lost the
  custodian, their confirmed number and consent, and the date to one slip of
  the dropdown, and made clearing the Case Type to re-pair the Category cost
  what clearing the Category did not.
- **Every new record ends with one end dialog** (owner, 20 Dec 2026,
  `Children.jsx save()`, create only; edits keep theirs): "Record saved - <case
  ref>", the child's name and that it is in the SW's Records (for the ISA with no
  SW: assign one from the record), then the request sent (with the preferred
  first session if given), the custodian consent text, a warning when the
  referral file failed to upload, and "Next steps": for whoever works the record
  (the record's own SW, or the RACC Officer: `worksRecord`) the `text` of each
  `next_steps` entry from `GET /api/assistant/brief/child/<id>/facts/`; for the ISA, or if the facts call
  fails or takes over ~3 s, a list built on screen from what the save knows
  (no referral filed, no psychologist asked, no social worker). Actions: Open
  the record, Add another record, Done. It replaces the "Record added" toast.
- **Category first means the pairing filters both ways**: a category narrows
  the case types and a case type narrows the categories. The server refuses a
  pair the lists do not offer, but only when one of the two is being set.
- **Mandatory on create; on an edit, an answer cannot be taken away.** A record
  from before the rule keeps its blanks through an unrelated edit (the form
  names them "Blank from before, saves as it is"), except that changing the
  case type or adoption type asks that type's questions again - those, and any
  answer being taken away, are "Needed before saving" and hold Save, by the
  server's own rule (`refusedIfBlank` mirrors `_require`; `DYNAMIC` is pinned
  in test_intake). The custodian is never asked of a psychologist, who cannot
  record one. The fullname-only create path the older tests use stays exempt.
- **The form checks what the server checks, as it is typed**: the age,
  dates not in the future or before the birth, the category pairing. A moved
  birth date is checked against the dates already recorded that the case
  shows - server and form alike - but not against a hidden older date nobody
  can edit. A server refusal stays beside its field only while that answer,
  and what it was checked against, is unchanged (`CHECKED_AGAINST`); one for a
  field that is not on screen is listed in the alert at the top.
- **Deliberately optional**: middle name (a foundling or a non-marital child
  may have none), legal status (none issued yet), landmark, date found. Asking
  for something that does not exist gets "N/A" typed into it.
- **`middle_initial` was renamed `middle_name`** (children 0020), not dropped:
  the initials already recorded are kept. The display name still uses an
  initial (`middle_initial_of`), and a value already written as one ("DC") is
  kept as written so no existing name changes shape on its next save.
- **Renamed values were migrated** (children 0021): Orphan -> Orphaned, N/A ->
  Unknown, and the demo seeder's misspelt "Stepparent" -> "Step-parent".
  **Retired values were not**: the seeder's "Domestic"/"Relative" stay on the
  records that hold them, shown as "(no longer offered)". (Birth status
  "Child", SIBRA and ICA Relative were retired the same way on 24 Sep and are
  offered again since 7 Oct - see the SCSR bullet below.) The serializer accepts them unchanged and refuses
  them as a new pick - the same change-only rule as the old categories. The
  record's own value stays in its list for the whole edit (`withRetired` is
  passed `form._record`'s), so a different pick can be taken back; it used to
  vanish with no way back but discarding the edit.
  `import_demo_data` upgrades an older fixture the same way before loading it.
- "Street Number" is the owner's wording; its hint allows a purok or sitio,
  because most addresses in the region have no street.
- **The Custodian is typed, not picked**: who the child lives with now, on the
  Present Environment step. It was "Previous Custodian" on Child's Profile
  until 29 Sep 2026 - see "The custodian and their texts" below. Still
  required where the case type asks it.
- **Educational Placement moved to Child's Profile and is required** there
  ("Not in school" is an answer); **Referral Source is a pick** from RACCO /
  LGU / CCA / RCF (children 0023), with typed text on older records kept by
  the same change-only rule. Current Whereabouts left the form on 24 Sep and
  came back on 7 Oct (below).
- **Part I of the Social Case Study Report is the model for the form**
  (owner, 7 Oct 2026; the blank NACC template is
  `docs/agency-forms/SCSR_Non-Relative_Regular_Placement.docx`). The SCSR is
  the adoption case report written after the PAPA or supervised trial
  custody; only its Part I (Identifying Information) is intake. Parts II-V
  (background, family, the prospective adoptive parents, placement,
  assessment) were built as the case study and removed on 17 Nov 2026 (see
  "Removed: the case study"); they are not form fields.
  - Birth status "Child" (offered again 7 Oct, retired again 15 Nov - see the
    Birth Status bullet below) and adoption types SIBRA and ICA Relative
    were offered again on 7 Oct, in the SCSR's order, with "Relative (Without 2-yr
    custody)" kept and "Orphaned" kept as written (owner's choice). Only a
    Regular adoption records the Date of Admission, so SIBRA and ICA
    Relative take the Date of Placement.
  - **Current Whereabouts** (`current_placement`) is back on Child's Profile,
    the record drawer and the child's page, and always asked.
  - **Health Condition** (Healthy / With special needs) is always asked;
    "Specify the special needs" is required only for special needs
    (`intake.required_fields(..., health_condition)`, mirrored in
    `requiredFields`), and the server blanks it for any other answer.
  - Both are new questions, so records from before keep their blanks through
    an unrelated edit, by the usual edit rule.
  - **Alias** is optional and shown only for the Foundling
    category (renamed from Without Known Parents, 14 Nov 2026; the SCSR: "the given first and last name and alias"). Changing
    the category hides it, never deletes it; the server never clears it.
  - **Age follows the adoption type** (7 Oct 2026): 5-17 for every record
    except an Adoption of type Adult, which is 18 or older with no upper
    limit. One rule, `intake.age_range(case_type, type_of_adoption)`,
    mirrored in `caseData.js ageRange` and pinned by `TheAgeRuleTest`. It is
    judged where the birth date is set and again where the case type or
    adoption type changes (`ChildSerializer._check_age`); an unchanged birth
    date on an unrelated edit is not. The refusal sits on `birth_date`, and
    `CHECKED_AGAINST` clears it when either type changes.
  - **Legal Status has an optional "Date Issued"** (`legal_status_date`,
    children 0030; the SCSR asks for the CDCLAA issuance date). It is shown
    only once a status is picked, refused in the future or before the birth
    (moving the birth date past it is refused too), and cleared by the server
    when the status is blank.
  - The birth date reads "Date of Birth or Given Date of Birth", the SCSR's
    words, on the form and the printed reports.
  - Children 0029 is additive. `children/demo_profiles.py` gives demo
    children a health condition and whereabouts, from `seed_demo_data` and
    `import_demo_data` only.
- **Present Environment is filled big to small** (owner, 15 Nov 2026): the
  Custodian block stays first (the owner's choice, "Custodian, then address"),
  then Province, Municipality / City, Barangay, Street Number, House Number
  (optional), Landmark (optional). Each list comes from the one before it, so
  every field is usable when reached; the address was laid out small to big
  with two disabled selects in the way. Only the order changed - names, rules
  and the cascade are as they were. Under the six fields "Address as written:"
  shows it small to big ("12, Rizal St., San Jose, Agoo, La Union", from
  `writtenAddress` in `utils/child.js`; landmark left out, plain text, hidden
  while a pre-list typed address is on screen with nothing re-picked). The
  printed reports keep their own composers (house number and street joined by a
  space). "Show me" lists the step's answers in the on-screen order
  (`STEP2_ORDER` in `ChildForm.jsx`), not `requiredFields` order, which is
  pinned against the server and cannot follow the screen. Three columns on a
  wide form, two to 900px, one under 760 (`.racco-address-grid`).
- **Foundling, and two answers made optional** (owner, 14 Nov 2026). The
  category "Without Known Parents" is "Foundling": the VALUE in
  `case_category` was renamed by a reversible data migration plus a choices-only
  `AlterField` (children 0035, the way 0021 renamed Orphan), not the column, so
  the release still serving during a deploy keeps working - the serializer lets
  a record's own unchanged category through. The old word is refused as a new
  pick like any unknown value, not normalised; `import_demo_data` upgrades an
  older fixture's. The Alias shows for Foundling. Activity labels still hold
  the old word on purpose. **House number and
  the Date of Admission to the Agency are optional**: out of `required_fields`
  and `requiredFields`, labelled "(optional)", blank saves and can be blanked;
  the Date of Placement to Custodian stays required where it is asked, and the
  admission date's other checks (future, before birth) are unchanged.
- **Birth Status is optional, and two case types are retired** (owner, 14 Nov
  2026). `birth_status` left `ALWAYS_REQUIRED` and its caseData.js mirror: it
  stays on the form marked "(optional)", a blank saves on create and can be
  blanked on an edit; the list and its retired values are unchanged, and a
  blank prints "—" on Part I and the psychological report. Part I is read from
  the record and `missing_sections()` never asked for it. "Family Tracing &
  Reunification" and "Independent Living" are in `intake.RETIRED_CASE_TYPES`
  and `RETIRED_CASE_TYPES` in caseData.js (test_intake.py pins both). They
  went the way of the old categories: not in `CASE_TYPES`, so not offered, and
  `validate_case_type` refuses them as a NEW pick only (the record's own value
  passes, so an unrelated edit keeps it; the form lists it "(no longer
  offered)" and `form._record.case_type` keeps it selectable back). Their
  rule entries (`CASE_TYPE_FIELDS`, dates, category pairing) stay for the
  records that hold them, and `Child.CASE_TYPE_CHOICES` keeps them - no
  migration. Every category still has four case types on offer. The seeder
  draws from the four current ones (a seed therefore gives a different
  caseload than before the change); readers and filters keep seeing the two.
  A test that needs a legacy record makes it with the ORM.
- **Birth Status reads "Marital Child" / "Non-Marital Child" / "Unknown"**
  (owner, 15 Nov 2026). The two values were renamed IN THE COLUMN by children
  0036 (reversible RunPython plus a choices-only `AlterField`, the way 0035
  moved Foundling), so the release still serving during a deploy keeps working:
  its `_current_or_unchanged` lets a record's own unchanged birth status
  through. "Child" is retired again (`intake.RETIRED_BIRTH_STATUSES`,
  `RETIRED_BIRTH_STATUSES` in caseData.js, pinned in test_intake.py): not
  offered, no migration, a record holding it keeps it through any edit, shown
  "(no longer offered)" and selectable back during that edit. "Marital",
  "Non-Marital" and "Child" are refused as a new pick, not normalised;
  `import_demo_data` upgrades an older fixture's two old words. Activity
  labels keep the old words on purpose. Optional still. The Marital
  Satisfaction Inventory is another thing and was not touched.
- **A rename cannot ride along with a deploy the old release survives.** On
  24 Sep the demo API's first deploy of 0020 failed on Render's side after the
  web had gone live; had the migration run first, the old API - still serving
  - would have answered 500 on every child query, because it asks for
  `middle_initial`. Replayed on PostgreSQL 16 it does exactly that. A manual
  redeploy of the same commit went through in two minutes. Prefer additive
  migrations (add, copy, drop later); widening a column, as 0022 does, is safe.

## The Records screen (friendlier, 28 Oct 2026)

Owner's request: "improve the overall UI of the record module for friendly
user purposes". Audited first, by screenshots of every role at 1440 and 390;
the owner picked the plan. Presentation only - no server rule changed.

- **Bigger and simpler** (owner, 16 Dec 2026; he chose all three from
  mock-ups): summary tiles on top (`children/RecordsSummary.jsx`; keepers of
  records: My children / Active records, Need something, Session this week, No
  psychologist yet; a psychologist: My children, Session this week,
  Pre-assessment not finished, No consent yet), counted from the rows already
  loaded by the SAME `inTile` the filter uses, `aria-pressed`, `?view=<key>`,
  Active only. The table is four columns at 14-15px: Child (name, then ref ·
  age · case type, and the SW for the ISA/Officer), Psychologist, Next session
  (day and time), Status (the first `needsAttention` item or "All set"; a
  psychologist sees the pre-assessment word). Category and the pre-assessment
  column left the list for the record window. The window is one column, 760px:
  What to do next, four key facts (psychologist, next session, case referral,
  social worker), open times, and "Show all details" (closed each time it
  opens) holding every field it had before. Presentation only, nothing
  removed from what a role can do.
  **One "this week" for sessions** (19 Dec 2026): a session counts when it is scheduled, still ahead, and its agency day is today through today + 6 (`utils/time.js isUpcomingThisWeek` / `isInNextSevenDays`, read by Records' map and Monitoring's tile). Records asks `to=today+6` and drops earlier-today rows; "None in the next 7 days" is the wording in the table and the record window. The ISA console's "On leave in the next 7 days" is today..today+6 and no longer says "this week"; the Calendar's "Away this week" stays Sunday-Saturday.
- **Progress Monitoring and Results & Reports got the same treatment**
  (owner, 16 Dec 2026, presentation only). Monitoring: four tiles (All
  children, Session this week, Pre-assessment not finished, No update in 30
  days; `pages/monitoring/MonitoringSummary.jsx`, the same `inTile` counts and
  filters, `?view=<key>`, its own empty sentence per tile), four columns
  (Child with case number, case type, psychologist and "updated ...";
  Pre-assessment; Latest remark, two lines; Next session), cards under 640px,
  the name a real button and the row no longer `role="button"`. The sort is
  still "Recently updated" by `last_updated`, and the quiet tile and the
  "updated" word read that same field; `last_activity` is no longer shown.
  The `monitor*Col` layout keys are gone. Results & Reports: the tab strip is
  three big tiles that are the tabs (`role="tablist"`, arrow keys), search
  matches the child's name or case number, dates are written out, and Read /
  Download are labelled buttons (icons alone under 640px). Styles in
  `pages/monitoring.css` and `pages/report.css`.
- **The child's page got the same treatment** (owner, 17 Dec 2026,
  presentation only; `pages/childpage.css`, `racco-cp-`). A 24px name, a
  case reference, age and case type line, the SW for the ISA and the Officer
  (`SEES_EVERY_RECORD`), then four key facts (psychologist, next session, case
  referral, social worker) and, for whoever works the record, "What to do
  next"; all the old fields sit under "Show all details", grouped like the
  record window, closed on every child. **The facts the report payload lacks
  come from `getBriefFacts`**, one extra read-only call per page view (the
  brief's endpoint: scoped, no model, decline reason for the case kind only):
  `ChildReportView` builds `ChildSerializer` with no request context, so
  `pending_assignment` and `declined_assignment` are always null there and
  the payload carries no appointments. Do not pass context to fix that. A
  failed call leaves "See the calendar" and no extra line. The treatment
  plan / problems pair stacks under 640px and body text is 14px.
- **Next possible sessions offers only what books** (same day): `next-slots`
  is built on `booking.next_openings`, so on `errors_for`. It used to count
  capacity per window and offer the window's START, which clashed with a
  session already there ("already booked (case C-...)").
- **The list**: a row ends in a chevron and a quick-action menu (Open, Book -
  only with a referral, Upload, Edit), the same links and rules as the header
  search's quick actions. The child's name is the real button; the row stays
  clickable but is no longer `role="button"`, so the menu is not nested in it.
  Under 640px rows become cards with wrapped chips. Empty screens say why and
  offer Clear search, or "Search all records instead" only when another tab
  has a match.
- **Needs attention** replaces Case Status on the Active tab, for SWs, the
  RACC Officer and the ISA: No case referral, No psychologist, Waiting / No answer (7+ days),
  Declined, No signed consent - the SW care gaps' rules and thresholds
  (`care_gaps.py`), never contradicting the Dashboard. The ISA sees the SW
  rules here, not its own Dashboard list. Case Status stays on All/Archived.
  **Consent is one rule** (19 Dec 2026): `Child.needs_consent()`, no signed
  consent of any date and no completed pre-assessment, served as the
  `needs_consent` boolean. The "No signed consent" item, the "Need something"
  and psychologist "No consent yet" tiles, the SW care gap and the brief's
  consent step all read it; the psychologist's `consent_missing` gap (open
  pre-assessment, no signed consent) stays narrower, so the tile is its superset.
- **The record window** is the shared `Drawer` (focus trap, Escape); a tap
  outside does not close it while a booking question or the referral replace
  is open. Open full record, Edit as the main button, Terminate outlined red
  and set apart. Details grouped (Identity, Care, People, Address & dates),
  empty rows last. The booking area says why there is nothing to pick (no
  referral, waiting on / declined by a psychologist, the server's `reason`).
  A Staff account on its own record, or the RACC Officer on any active one,
  gets one "Next step" line from `brief_facts.next_steps`. Hints explain the agency's words (owner); "Completed" is a finished
  pre-assessment, read from `pre_assessment_status` ("Answered" and the
  Counseling stage were retired on 2 Nov 2026).
  Upcoming appointments open `/schedule?appointment=<id>`, which opens that
  one appointment's card (the id is taken into state and the parameter removed
  at once; found in the loaded range or fetched from the detail endpoint, whose
  scoping decides; unavailable or non-numeric ids give one toast). The Today
  card, the rail and an appointment's activity line link the same way.
- **The record form**: each step says how many answers it still needs, and
  "N answers still needed - Show me" jumps to each field. Next still moves on
  freely and Save is held exactly as before (the existing blockers, not a
  second copy). A proper attach button for the referral, "(optional)" on the
  optional fields, a "Draft saved on this computer" note with Clear draft.
  Full screen under 640px.
- **The header under 480px** (owner's choice): the search pill becomes a
  magnifier that opens the same field and panel, and tabs that do not fit go
  under More. **From 480 to 899** (no rail, More exists) the header counts how
  many tabs fit (`AppHeader.jsx`: logo 34, `layout.searchWidth`, bell and
  avatar 90, padding and gaps, at most 24 px spilled into the two gaps) and
  folds the rest under More (owner, 9 Nov 2026). Six or seven tabs at 36px used
  to run under the search pill and the bell from 480 to ~700 for the ISA and
  psychologists (to ~540 for a SW). Under 480 and from 900 nothing changed. A
  tab under More keeps its count: More carries the hidden tabs' summed badge
  and says "More destinations, N waiting". The More popover has no arrow-key
  handling (Tab and Escape work).
- Styles for these live in their own files (`children/records.css`,
  `drawer.css`, `form.css`, `components/header-phone.css`), mostly scoped
  `!important` phone overrides because the shared controls size themselves
  inline.

## One child, one record

Found 9 Oct 2026: the owner pressed Save Record again while the first save
was still going, and the same child was added twice (C-0049 and C-0050), each
with its own request to the psychologist. Three layers now, because each
covers a hole the others leave:

- **One save at a time** (`savingRef` in `Children.jsx save()`): from the press
  until the confirm, the request, the referral upload and the end dialog are
  over; the button reads "Saving…". A literal double click never got through
  - the confirm dialog's backdrop takes the second click and cancels - the
  window was pressing Save again DURING the request. The draft autosave stands
  down while saving, or it rewrote the draft after a successful save and Add
  Record offered the child back. Other create buttons with no busy state got
  `useSingleFlight` (`utils/singleFlight.js`, a ref set before any await);
  leave was the one the server would not have refused.
- **The server recognises a submission it already saved**: each new-record
  form carries a `crypto.randomUUID()` (`Child.intake_token`, children 0031,
  unique), kept with the draft. A repeat answers 409 "already saved" with the
  id only if the requester can see it, and a near-simultaneous pair is settled
  by the unique column. Covers a lost response and a retry, not just a click.
- **The same child cannot be added twice by any route**
  (`children/duplicates.py`, POST only): same first name, last name AND birth
  date as any record, active or closed, whoever holds it. Names compared
  trimmed, case-folded and NFC-normalised in Python - SQLite's `iexact` folds
  ASCII only and would call PEÑA and Peña two children. First and last name
  alone are NOT enough: two children share common names. The refusals follow
  the duplicate check's disclosure rules (no id for another SW's record).
- **The ISA and the RACC Officer can remove a duplicate made by mistake**
  (`OVERSEES_CASEWORK`, decision 3; `POST /children/<id>/remove-duplicate/`, "Remove duplicate record…" in the
  record drawer): both must match, the removed record's case number is typed
  to confirm, and the record must hold nothing but what Add Record makes - its
  referral files and any pending, withdrawn or declined request go with it (a
  psychologist shown two identical requests declines one as a duplicate, and
  a decline holds only a reason; only a still-pending one is notified); any
  appointment, clinical record, accepted request, assigned
  psychologist or assistant job blocks it.
  Every model with a FK to Child is named in `KEEPS_IT` or `TAKEN_ALONG`, and
  a test reading `Child._meta.related_objects` fails on one that is not - a
  new relation must be decided, never deleted along by default. Children
  still have no delete otherwise.
- **A name with a replacement character (U+FFFD) is refused** at sign-up, the
  user form and a new record (`accounts/names.py`): a Latin-1 form-encoded body
  (curl, PowerShell 5.1) turns Ñ into `%D1`, which Django decodes to U+FFFD,
  and "PEÑAMORA" was stored as "PE�AMORA". A value a record already holds
  passes unchanged; the ISA corrects it from Users. The code paths themselves
  carry Ñ end to end (`accounts/tests/test_accented_names.py`).

## Each social worker's own records

Owner's decision, 24 Sep 2026: **each SW keeps their own records**, not one
shared list. `Child.social_worker` says whose a record is, and
`accounts/scoping.py` - the one rule nearly every endpoint already used - now
narrows Staff to it. Administrators (the ISA) and the RACC Officer see
everything (`capabilities.SEES_EVERY_RECORD`); psychologists are unchanged
(their assigned children).

- **The ISA adds records too.** Taking Add record away from the ISA was
  tried on 30 Sep 2026 and reverted the same day at the owner's request. An
  ISA's or an Officer's new record belongs to the social worker picked in its
  Social Worker field, or to nobody until one is assigned (an explicit
  `social_worker: null` means the same as leaving the key out).
- **A SW's new record is theirs** (`ChildViewSet.perform_create`), whatever
  the request says. **Only the ISA and the RACC Officer move one**
  (`OVERSEES_CASEWORK`; a closed case taken over at intake aside, below) -
  through the record form's Social Worker field, shown to them only, or many
  at once through Transfer records (below); a SW sending a different one gets
  400, sending the same one is fine because the edit form resends everything.
  It must be a Staff account, and an ACTIVE one: since 1 Dec 2026 the field
  refuses an archived account as a new holder, the ISA included, as Transfer
  always did; a record already held by one still saves.
- **Existing records were backfilled** (children 0025): the uploader of the
  latest case referral if a SW, else whoever the activity log says created
  it if a SW, else nobody - and nobody means only the ISA and the RACC Officer
  see it until it is assigned (Records' "No social worker yet" filter). An administrator's
  upload is never read as ownership. On the hosted demo every seeded referral
  was filed by one staff account, so that account received every demo child.
- **The doors that skipped the rule, now closed**, each with a test in
  `children/tests/test_own_records.py`: the child report page (checked
  psychologists only), the duplicate check, case-referral upload, survey
  invites, the two slot endpoints, booking/moving/cancelling a session, the
  activity feed, and report-check findings naming a child. A child-related
  query that is not built on `scope_to_visible` is the bug.
- **The duplicate check still searches every record** - a second record for
  the same child is the worse failure - but another SW's ACTIVE match says
  only that it exists and who holds it ("held by R. Santos - ask the RACC
  Officer or the ISA"): no id, no birth date, nothing from the record. The
  Officer and the ISA are shown every match with its link, since they see
  every record.
- **A CLOSED case found there can be reopened and taken over** (owner, 30 Sep
  2026): a returning child arrives at whoever runs intake that day. Add
  Record offers "Reopen it — it becomes yours" for another SW's (or nobody's)
  terminated case; `reopen` moves `social_worker` to the one reopening and
  tells the previous holder (an activity event addressed to them). Only by the
  name typed at intake - the request carries it and `_intake_match()`, the
  duplicate check's own rule, must match - so by id alone it is still a 404
  and nobody can walk the ids collecting closed cases. The ISA's and the
  Officer's reopen moves nobody (only a SW takes a record over this way). `children/tests/test_reopen_at_intake.py`.
- **Dashboard is their own; Agency Summary stays agency-wide** (the owner's
  choice): the Summary holds counts with no names and mirrors the agency's own
  report form. The assistant answers a SW about their own records. The
  RACC Officer's Dashboard is the agency's, with the casework desk on top
  (see "The RACC Officer").
- **Care gaps follow the role** (4 Oct 2026, `clinical/care_gaps.alerts_for`,
  used by the Dashboard, `list_care_gaps`, the one-child summary and the brief
  facts, so all four agree). A SW's: no case referral, no psychologist (a
  pending request counts as asked for 7 days, then is a gap again; declined
  or withdrawn is a gap at once), no signed consent, unread self-report
  answers, and the two booking gaps, because booking is a SW's job. Not the
  stalled pre-assessment or report due, which they cannot act on. Survey
  unanswered (link sent, unanswered 7+ days, newest link only,
  `SURVEY_UNANSWERED_DAYS`) was taken out on 4 Oct while a SW could not start
  a survey, and is back since 5 Oct, when they can (next bullet). A gap
  nobody can close is noise. The RACC Officer follows the SW's rules over
  every record (`alerts_for` reads `SOCIAL_WORK`). Psychologists and the ISA
  keep `compute_alerts` unchanged; the ISA's
  consent and pre-assessment gaps link to the child's page, not the
  psychologist-only `/pre-assessment`.
- **A SW starts a QR survey from their own child's page** (5 Oct 2026). The
  self-report forms come from `GET /api/opinionnaire-invites/templates/?child=<id>`
  (`clinical/views.py survey_templates_for`), NOT `/form-templates/`, which
  stays Administrator/Psychologist-only because it shows every psychologist's
  private templates. The list: active Self-Report (Government Form) templates
  that are shared, the child's psychologist's, or the requester's own (the
  ISA: any). Id and title only, for a child the requester can see and write.
  Invite create refuses any template outside that same list, so the picker
  and the refusal cannot drift. With none set up, a SW is told to ask the
  ISA. `clinical/tests/test_survey_templates.py`.
- **The calendar still shows every session**, other SWs' children as "C-0042 ·
  Ref. E. Pascua" (`scheduling/visibility.py`): booking needs the
  psychologist's real day. A SW acts only on their own children's sessions;
  the server refuses the rest and the screen offers no buttons for them.
- `seed_demo_data` has a second SW (Rosa Santos) and `demo_owners.py` shares
  seeded children round-robin across the staff accounts present; the
  referral is filed by the child's own SW. A caseload with no SW is one no
  staff account can see (the ISA and the RACC Officer still do). It also makes
  one RACC Officer, Corazon Dizon (`c.dizon@racco1.gov.ph`, password
  `demo1234`), who holds nothing: `demo_owners.active_staff` deals to Staff
  only (`children/tests/test_demo_officer.py`).
- **Archiving a SW does not move their records.** The ISA or the RACC Officer
  transfers them; the Social Worker field lists an inactive holder as
  "(inactive)", and Records' filter marks an active account that is no longer
  a social worker "(not a social worker)". Neither is ever offered as a new
  holder.
- **The ISA and the RACC Officer can move many records at once** (15 Oct
  2026, `children/transfer.py`, `POST /api/children/transfer/`; "Transfer
  records" on the console and on the casework desk). Body
  `{from_social_worker, to_social_worker, children: [ids]}`;
  `OVERSEES_CASEWORK` only, 403 for anyone else before the body is read, 401
  when not signed in. The one they leave is any Staff account, an archived one
  included (the usual reason), or any other account that still holds an
  active record (a worker promoted or changed to Psychologist whose closed
  record was reopened in place); the one they go to must be an ACTIVE Staff
  account and a different one - the record form's "who may hold a record"
  rule, so an Officer is never one. **Every id must be an
  ACTIVE record held by the one they leave.** A closed, missing, already moved
  or someone else's record refuses the WHOLE request and moves nothing: 409
  with `problems` (id, case number, why) when the list went stale, 400 when it
  is malformed (empty, over 1,000, not whole numbers, an id twice). The rows
  are locked (in id order, so two moves that share records take the locks the
  same way round), moved by one conditional UPDATE and the count re-checked, so
  a change in between rolls the move back rather than leaving part of it; the
  log lines go in inside the same transaction, so a move whose lines could not
  be written is not made. **A database that gives the transaction up because
  another got there first is the same 409**, not a 500: SQLite's "database is
  locked" (only where the connection does not start its transactions with
  `transaction_mode: IMMEDIATE` - the local copy's own `DATABASES` does, which
  makes the second move wait and then find the records gone, but a
  `DATABASE_URL=sqlite:///...` copy does not) and PostgreSQL's deadlock or
  serialization failure (`_lost_a_race`); any other `OperationalError` is still
  an error. Two overlapping moves at once: 16 rounds on PostgreSQL 16, 12 on the
  local copy and 15 on a plain SQLite copy were always one 200 and one 409,
  never a part-move. **Only `social_worker` changes** (and `updated_at`,
  bumped by hand because a bulk UPDATE skips `auto_now`: a record form opened
  before the move is told "updated by someone else"). The psychologist, an
  open request to one and the appointments stay; what a SW
  sees of them follows the field - names on the calendar,
  Records, and a psychologist's answer to a request, which goes to the child's
  current SW. **The trail has two layers** (the action `transferred`, activity
  0010, choices only): a RECORD line for each record, the audit trail ("Moved
  C-0042 · Ana Cruz from R. Santos to E. Pascua", the ISA the actor, nobody
  addressed, `kind` `move_detail`), and ONE sentence ("Moved 9 records from
  ...", the label the whole sentence as for exports) for the worker receiving
  the records and one for the worker who gave them up, unless that account
  cannot sign in. The feeds show the newest 50 lines and a leaver's whole
  caseload is the commonest move, so **`/api/activity/` leaves the per-record
  lines out for everyone** and the ISA's and the Officer's feeds also drop the second sentence
  (`move_copy`, the same words again): a move of 60 records is one line in
  each bell, and the assignment answers are not pushed out. **The Users
  drawer** (the last 25 of what an account did, the ISA's own among them) keeps
  one sentence per move for the same reason. The per-record rows stay in the
  table and in no feed; **the audit trail answers "who moved C-0042?"**
  (`/activity?child=<id>`, "The audit trail" below), which is where the rail's
  "View full audit trail" now goes. The actor's name is
  cut to its 150-character column like the labels: SQLite does not enforce a
  length, PostgreSQL refuses the insert, and a log line must not be what stops
  a move. `children/tests/test_transfer.py`, also run on PostgreSQL 16 - a
  length test that only ever ran on SQLite could not fail.

## The RACC Officer

Owner's request, 16 Nov 2026: a fourth role, "Social Welfare Officer IV/OIC -
RACC Officer", above the social worker. Built in work packages WP0 to WP5 on
this branch between 22 Nov and 2 Dec 2026; the planner's design note,
`docs/superpowers/specs/2026-11-16-racc-officer-role-design.md`, holds the
owner's eleven decisions (19 Nov), the planner's defaults, every door table
and what each package decided. Read it for anything this section leaves out;
it is the planner's record. The idea in one line: **a social worker with every record
in view, plus the casework oversight the ISA held for want of anyone else -
never IT, never a psychologist.** Nothing was taken from the ISA.

- **Stored `Role.OFFICER = "Officer"`**, one word like the other three: it is
  a key in JavaScript objects, a JWT claim and the word the audit log writes.
  Never renamed once an account holds it; accounts/0020 makes only its row. On
  screen see "Role names on screen". The owner's seven rules: it sees every
  record, active or closed, held or not; on any record it may do what that
  record's social worker may; it decides who holds a record; it closes a case
  by where the child went, reopens, and removes a duplicate; it is not IT; it
  is not a psychologist; and it does not hold records (decision 1: a record's
  social worker is still a Staff account). Where the ISA is kept out of
  something for being IT support, the Officer follows the social worker's rule:
  the written brief and remark polish.
- **Can**: read every record and its clinical records (not the carry-history
  narrowing, which is the psychologist's); add and edit any record, the
  custodian and their texts included; file, replace and delete a case
  referral; start a QR survey; book and move any child's session inside
  availability, and cancel one still scheduled (a completed or no-show one
  is its psychologist's or the ISA's to correct, as for a social worker); ask a psychologist, ask another, withdraw (never
  accept or decline: only the psychologist asked); polish record text; read
  the Agency Summary, the agency's Dashboard and every RECORD line of the bell
  and trail; pick or change a record's social worker, Transfer records, close
  a case by outcome, reopen in place (the holder stays) and remove a
  duplicate; read the casework desk.
- **Cannot**: Users, roles, access requests, credential hand-offs, Settings,
  assistant settings, test texts, the admin console, the security log, Django
  admin and the child's Assistant log tab (decision 10) - all
  `IsAdministrator`; any clinical write, a psychologist's report summary, the
  written brief, remark polish, completed or no-show (the session's own
  psychologist, `RECORDS_OWN_SESSION_OUTCOMES`), availability or leave
  (decision 5), instruments and form templates; hold a record; claim the role;
  receive any other notification email (decision 9 gave it none; since
  16 Dec 2026 it has three, `declined_unheld`, `weekly_unheld` and
  `isa_transfer`, under "Email notifications"; the access-approved and
  temporary-password emails still reach it, as they do every account).
- **Every list of roles lives in `backend/accounts/capabilities.py`**, named by
  the question it answers, and `frontend/src/config/roles.js` is its browser
  twin, pinned name by name by `config/tests/test_cross_stack_roles.py`.
  `accounts/tests/test_capabilities.py` is the guard against a second list: it
  fails on a tuple, list or set of two or more roles anywhere in the backend
  outside the module (tests and migrations aside; the one exemption is
  `Role.NAMES` in `accounts/models.py`, which says which rows exist, not who
  may do anything, and which seeding and the console's people counts read), on a list imported by name
  (`from accounts.capabilities import KEEPS_RECORDS`), and on an array of two
  role names in `frontend/src` outside `roles.js`. Read a list through the
  module (`capabilities.KEEPS_RECORDS`) so a test can widen one. **A role
  decision is made by choosing the list whose QUESTION it answers**:
  `SEES_EVERY_RECORD` (what is read) and `OVERSEES_CASEWORK` (what may be
  decided) have the same members and are different questions, as are
  `KEEPS_RECORDS` (writes a record), `SOCIAL_WORK` (follows the SW's rule
  where it differs from the ISA's), `HOLDS_RECORDS` (may be
  `Child.social_worker`: Staff only) and `CLAIMABLE_AT_SIGNUP`. The one-line
  rule: **an `else` means somebody, so every branch names its role and what is
  left over is refused**, and a list is not a rule about one child - "is this
  my record" is `works_record(user, child)`, not membership of `SOCIAL_WORK`.
  Two rules that look alike are still two: `may_close_case` is not
  `is_admin_or_assignee`, which also decides who may summarise and confirm a
  psychologist's report and must not be widened to the Officer.
- **A role the code does not name reaches nothing**
  (`accounts/token_claims.py refuse_unknown_role`): an account whose role is
  not in `EVERY_ROLE` is refused at every authenticated door, at sign-in and at
  refresh, 401 "This account's role is not set up in this version of NACC SYS.
  Ask an administrator." with `code: "unknown_role"` in the body, so the
  sign-in page can tell it from a wrong password; at sign-in it counts toward
  the lockout like any refused sign-in. An account with NO role is a separate,
  older refusal. `Role` is read-only in Django admin (`accounts/admin.py`), so
  a row cannot be added there to get round the list.
- **The route table is the guard for the twelfth call site**
  (`config/tests/test_every_route_is_decided.py` and `route_table.json` beside
  it): every route and method under `/api/` (212 entries) asked as eight
  identities with real tokens - nobody, the ISA, a SW on their own child, a SW
  on someone else's, the assigned psychologist, an account with no role, an
  "Officer" and the "probe". The probe is a role row called "Probe" patched
  into `EVERY_ROLE` for its class only: an account the code admits and has put
  in no other list, so any of its cells that is not refused, hidden or empty
  is an `else` that grants by default. The words: `past` (2xx; `:rows` or
  `:empty` for a list), `invalid` (400, 409, 415, 422: the gate let it
  through and the empty body was turned down, which says nothing about a real
  body), `refused` (401, 403), `hidden` (404), `verb` (405), `unavailable`
  (503); any other 5xx fails the test as a bug. **A new route or verb fails
  until every role is decided**, and a moved cell fails naming both words. A
  deliberate change rewrites the file with
  `ROUTE_TABLE_WRITE=1 python manage.py test config.tests.test_every_route_is_decided`
  WITHOUT `--parallel` (each identity merges its column in, so the classes
  must share a process), and the diff is what gets reviewed. It covers
  route-level gates only; the Social Worker field, the custodian, the edit's
  ask branch, closure reasons, Transfer's ends and the chatbot's tools are
  pinned by tests in their own apps.
- **The casework desk** (`pages/dashboard/CaseworkDesk.jsx`, mounted for the
  Officer alone, on the parts the console shares: `consoleParts.jsx`,
  `TransferDrawer.jsx` and the `useOverview` hook) reads two endpoints, both
  explicitly routed so the deploy probe can tell them from a 404
  (`accounts/casework.py`). `GET /api/casework/overview/` is
  `OVERSEES_CASEWORK`'s: `{generated_at, needs, workload}`, the four records
  queues picked by KEY (`stuck_requests`, `no_social_worker`,
  `archived_holder`, `duplicates` - never by `group`, because `names_to_fix`
  shares the group and is the ISA's) and Workload. It builds nothing of IT's -
  no people or sign-ins, health, version, security log or account queues - and
  names people through `accounts.display.name_or_number` ("Unnamed account
  #7"), never an email address, which the console's `_person` falls back to on
  purpose. `GET /api/social-workers/` (`[{id, name, active, records,
  may_hold}]`) is read by everyone who `SEES_EVERY_RECORD`; the ISA's Records
  filter, Social Worker field and Transfer drawer read it too, so the two roles
  cannot be shown different lists, and `/users/` stays IT's and is never opened
  to the Officer. `accounts/tests/test_casework_overview.py` plants a sentinel
  in every IT field and searches the whole response; the query counts are
  pinned in `clinical/tests/test_endpoint_query_counts.py`
  (`CaseworkDeskQueryCountTest`: the desk does not grow with the rows and
  costs less than the console, the list is one query).
- **A promotion must not strand a caseload** (decision 11, 25 Nov 2026,
  `accounts/role_change.py`): a change away from Staff is refused while the
  account holds active records, the row locked inside the save and in
  Transfer's lookup of its *to* end. Closed records do not count, and a closed
  one reopened in place comes back to its old holder, so the queue "Held by an
  unavailable account" lists a holder who is no longer a social worker and
  Transfer's *from* end takes any account holding active records; the *to* end
  must still be an active social worker.
  `accounts/tests/test_officer_role.py test_promote_reopen_in_place_list_and_move`
  runs it. Only Transfer locks the account it gives records to: the Social
  Worker field and a reopen at intake do not, so a record could reach an
  account in the instant its role changes; accepted, because the queue lists it
  and Transfer moves it. A change away from Psychologist is refused too, while
  active children are assigned to them or a request to take an active child is
  still pending with them (`role_change.children_still_assigned`,
  `requests_still_open`); the way out is "Move a psychologist's children", and
  a request still open is withdrawn from the child's record. Answering a
  request also needs the Psychologist role, as a second line.
- **No role changes a record's status by saving it** (since the lifecycle
  merged here, 3 Dec 2026). WP3 had an Officer-only stop-gap in
  `ChildSerializer.validate`, because the lifecycle was not merged when the
  owner asked for WP3 (26 Nov 2026). The merge replaced it with
  `CHILD_LIFECYCLE.refuse_edit` for every role: an edit that changes the
  status is a 400 naming Terminate or Reopen, a create with any status but
  active is "A new record is always open.", and resending the record's own
  status passes. `children/tests/test_officer_records.py`
  `test_no_role_changes_a_case_status_by_saving` runs it as the Officer, a
  social worker and the ISA; the stop-gap's test, which pinned the other
  roles as unchanged, was deleted with it, as it said it would be.
- **Deploying it** (design note, "Deploying it"; local work only, as always,
  and a push is the owner's). The hosted API runs `migrate` on every start and
  the old release keeps serving while the new one builds, so an account made an
  Officer in that window would be read by the old `else` branches as the ISA.
  So **WP1 (`c7eae2c` and `4d4416f`: the capabilities, the backstop and
  `config/roles.js`; it names no Officer and may go before the lifecycle) goes alone first, on BOTH `nacc-v3-demo-api` and `nacc-v3-demo-web`, verified as
  deployed (see "A push is not a deploy") before any push that carries
  `accounts/0020_officer_role`** - two pushes, not one; the migration itself is
  additive and safe for a release still serving. **WP1 is deployed** (2 Dec
  2026, `1fb6a0a`, both demo services verified; the owner read the API off
  the Render dashboard). **WP2 and WP3 go together**,
  because WP2 alone lets the ISA grant a role that reaches nothing and a Google
  applicant is emailed that access was approved. **From 0020 on, nothing Officer reaches
  `cloud-setup` before the lifecycle does**: the status hole would otherwise
  be handed to one more account over every record. Since 3 Dec 2026 the
  lifecycle is merged into this branch, so the push that carries 0020
  carries the lifecycle too, and the rule is met by that one push. The
  lifecycle brings no migration. That push is still the owner's call, and
  is verified on both demo services the way WP1 was.
- **The social worker hears, in the bell only, when the Officer or the ISA
  works on their record** (owner, 16 Dec 2026: both roles, bell only, no email
  or text). Lines about a session (booked, moved, cancelled, an outcome), a
  case referral filed or a survey started are about an Appointment,
  CaseReferral or OpinionnaireInvite and addressed to the psychologist, so the
  worker's bell never showed them. `activity.services.tell_record_holder`
  writes a second line beside each, addressed to `child.social_worker`, with
  `ActivityLog.kind` `holder_copy` (no choices, no migration): nothing when the
  child has no social worker, when the actor is that worker, or when the
  actor's role is outside `capabilities.OVERSEES_CASEWORK`. Lines about the
  Child or an Assignment already reach the worker and must not call it, or
  they show twice. The Administrator's and the Officer's feeds and trail, the
  Users drawer and the console leave `holder_copy` out (the original is
  already in their stream). `utils/activity.js` words it "Booked a session" /
  "Changed the session" / "Filed a case referral" / "Started a survey"; a
  cancel reads "Cancelled the session" (action `cancelled`, activity 0011,
  choices only); an outcome still reads "Changed".
  `activity/tests/test_holder_copy.py`.
- **Left open, on purpose**: the per-account email limits are
  unchanged and are raised only if an Officer meets them; the audit trail's empty sentence
  promises "accounts and sign-ins" to social workers and psychologists, whose
  trail never shows them.

## The audit trail

Owner's request, 1 Nov 2026: the rail's "View full audit trail" went to the
Dashboard (Staff, Psychologists) or Users (the ISA), neither of which is one,
so it looked dead. It now opens `/activity` (`pages/AuditTrail.jsx`, all four
roles; the bell popover has the same link).

- **`GET /api/activity/trail/`** (`activity/views.py`, `trail`) shares ONE
  role scope with the feed (`_scoped`): psychologists their own recipient
  lines, Staff the Child/Assignment/CaseStudy lines of their own records plus
  what is addressed to them, RECORD category only, the ISA everything minus
  `move_copy` and `email_limit` (the trail is sent no kind, so it could only
  tell them apart by their words, which are never read back; the console's
  security log shows them), the RACC Officer every RECORD-category line, whatever it is about,
  minus the same two - never a USER or SECURITY line. Scope is applied before
  any filter, so
  `?category=security` cannot widen a Staff account. **The one difference
  from the feed: the trail
  INCLUDES `move_detail`**, the per-record transfer lines, which is how the ISA
  (and the record's SW, by the Child scope) reads who moved a child. The feed
  is unchanged: newest 50, no paging, no `move_detail`.
- **Filters** (all optional, 400 with `{field: sentence}` on a bad one):
  `category`, `action`, `q` (substring of the entity or actor label, 100
  characters), `child` (an id; Child, Assignment and CaseStudy lines),
  `date_from` / `date_to` (YYYY-MM-DD, inclusive at both ends, days in
  `TIME_ZONE`), `page` and `page_size` (default 50, at most 200). The reply is
  `{count, page, page_size, results}`, newest first with id as tie-break; a
  page past the end is empty with the real count. Serializer unchanged:
  no recipient, no kind. `activity/tests/test_audit_trail.py`.
- **The page keeps every filter in the address** (`q`, `category`, `action`,
  `from`, `to`, `child`, `page`), so a link reproduces the view; the search is
  debounced 300 ms, a filter change returns to page 1, and a reply that
  arrives after a newer request is dropped (sequence number). Category pills
  are the ISA's only. A row's sentence is a real button to `eventDestination`.
  The pager's right padding keeps Next clear of the floating assistant button,
  which sat over it. Axe-core clean at 1440; no horizontal scroll at 390.

## Assigning a psychologist is asking

Owner's request, 28 Sep 2026. Picking a psychologist on a record (Add
Record, or an edit, by a SW, the RACC Officer or the ISA) writes an
`AssignmentRequest`, and
`Child.assigned_psychologist` changes only when that psychologist accepts.
Rules in `children/assignment.py`; design in
`docs/superpowers/specs/2026-09-28-assignment-acceptance-design.md`.

- **Nothing but acceptance writes `assigned_psychologist` through the API.**
  Every scoping rule reads that field, which is the whole reason a pending
  child is absent from the psychologist's Records, Monitoring, calendar and
  assistant without any of them knowing about requests. A new door that sets
  the field directly skips the question; `test_a_pending_child_is_absent_from_every_door`
  is the check.
- **`psychologist` in an edit means who the child SHOULD be with**
  (`ChildViewSet.perform_update`): the one already asked changes nothing, the
  holder withdraws the open request, nobody withdraws and unassigns, anyone
  else is asked. The edit form therefore starts from the pending psychologist,
  not the holder. A psychologist's own edit resends themselves and is ignored,
  or it would withdraw the transfer the SW asked for.
- **One pending request per child**, a partial unique constraint; asking
  somebody else withdraws the first. Answering is a conditional UPDATE on
  `status='pending'`, so a second answer gets 409 saying what happened.
- **Decline needs a reason**, which only the ISA, the RACC Officer and SWs see
  (`declined_assignment` on the child serializer is null for psychologists).
- **The carry-history choice rides on the request** and is applied at
  acceptance — applied at the request it would change what the CURRENT
  psychologist sees before anyone agreed. During a transfer the child stays
  with the holder. **No edit writes it** (29 Sep 2026): `perform_update`
  drops it unless the edit asks somebody, and the form sends it only then.
  Until then an edit that ended on the holder saved it on the child - pick
  someone else, untick it, pick the holder back, and the holder lost the
  history with nobody asked.
- **Picking the holder back while a request is open withdraws it**, and the
  record form says so ("Request withdrawn … stays with …"). It used to be
  announced as asking the holder, because the form compared the pick with
  the pending psychologist rather than with who holds the child.
- **The Assignment step's availability panel is a week grid**
  (`pages/children/PsychologistPicker.jsx`, owner's request 30 Sep 2026): a
  row per psychologist, their caseload beside the name (amber from 5), a
  column per day with that day's windows in short 12-hour form
  (`shortRange()`: "8 AM-12 PM", "1-5 PM"), today's column marked, weekend
  columns only when somebody works them, one-off dates under the row. It
  replaced a card of "Mon 08:00-12:00" chips per person, which could not be
  compared across people without reading every chip. Each row is still the
  button that picks the psychologist.
- **The case referral chosen on the Assignment step stays in its box** when
  the step is left and reopened (each step unmounts), and has a Remove
  button; the box used to say "No file chosen" while the save still filed it.
- **After accepting, "From my availability"** reads
  `/api/availability/openings/`, built on `booking.bookable_slots`, so every
  time offered books; "Schedule now" books on the psychologist's own calendar.
  Both go through `POST /appointments/` unchanged, referral gate included.
- **A psychologist's whole caseload can be asked about at once** (owner,
  16 Dec 2026; `children/caseload.py`, `POST /api/children/reassign-psychologist/`,
  "Move a psychologist's children" on the console's footer and the casework
  desk, `pages/dashboard/PsychCaseloadDrawer.jsx`). `OVERSEES_CASEWORK` only,
  403 before the body is read, 401 anonymous. Body `{from_psychologist,
  to_psychologist, children: [ids], carry_history?}` (default true, the
  owner's choice; a bool or 400). Transfer's shape: every id must be an ACTIVE
  child whose `assigned_psychologist` is the one they leave (any account
  status), else 409 with `problems` and nobody is asked; a malformed list is
  400 (empty, over 1,000, not whole numbers, an id twice); the rows and the
  target account are locked, and a lost race is the same 409. The target must
  pass `verification.is_offerable_psychologist` and differ. **It only asks**:
  each child gets an ordinary pending request through
  `assignment.request_assignment(..., quiet=True)`, so `assigned_psychologist`
  moves only on acceptance and an open request to a third psychologist is
  withdrawn. A child already waiting on the target is `already_waiting`.
  Answer `{asked, already_waiting, to}`. **Told once, after the commit**:
  `email_notifications.cases_request_many` (kind `case_request`, so the same
  switch; a count, no case numbers) and one text, catalogue `assignment_many`
  (`notify_many_assignments`, one an hour per number); exactly one newly asked
  uses the ordinary single email and text, none asked sends nothing. With
  `quiet` the per-child lines are `move_detail` (out of the feeds, in the
  trail and `/activity?child=`), and ONE sentence ("Asked N. Bulan to take 3
  children", action `transferred`, entity Child) goes to the target. People
  are named with `name_or_number`, never an email. About one query per child.
  The drawer's From list is built from `/children/` and marks anyone not in
  `/psychologists/` "(inactive)" (an active but unverified one reads the same;
  the child serializer carries no holder status).
  `children/tests/test_psych_caseload.py`.
- **Every step ends with an end dialog** (`useNotice()` in
  `context/ConfirmContext.jsx`, the confirm dialog without the way back) —
  the owner's "add end dialogue always". Confirm first, notice after.
- **A preferred first session may ride on the request** (owner, 20 Dec 2026).
  `AssignmentRequest.preferred_start` / `preferred_duration` (children 0036,
  nullable). The child create and update payloads take optional
  `preferred_start` (ISO; naive means `TIME_ZONE`) and `preferred_duration`
  (15-480, 60 when a start is given), write-only, taken out by the view and
  stored only on the request THAT save creates. Ignored when no request is made
  (no psychologist, the holder); the one exception is asking the same pending
  psychologist again, which updates (or, with null, clears) the wish. 400 under
  the field: "The preferred first session has to be in the future.", within 365
  days, length 15-480. **It books nothing and is not run through `errors_for`**
  (the child may have no referral yet; it is a wish). The psychologist sees it on
  the request (`/assignment-requests/` and the child's `pending_assignment`
  carry both fields) and, after accepting, books it with an ordinary
  `POST /appointments/`, so the referral gate, overlaps, leave and the "accepted
  and first session are ONE email" rule all apply unchanged. The `case_request`
  email adds "Preferred first session: <time>." (no child name).
- Email and SMS now say a case is *waiting for an answer*; still no name.
  Terminating a case withdraws its open request. Existing assignments were
  not migrated: children already assigned stay assigned.

## Closing a case: two reason lists

Owner's request, 28 Sep 2026 (`children/termination.py`; design in
`docs/superpowers/specs/2026-09-28-interview-upload-and-closure-reasons-design.md`).
The ISA and the RACC Officer close for where the child went
(`TerminationRecord.CASE_OUTCOMES`, unchanged; the Officer on any record,
through `capabilities.may_close_case`, which is `OVERSEES_CASEWORK` or the
assigned psychologist and deliberately not `is_admin_or_assignee`). A
psychologist closes for where the clinical work ended
(`TerminationRecord.CLINICAL`), and each of those is offered only when the
record bears it out:

- **Sessions completed** needs a Session or Follow-up marked *completed* on
  the calendar.
- **Favorable pre-assessment, no sessions needed** and **Pre-assessment only**
  need a completed pre-assessment and no session held.
- **Sessions discontinued** needs a session booked or held, cancelled ones
  aside. Referred elsewhere and Other are always open.
- **Renamed 2 Nov 2026** from "Counseling completed / discontinued" and "...no
  counseling needed" (owner), with the Counseling stage gone. Children 0033
  renamed the stored reasons too (reversible), and `import_demo_data`
  upgrades an older fixture's (`_RENAMED_REASONS`).
- **The dialog asks `/children/{id}/closure-reasons/` and the terminate
  endpoint refuses by the same function** — never add a reason to one side.
  `test_every_offer_marked_open_is_accepted` holds them together, and
  `caseData.js` keeps both lists (for the archive filter) pinned by a test.
- Neither role can use the other's list, and anyone else (a social worker)
  is refused both the reasons and Terminate (`may_close_case`). Past closures keep what they were
  written with, except a rename the owner chose to carry back (0033, above).
- **Several reasons, and where the child goes** (owner, 20 Dec 2026).
  The reason list is multi-select for both roles: `TerminationRecord.reasons`
  (JSON list, children 0035) holds every pick, `reason_category` the FIRST
  (archive filter, exports and old callers key off it). `termination.check_closure`
  is the one validator the terminate endpoint uses: `reasons` (or a legacy single
  `reason_category`), each through `refusal()`, so one unavailable pick refuses
  the request; and Where / Who / When are required on every closure
  (`referral_where`, `referral_who` 1-200 characters trimmed; `referral_when` a
  date within 365 days of the agency's today). It answers 400 `{field: sentence}`
  for every failing field at once. Serializers give `reasons` (falling back to
  `[reason_category]`) and the three fields. The migration copies
  `reason_category` into `reasons` for old rows. **The record's social worker
  is emailed `case_closed` when someone else closes it** (active account only;
  case reference, who closed it and the date - never reasons, summary, where,
  who or any name); the bell's Archived line already reaches them as a Child line
  of their own record. Demo data: `seed_demo_data` closes four
  steady-cohort children last, through `termination.close` - the same function the
  terminate endpoint calls, so a seeded closure passed `check_closure` - two by their
  psychologist (an open reason: Sessions completed where open) and two by the ISA
  (Reunified with family, or Adoption finalized for an Adoption), spread over both
  social workers, dated 1-7 days after the child's latest activity, no emails, upcoming sessions cancelled; a
  slot with no qualifying child is skipped with a printed line
  (`children/tests/test_demo_closures.py`). `import_demo_data` fills reasons and where/who/when for fixture closures that
  lack them (`children/demo_closures.py`, fictional offices only).
- **A psychologist's closure needs a report on file** (owner, 21 Dec 2026,
  `termination.report_on_file(child, user)`, checked in `check_closure`, which
  `close()` calls with `user=by`): at least one `PsychologicalReport` for the
  child that the closing psychologist can SEE, through
  `accounts.scoping.hide_earlier_history_for` (the request form,
  `hide_earlier_history`, delegates to it - one copy of the carry-history rule),
  so with `assignee_sees_history` False a previous psychologist's report does not
  count. Refused as 400 `errors["report"]` = "Upload the psychological report
  before closing this case.", beside the other failing fields, nothing written.
  **Psychologist only**: the ISA and the RACC Officer (`CASE_OUTCOMES`) are
  untouched. `closure-reasons` answers `report_required` and `report_on_file`
  (`facts.report_on_file` too, for a psychologist); the dialog (`TerminateModal`)
  shows an amber alert with "Upload report" (the shared `UploadDrawer`),
  re-asks after the upload and keeps Terminate `aria-disabled` meanwhile. The
  seeder's reports are authored by the child's psychologist, so seeded closures
  pass it. Tests that close as a psychologist file one with
  `children/tests/payloads.file_report`. `test_report_before_closure.py`.
- **Terminating ends with an end dialog** (`useNotice`, owner 30 Sep 2026):
  "Case terminated", reading back the child and case number, the reason, the
  closing summary and the date - it was a toast, gone before anyone read it.

## The Pre-Assessment status (was "Move to Counseling")

Owner's request, 2 Nov 2026. The child's page had a "Move to Counseling" /
"Back to Pre-Assessment" button; it is gone. In its place, a STATUS, not a
button: "Pre-Assessment" with Not started / Started · Consent / In progress ·
<step> (step N of 6) / Completed, shown to every role.

- **It follows the wizard.** `PreAssessment.current_step` (clinical 0012,
  additive, `db_default`) is saved every time the psychologist moves to a
  step, forward or back (`saveStep` in `PreAssessment.jsx`, fire and forget,
  merging only `current_step`/`updated_at` back so a late reply cannot undo a
  completion). Resume lands on the stored step; no consent linked is always
  step 1. A completed pre-assessment refuses a step change.
- **`Child.pre_assessment_progress()`** works it out (literals, never an
  import of clinical; reads the prefetch, so `visible_pre_assessments` and the
  carry-history rule apply). An open row started AFTER the newest completed
  one is a live re-assessment and wins; an older open row is abandoned and
  reads Completed. On the child serializer, the child page and Monitoring
  rows; `utils/preAssessment.js` labels it. Pinned by
  `clinical/tests/test_pre_assessment_progress.py`.
- **The last step offers "Not yet — save and quit for now"** beside "Mark as
  completed": it saves the notes and `review`, keeps the pre-assessment in
  progress, and returns to the list with an end dialog.
- **The Counseling stage is gone** (owner, 2 Nov 2026: "this counseling
  logic will be fully removed" - the status comes from the tracker and
  nothing else). `case_status` keeps only `pre_assessment` and `terminated`;
  children 0032 moved every `counseling` row back (data step, noop reverse,
  choices-only `AlterField`, column kept) and `import_demo_data` upgrades an
  older fixture the same way. `advance-status` is deleted (404).
  `pre_assessment_status()` is four states - No Consent Yet, Not Yet
  Pre-Assessed, In Progress, Completed - and Completed is any completed
  pre-assessment; "Answered" is retired. The Dashboard and rail tiles are
  "Pre-assessed" (`by_pre_assessment`, `pre_assessed_per_psychologist`,
  counted by `pre_assessment_status()` so they agree with Records); the Pre-assessed tile's "N in progress" line also counts `reassessing` (a Completed child with a live re-assessment open, `live_open_pre_assessments`, 18 Dec 2026), so it agrees with Monitoring - the three buckets still sum to active; the
  Monitoring column is "Case type". Closure reasons no longer read the stage and
  were renamed to "Sessions ..." (see "Closing a case"). KEPT on purpose: the
  "Needs Counseling" result category. **The assistant's "by case stage"
  breakdown is removed too** (owner, same day): gone from `get_statistics`
  and its description, its follow-up chip dropped, and "case_stage" and its
  aliases now read as the plain total rather than a refusal; since 2 Dec
  2026 every role's "what you can ask" sentence (`_CAN_ASK`) drops "stage" too.
  Measured on
  the owner's PC on 3 Nov 2026, `ai_eval --feature chat` with qwen2.5:3b, 82
  runs each, same machine, only `tools.py` swapped: old description 6 wrong
  tool / 4 wrong argument / 4 rejected; new 5 / 3 / 2, plus one empty answer
  per role (not yet traced to its question). Within noise, so it stands. The
  "3/87" figure under "The chatbot" is from 30 Aug, on an older question set.
- **"In Pre-Assessment" on the psychologist's Dashboard** (owner, 15 Nov 2026).
  The tile that was "In counseling", then "Pre-assessed", reads "In
  Pre-Assessment" and counts active children whose pre-assessment is NOT
  finished (`not_started + in_progress + reassessing`; since 18 Dec 2026 a
  live re-assessment counts here, as Monitoring counts it), with the finished
  count in its hint (`completed - reassessing`, plus "N re-assessing"): on the "Pre-assessments waiting on someone" card (which
  the ISA sees too) and on the psychologist's rail tile. The SW's and ISA's
  rail tile and the team list still say "Pre-assessed" and count finished ones.
  All three read `preAssessmentCounts` in `utils/preAssessment.js`, never
  their own arithmetic. One rule since 19 Dec 2026: "not finished" is
  `Child.pre_assessment_progress().state !== 'completed'`
  (`paNotFinished(child)` in `utils/preAssessment.js`, read by the Records and
  Monitoring tiles; a Records row for a re-assessing psychologist's child shows
  Monitoring's label, `paRecordWord`, not "Completed"). The Dashboard card's
  three boxes and its "N open" all come from `preAssessmentCounts`; the
  dashboard's row counts `unassessed` and `pending_pre_assessments` are gone
  (the Agency Summary's `pending_pre_assessments` counted pre-assessment ROWS
  until 20 Dec 2026; it now counts ACTIVE children by the same rule,
  agency-wide, through `Child.pre_assessment_not_finished()` and
  `clinical.reports.count_pre_assessments_not_finished`, which the assistant's
  "pending pre-assessments" statistic also reads over the asker's own children
  and the carry-history rule. The census's `reassessing` bucket reads
  `pre_assessment_not_finished()` too, and `NotFinishedRuleTest` pins it equal
  to `pre_assessment_progress()["state"] != "completed"`, so the census, the
  Summary and the chatbot cannot drift). The team list
  and the Summary's table column say "pre-assessments": they count completed
  PreAssessment rows, not sessions.
  **The wizard's child picker follows the same rule** (20 Dec 2026): a Completed
  child with a live re-assessment is grouped, counted and badged "In Progress"
  (`paNotFinished`), and the Agency Summary's "Pending pre-assessments" is
  active children not finished, today, not bound to the date range. Selecting a
  child and which children are listed are unchanged.

## The pre-assessment tracker: times on each step

Owner's request, 5 Nov 2026: "transform it into a tracker - an automatic time
track on each step where he/she edited". The owner chose start, last edit and
done for every step, shown on the child's page, in the wizard and in
Monitoring.

- **`PreAssessmentStepTime`** (clinical 0014, one row per pre-assessment and
  step, unique) holds `started_at`, `last_edited_at` and `done_at`, stamped by
  the server's clock. Every write goes through `clinical/step_times.py`
  (`entered`, `edited`, `moved_past`, `finished`); started is never
  overwritten (Coalesce), done is set only on a FORWARD move (the most recent
  one) or by Mark as completed. Time spent is done minus started, elapsed not
  active.
- **What counts as an edit**: linking consent or the interview, a changed set
  of instruments, changed notes (Review), and a problem added while the
  requester's open pre-assessment sits on Presenting problems (the resume
  rule: the newest open row newer than the last completion). An unchanged
  value the wizard re-sends stamps nothing; nothing is stamped on a completed
  pre-assessment.
- **Nothing is invented.** Clinical 0015 backfilled only what was known: a
  consent start at `created_at`, and a Review done at `completed_at` with NO
  start. A step left before it had a row gets a done time and no start. With
  no start there is no time spent.
- **A step change is conditional on the step it was read at**
  (`perform_update` filters on `current_step`): a second tab's stale move is
  a 409, and the wizard re-reads the pre-assessment.
- **Shown**: `step_times` on the pre-assessment API; `steps` and
  `step_edited_at` in `Child.pre_assessment_progress()` (from the
  `visible_pre_assessments` prefetch, which now includes `step_times`, so the
  carry-history rule covers the times too); the "Pre-assessment tracker" card
  on the child's Overview tab (`components/PreAssessmentTracker.jsx`); a line
  under each wizard rail step (hidden under 480px, kept in the title) and a
  "Time on each step" list on Review; Monitoring's cell gets "edited ..." on a
  second line. Times through `formatStepMoment` / `formatDuration` in
  `utils/preAssessment.js`, 12-hour via `clock()`.
- Demo seeding creates no step times, so seeded pre-assessments show only the
  backfilled facts. `clinical/tests/test_pre_assessment_step_times.py`.

## What next after a pre-assessment

Owner's decisions, 20 Dec 2026. "Mark as completed" stays NON-terminal: the
case stays open. Afterwards the psychologist may, and may also skip, schedule a
follow-up (one session or a series) or use a shortcut to close the case.
Skipping leaves it open. Both the psychologist and the social worker (Staff,
own records only) book follow-ups.

- **The decision is recorded on the PreAssessment** (clinical 0014, additive,
  `db_default`): `outcome` ("" not recorded, `follow_up`, `closed`),
  `outcome_at`, `outcome_by`. The serializer exposes `outcome`,
  `outcome_label`, `outcome_at` and `outcome_by_name` read-only; **a client
  never writes them.** Only the server sets them (`clinical/outcome.py`, one
  conditional UPDATE each): a follow-up Appointment created with a
  `pre_assessment` sets `follow_up` when that pre-assessment is COMPLETED and
  has no outcome yet (never over `closed`; an in-progress one is untouched; a
  series sets it once; a dry run sets nothing), and a successful terminate sets
  `closed` on the child's newest COMPLETED pre-assessment, overwriting
  `follow_up`. Reopening a case changes no old pre-assessment.
- **A session's `pre_assessment` must be the same child's** on create, update
  and series: 400 "That pre-assessment is for a different child."
- **`POST /api/appointments/series/`** books `count` (2-12) sessions every
  `every_weeks` (1 or 2) weeks from `start`, in `TIME_ZONE` wall-clock time.
  Same access as a single booking (`_require_own_child`, so a SW's other
  workers' children are 403; a psychologist always books themselves, with the
  `own_calendar` waiver). **Each date goes through `booking.errors_for` one
  after the other inside one transaction**, so a date is judged against the
  ones already placed earlier in the series - the rule is not written a second
  time. `dry_run` answers `{sessions: [{start, ok, errors}]}` and rolls
  everything back. Committing books every date that passes and answers 201
  `{booked, skipped: [{start, errors}], custodian_text}`; a skipped date (leave,
  a clash, past, no referral) does not stop the others, and none bookable is
  400 "None of these dates can be booked." with the `sessions`. **The
  custodian is texted ONCE**, about the first booked session (the day-before
  reminders cover the rest, and the per-number daily SMS limit would be hit);
  `session_changed(BOOKED)` is called per session so each gets its invite.
  `scheduling/tests/test_series.py`, `clinical/tests/test_pre_assessment_outcome.py`.
- **The Review step also takes the psychological report** (21 Dec 2026,
  `PsychReportSection` in `PreAssessment.jsx`, the shared `UploadDrawer`): listed
  and uploadable there, optional for completing; enforced only at Terminate.
- **The screens**: a "Complete & schedule follow-up" button beside "Mark as
  completed" on the last pre-assessment step; after completing, an optional
  panel (skip allowed) to book one session or a series, using
  `/availability/month/` and `/slots` and the series dry run for the preview,
  or to close the case; and "Book the next session" offered after a Session or
  Follow-up is marked completed on the calendar.

## Reopening a case

Owner's decisions, 20 Dec 2026 (`ChildViewSet.reopen`, `POST /api/children/<id>/reopen/`).
Terminating leaves `assigned_psychologist` on the record, so on a closed case it
is the psychologist who had it. Reopening still clears it (nothing but
acceptance writes it) but now ASKS that psychologist again.

- **Who may reopen is unchanged**: the record's SW, the RACC Officer and the ISA
  anything, the 30 Sep intake takeover by typed name stays, psychologists get 403.
- **Body (all optional)**: `ask_psychologist` (default true), `preferred_start`,
  `preferred_duration`. The two preferred_* fields use the SAME functions as the
  child payload (`check_preferred_start` / `check_preferred_duration` in
  `children/serializers.py`) and a bad one is 400 `{field: sentence}` before
  anything changes. They are ignored when nobody is asked.
- **Asked** = `assignment.request_assignment(child, previous, by=...)` when
  `ask_psychologist` and the previous holder is an ACTIVE psychologist: the
  usual `case_request` email, bell line and text. The answer carries
  `psychologist_asked` ({id, name} or null) and `not_asked_reason` ("",
  `declined_by_user`, `none`, `inactive`).
- **The bell line** goes to the previous SW on a takeover; otherwise to the
  record's active SW when somebody else (the RACC Officer or the ISA) reopened it; otherwise nobody.
  It never goes to the psychologist (they have the request). The email
  `case_reopened` (Staff, case reference, who, when, no name) goes to that SW
  in the second case; a takeover keeps `case_taken_over`.
- **`previous_psychologist`** ({id, name}) is on the child serializer for a
  closed record, to the roles that see requests (SWs, the RACC Officer, the ISA),
  so the dialog can name them.

## Notices about reports and sessions

Owner's decisions, 20 Dec 2026. Reports half (backend):

- **`report_filed` email** (Staff kind, `accounts/email_notifications.py`,
  catalogue entry before `child_sessions`): sent from
  `PsychologicalReportViewSet.perform_create` to the child's social worker when
  active and not the uploader. Case reference, who filed it and when only - no
  file name, findings or child name. Button is `OPEN_NACC` with `for=`.
  Alongside it a second `ActivityLog` line (Created, `PsychologicalReport`)
  is addressed to the SW, because a Staff feed shows only Child, Assignment and
  CaseStudy lines of their records plus lines addressed to them, so the
  psychologist's own line never reached them.
- **Read receipts**: `clinical.ReportView` (clinical 0015), one row per
  (report, user), written by `_record_view` when a user successfully fetches
  the report's `/download/` (not on a missing file) or `/text/`. One conditional
  `UPDATE` with `F("views") + 1`, create only when no row; never raises. A user
  who cannot see the report gets 404 before anything is written. The uploader's
  opens are stored too. The report serializer's `seen_by` lists every OTHER
  opener, first view first: `{user_id, name (entered_name), role ("SW", "ISA",
  "Psychologist"), first_viewed_at, last_viewed_at}`; the viewset prefetches
  `views__user__role`.
- **Preview before filing**: `POST /report-files/check/` also returns
  `preview_text` - the `## `-headed text of a `.docx`, cut to `PREVIEW_CHARS`
  (20,000), empty for a PDF (the browser shows the chosen file) and for an
  unreadable one. Nothing is stored.
- Tests: `clinical/tests/test_report_notice_and_receipts.py`.

Sessions half (backend, owner's decisions, 20 Dec 2026). **A session nobody
marked is FLAGGED, never marked as a no-show**:

- **Unmarked** is `status=scheduled` and start + `duration_minutes` + 30
  minutes <= now (`scheduling/unmarked.py`, `GRACE`; `Appointment.unmarked_flagged_at`,
  scheduling 0009, exposed read-only by `AppointmentSerializer`). The end is
  worked out in Python from a start-only database filter: integer-times-duration
  arithmetic is not portable to SQLite.
- **`flag_unmarked_sessions()`** claims each unflagged session with a conditional
  UPDATE (so two sweeps tell nobody twice). Ones that ENDED within 48 hours
  (`NOTIFY_WITHIN`) tell the psychologist and the child's social worker (bell line
  with the new `ActivityLog.FLAGGED` action - activity 0011, choices only - whose
  label is the whole sentence, "Session on Wed 21 Oct, 12:00 PM for case C-0042 is
  not marked - was it held?" / "... is not marked yet"; plus the emails
  `session_unmarked` for psychologists and `child_session_unmarked` for SWs, case
  reference and times only). Older ones are flagged in bulk and nobody is told: the
  demo data has months of past sessions. Runs from `email_notifications.maybe_sweep`
  (the activity feed's once-a-minute hook), from `send_session_reminders` and from
  `manage.py flag_unmarked_sessions [--dry-run]`. The ISA and the custodian are
  not told.
- **Care gaps** (`clinical/care_gaps.py`): `session_unmarked` for the psychologist
  (`compute_alerts(..., sessions=True)`, which only `alerts_for` turns on for a
  psychologist - the ISA reads the same function without it) and for the social
  worker; one per child, the count and the oldest day. `repeated_no_show` (SW
  only): the child's last two past non-cancelled sessions are both no-shows.
  Both are "kept in the list" in `test_case_brief`'s decision test, not said in a
  case row or a next step.
- **A no-show marked by someone else** (`_set_status`, only on a change INTO
  no-show): the SW gets a bell line (`FLAGGED`), the email `child_no_show` and the
  text `no_show_sw` (new catalogue entry, one a day per appointment, to their own
  verified number; case reference and time); the psychologist gets the email
  `session_no_show` only when somebody else (the ISA) marked it. Nobody is told
  of their own act.
- **Social worker's day-before email** (`send_session_reminders`, kind
  `sessions_tomorrow`): one email to each ACTIVE social worker listing tomorrow's
  scheduled sessions for children in their own records, sorted by time (case
  reference, time, psychologist's name, purpose). `scheduling.SwReminder`
  (social worker, day, unique) is claimed before the email is built, so a second
  run sends nothing; no sessions, no email and no claim. Psychologist reminders are
  unchanged.
- **Catalogue**: new psychologist kinds `session_unmarked`, `session_no_show`; new
  Staff kinds `child_session_unmarked`, `child_no_show`, `sessions_tomorrow` (one
  key serves one role, so each has its own). Opt-outs by key, as always.
- Tests: `scheduling/tests/test_unmarked_sessions.py`.

## Interview templates by upload

The Clinical interview step (pre-assessment step 3) has **Upload a template**:
a Word or PDF interview form is read by `clinical/form_import.py` (on top of
the report reader in `clinical/services.py`) into a DRAFT — headings become
sections, lines under them questions, `Label: ____` short text — and nothing
is saved until the psychologist reviews it and saves through the ordinary
`POST /form-templates/`, attestation included. Measured on the agency's own
`docs/agency-forms/Pre-assessment.docx`: 19 sections, 80 questions, both
questionnaires. Answers are keyed by question wording, so a repeated question
gets "(2)" rather than sharing an answer. `.doc` is refused with what to do.

## The custodian and their texts

Owner's decision, 29 Sep 2026: no previous custodian is held any more. The
record form's second step is **Present Environment** (was "Address"; the
address logic is unchanged) and asks who the child lives with now - the
**Custodian** - with a **Contact Number** beside it. Rules in
`children/custodian.py`, wording in `accounts/sms_notifications.py` section 4.

- **The field was renamed in code only**: `custodian_name` with
  `db_column="surrendered_by"`, a state-only migration (children 0028). A real
  column rename is the 0020 trap - a release still serving during the deploy
  would 500 on every child query. Keep the `db_column`.
- **0028 cleared the old pick-list values** (Social Worker, Police, Relatives):
  they said who SURRENDERED the child, never who they live with. Typed names
  were kept - the owner's word is they are mostly the present custodian.
  Nothing invents a custodian for a real record; demo data gets one from
  `children/demo_custodians.py`, called by `seed_demo_data` and
  `import_demo_data` only.
- **A custodian is texted with consent and a number - no code** (owner,
  2 Nov 2026; until then a one-time code the custodian read back had to
  confirm the number). `texts_allowed()` is number + consent + an open case.
  The SW ticks that the custodian agreed in person (recorded with who and
  when); saving a FRESH agreement - consent newly on, or a new number, or a
  new custodian ticked again - texts that number `custodian_consent` once
  ("This number will now get appointment texts ... Not you? Tell the RACCO I
  office.", `custodian.is_fresh_agreement`, `ChildViewSet._tell_custodian`),
  and the save's end dialog says so (`custodian_consent_text`). That text is
  what now catches a mistyped number - the form asks the SW to have the
  custodian check it arrived; the code used to. One a day per number and
  child, so a re-tick the same day sends nothing and says nothing. The code
  endpoint, `send_code`/`confirm_code` and the `custodian_code` text are gone;
  the `CustodianContactCheck` table and `custodian_contact_verified_at` stay,
  unused. A different custodian or number clears consent unless given again
  in the same save. **Consent follows the person and number it was given
  for** (`_consentFor`): change either and it is off, put both back and it is
  on again - it used to go off for good on one stray keystroke, and the save
  withdrew it. A psychologist cannot change any of it, except that
  moving the case to a type that asks for no custodian takes the custodian -
  number, consent and all - with it, whoever moves it.
- **Five texts, no child's name**: booked, the day-before reminder (the
  existing `send_session_reminders` job, one `CustodianReminder` per
  appointment), moved, cancelled before it happens, and missed (a no-show
  recorded the same day only - "today's appointment" written up late would be
  wrong). The owner means to revise the wording: it is one table,
  `CUSTODIAN_TEXTS`, and `test_custodian.py` holds every entry to one GSM-7
  segment that does not start with TEST.
- **Demo custodians have no contact numbers**, on purpose: an invented mobile
  is somebody's real handset, and the hosted demo could text it. The import
  drops any number a local copy recorded, for the same reason.

## Names on the schedule

Owner's decision, 24 Sep 2026, in `scheduling/visibility.py`: on the calendar
a social worker sees the name of a child **in their own records** and every
other appointment as **"C-0042 · Ref. E. Pascua"** - the record's SW.
Administrators, the RACC Officer and psychologists see names
(`shows_name` reads `SEES_EVERY_RECORD`, the psychologist, or `works_record`).
(It first followed whoever filed the child's latest referral; the backfill made
the two agree on the day it switched to the record.)

- **The case reference is not decoration.** The literal request was "only the
  referring staff's name"; one worker's fifteen children would then be fifteen
  identical chips, and cancelling one would be a guess.
- **Applied where data leaves the server**, not in the screen: the
  appointments API (`child_name` is null, `name_hidden` true), the assistant's
  schedule answers, and the booking refusal that used to name the other child
  in the slot. A name the screen hides is still in the response.
- **Every screen that shows a schedule row goes through `scheduleName()`**
  (`utils/child.js`): the calendar, the Today card, the left rail's "Needs you
  today". The rail read `child_name` directly and showed staff a blank row for
  every masked child - `child_name` is null there by design, so a screen that
  reads it raw is the bug.

## Confirmations

- **Every save asks "Are you sure you want to proceed?"** through one hook,
  `useConfirm()` in `context/ConfirmContext.jsx`. Use it for any new write
  rather than another ConfirmDialog and `open` flag. Destructive actions keep
  their own dialogs, which ask for a reason or a typed name.
- It resolves `true` outside its provider on purpose - a save that silently
  never happens is worse than one that happens unasked. The provider wraps the
  router in `App.jsx`, so every screen, sign-up and the child survey are inside.
- The record form also asks before closing with unsaved input; a new record's
  draft is flushed and kept, an edit's changes are discarded only on "Discard".

## The header search (Ctrl K)

Owner's request, 11 Oct 2026: the box in the header finds AND does
(`components/GlobalSearch.jsx`, matching in `utils/search.js`).

- **A child is found by what intake remembers**: name in any word order,
  case number, custodian, barangay/municipality/province, birth year or date
  (2015, 2015-03-02, 03/02/2015), case type, psychologist, social worker.
  Accents and ñ do not count, "Ma." is also Maria. A match outside the name
  says where it was found. Never add medical notes, the referral reason or
  contact numbers to what is matched: the box finds a child, it does not read
  the file.
- **Only from `/children/`**, which the server already scopes - nothing here
  may widen what an account sees. Fetched each time the box opens, so a child
  added since is found.
- **Quick actions on a child** (right arrow, or the row's arrow): Open record,
  Book a session (only with a case referral), Upload (a referral for
  SW/RACC Officer/ISA, a report for the child's psychologist), Edit record - through the
  links the screens already read (`?book=1&child=`, `?upload=1&child=`), plus
  Records' `?edit=<id>`, which opens the form only where `canEditRecord`
  allows. Same rules as the screens; the server checks again.
- **Before typing**: Recent (ids only in sessionStorage, names from the
  current list, cleared by logout - office computers are shared), Needs you
  (from the list already fetched, and `useCensus`'s pending counts; for the ISA,
  the Officer and Staff it reads `needsAttention`, the Records Status rule, since
  19 Dec 2026), and the
  role's actions.
- **The header pill IS the input** (owner, 11 Oct 2026): no second box opens,
  and the results drop down under it. It was a button that opened a panel with
  its own field, so the first one looked like a box and acted like a link.
  The pill carries the focus ring (`.racco-chrome-search` in index.css),
  because index.css gives every focused input a small-radius ring that would
  square off the pill - white at 40%, since `--shadow-focus` is a pale blue
  that vanishes on the navy. Clicks inside the panel keep focus in the input
  (`mousedown` preventDefault), so the arrow keys keep working after a click.
  Closing for any reason - Esc, a choice, a click or Tab away, another header
  popover opening - clears the text.
- **A press anywhere on the pill opens it**, the Ctrl K chip and the icon
  included, also when the field kept focus with the panel shut (the browser's
  back button leaves it so). The click-outside listener reads `composedPath()`:
  the chip unmounts during its own mousedown, and `contains(e.target)` then
  called the press "outside" and shut the panel the same instant. Tabbing onto
  the bar does not open the panel - typing, the down arrow or Ctrl K do - so a
  keyboard pass through the header neither flashes the panel nor refetches the
  roster.
- **Tab and Shift+Tab are read on the input's keydown**, not as a blur: with
  nothing focusable before the bar, Shift+Tab leaves the page with a null
  `relatedTarget`, which a blur handler cannot tell from a click. Nothing in
  the panel is a tab stop - a row focused there answered neither Esc nor the
  arrows. The rows are `role="option"` divs under a `listbox`, the highlight
  is announced through `aria-activedescendant`, and axe-core is clean on the
  open panel; buttons inside the options fail `nested-interactive`.
- **The highlight follows the pointer only when it MOVES** (`pointerAt`). A
  list scrolling or refilling under a resting pointer fires `mouseenter` on
  whatever slid beneath it and used to pull the highlight off the row the keys
  had reached. The cursor clamp is a functional update for the same family of
  reason: from the foot of a long list, the next letter left the highlight on
  the new list's last row instead of its first.
- **Ctrl/Cmd+K is the plain chord only**, and does nothing while a modal
  drawer or dialog is up (`aria-modal`): the panel would open under the scrim
  and take the focus out of it. The header tabs give up width (36px at the
  least) below 1180 instead of running under the pill and the bell, where the
  first tab sat over the clear button.
- **The bar is an inch (96px) longer than it was** (owner, 12 Oct 2026;
  `searchBarWidth` in `LayoutContext.jsx`): 306 under 1180, 364 to 1399, 416
  from 1400, against 210 / 268 / 320. The header tabs shrink to make the room,
  down to their 36px minimum, and the results panel (340 / 430) stays wider than
  the bar. Only under 842 (the "More" button) is there not room for all of it:
  there the bar takes what is spare and never less than before, and the full
  inch is in from 842. It never gets shorter as the window grows.
  **The account's name and role wait for 1280 in the header** (`identityOn`, it
  was 1080): they cost 151px, and at 1080 they left no room for the inch, so the
  bar snapped 96px shorter as the window grew past 1079 and was barely longer
  than before until 1244. The rail's own account card names the user from 1080,
  so nothing goes unsaid, and 1280 also leaves the tabs their room for a
  26-character first name. Sized against the ISA, whose role label is the
  widest, with 30px in hand; a control added to the header means measuring again.
- **The pending count on a tab hangs off the icon's corner from the tab's OWN
  width** (`right: max(2px, calc(50% - 23px))`, `AppHeader.jsx`). It was worked
  out from `layout.tabWidth`, but the strip shrinks the tabs below that, and a
  badge placed for the wider tab lay over most of the icon. A percentage follows
  the real width; the 2px floor keeps even three digits inside a 36px tab.

## The ISA's admin console

Built 14 Oct 2026, at the top of the ISA's Dashboard (`pages/dashboard/AdminConsole.jsx`,
mounted for the Administrator alone). The ISA is the agency's IT support, not
the Head of Office, so it answers three questions in this order: who is waiting
on me, is anything broken, who has access to what. The figures, team, care gaps
and census stay underneath, as they were.

- **One request feeds all of it**: `GET /api/admin/overview/`
  (`accounts/admin_overview.py`, Administrator only: 403 for Staff, the RACC
  Officer and Psychologists, 401 when not signed in),
  made when the console opens and again on Refresh ("Last checked N min ago").
  Nobody else's Dashboard mounts it, so nobody else ever sends the request. A
  failed first load is an error line with "Try again", never a blank card; a
  failed refresh keeps what was on screen and says so. A re-read after a write
  (the footer's transfer and assistant switch, `load({ fresh: true })`) never
  reuses a request sent before it, because that reply may still carry the old
  picture, and an older answer never overwrites a newer one (each call takes the
  next sequence number and only the latest may write); a plain Refresh may
  still join a request that is already out. The only other calls are the three
  Test buttons and what the footer's actions do (below).
- **Where each queue's number comes from.** Counts are exact; the rows under a
  tile are cut to ten, longest-waiting first (lockouts, newest first).
  - *Access requests* was removed on 16 Dec 2026 with the queue itself
    (see "Getting an account").
  - *Sign-in lockouts*: the line `LoginView._register_failure` writes, last 24
    hours. The lock itself lives in the per-process cache and nothing durable
    says who is locked right now, so the log is the only record. It counts
    lockout EVENTS: one email locked twice is two. The line is picked out by
    how it was written (SECURITY, action Updated, nobody signed in, no
    entity id, and the whole sentence), never by its first words alone: an
    access request is also written with nobody signed in, and its label opens
    with a name the applicant typed, which was once enough to add a lockout
    for "Login locked for ..." as a first name. The name shown is the typed one
    only if it is an email address (`readable_sign_in_name`, used when the line
    is written AND when it is read, for older lines); anything else, a password
    included, reads "an unrecognised sign-in name". "Is an address" means
    letters, digits and the few marks an address uses, an at sign and a dotted
    host of letters, digits and hyphens: the first version accepted anything
    around an @ and a dot, which kept "p@ss.word!" and "me@x.ph;DROP". A
    password that is shaped exactly like an address ("Summer2024@home.net")
    cannot be told from one and is still kept; that residual is accepted.
    Activity 0009 rewrote the lines written before this to the same rule (its
    own frozen copy of the pattern), so the audit feed, which shows the stored
    label, stops carrying them as well; it cannot be undone. **A lock on a whole
    address is its own line** (`lockout.ADDRESS_LOCK_LABEL`, written when
    `register_failure` reports "address" among the locks it set): after 20
    failures from one address, everyone behind it is refused for 15 minutes,
    the ISA included, and it used to be recorded as the lock of whichever name
    was typed twentieth. It names no address and no name, is picked out by its
    whole sentence, and counts here ("Every sign-in from one address"). The
    tile's hint names the latest lockout instead of repeating the count.
  - *Temp passwords unchanged*: active accounts still on `must_change_password`.
    The issue date is the newest create, reset or reactivation in the log, the
    last two found by `ActivityLog.kind`; one issued before they were
    told apart from an ordinary edit (`UserViewSet._log`) reads "issue date not
    recorded".
  - *Psychologist requests stuck*: a PENDING `AssignmentRequest` asked
    `ASSIGNMENT_ANSWER_DAYS` (7) or more days ago on an active child, plus
    active children with no psychologist whose latest request was declined.
  - *No social worker yet*: active children with no `social_worker`, which only
    the ISA and the RACC Officer can open (the hint says so; empty, it reads
    "Every active record has a social worker").
  - *Held by an unavailable account* (the key is still `archived_holder`):
    active children whose social worker OR assigned psychologist has an
    account that is not active (archiving never moves records, and a
    psychologist's caseload strands exactly as a social worker's does: nine
    children once sat with an archived psychologist, in no queue, and the
    Workload total came out nine short), or whose social worker is an active
    account that is no longer a social worker (a promoted worker's closed
    record, reopened in place, comes back to them). The row names which holder
    is gone and why ("(inactive)", "(no longer a social worker)"); a child with
    both gone is one row. Empty, the hint reads "No record is held by an
    unavailable account".
  - *Names to fix*: a U+FFFD in an account's name, the Latin-1 form body
    problem under "One child, one record"; the ISA retypes it in Users. Child
    records are NOT listed: a record's name cannot be changed once it exists
    (`ChildSerializer.validate`, for everyone), so a row would open a form that
    cannot fix it and the queue could never empty.
  - *Possible duplicates*: groups of records with the same first name, last name
    and birth date, by the rule `children/duplicates.py` already refuses on. The
    row's Open searches Records for the LAST NAME: Records matches a plain
    substring of the full name, and two records of one child can differ in the
    middle name. The rule counts closed records, and Records opens on its Active
    tab, so the link also carries `status=all` (Children.jsx reads `status` as
    the page opens and whenever the address changes to one) and the row marks a
    closed record "(closed)". The last name is sent composed (NFC) with single
    spaces, and Records folds both sides the same way, so a name stored
    decomposed or with a doubled space is found as well.
  The rows are laid out here by queue key, four to a row, not by the server's
  `group`: that puts "stuck requests" with the records, and the approved picture
  has it with the people.
- **Sign-ins come from the activity log**, which has a line for every door;
  `last_login` was stamped by the Google door alone, so Users said "Never" for
  a colleague the console listed as signed in today. Since 15 Oct 2026 the
  password door stamps it too (`SIMPLE_JWT UPDATE_LAST_LOGIN`) and accounts
  0015 brought earlier sign-ins up to date from the log. "Signed in today" is
  today in `TIME_ZONE`; "dormant" is an account more than 30 days old with no
  sign-in line in the last 30 (never having signed in counts).
- **How the version is found.** The API's commit is `RENDER_GIT_COMMIT`, else
  the checkout's `.git`, else unknown; "up since" and the checkout's commit
  (`BOOT_COMMIT`) are taken when the module is imported
  (`AccountsConfig.ready()`), not at the first request. Read per request, the
  commit followed every `git commit` made while a development server kept
  running the old code, and the row said the two halves differed. The web build's
  is baked in by `vite.config.js` (`VITE_WEB_COMMIT`: `RENDER_GIT_COMMIT`, else
  `git rev-parse --short=7 HEAD`, else "unknown"). When both are known and
  differ the row turns amber, "The two halves differ - one is still deploying":
  the two services deploy independently off one push (see "A push is not a
  deploy"). An unknown commit proves nothing and never raises it.
- **Health rows**: server (a timed `SELECT 1`), version, text messages, email,
  assistant, file storage; each status is also named in words beside the title.
  SMS is "off" when `SMS_PROVIDER` is `console` (it is never unset). The row
  says "unconfirmed", not "refused": a refused reminder deletes its row so the
  next run retries, so no refusal count exists to show. **The Test buttons**:
  text messages asks the gateway to check the key and balance (spends nothing);
  email sends a REAL message, so it asks first, "Send a test email to <your
  address>?"; assistant asks `/api/assistant/model-health/`. The answer sits under
  the row, and "not set up" reads as a plain statement, not as a failure. A
  test that ran and FAILED turns its row to "Needs a look" (and the card's chip)
  until it is run again; one that could not run, a timeout or a 403, proves
  nothing and leaves the row alone. A Test button is `aria-disabled` while it
  runs, never `disabled`, or the keyboard focus falls to the top of the page.
- **The email row counts the last 24 hours** from `accounts.EmailDelivery`
  (one row per `children.notifications._post` outcome: Gmail sent, Brevo sent,
  fell back to Brevo, failed). It stores NO address, subject, text or code,
  only the kind of message, transport and outcome, and is pruned at 30 days
  with the send records. Amber when any fell back or failed, red when every
  send failed; no sends, no count. Each outcome and each sign-up or sign-in
  request that mails nothing also writes one server log line saying why.
- **Workload** lists a deactivated psychologist or social worker for as long as
  active children are still assigned to them, marked "(inactive)" in amber, so
  the "children in care" total counts everyone the records say is in care. Both
  lists run heaviest first (a psychologist's open requests count with the load,
  as the bar draws it), then by name. The console still lists social workers
  by role; the casework desk's Workload lists every account that holds an
  active record, whatever its role is now, marked "(not a social worker)" when
  it cannot be given more.
- **The people card counts Officers** ("RACC Officer", "RACC Officers", from
  `Role.NAMES`; `ROLE_CHIP` in `AdminConsole.jsx`), and the console's
  Transfer drawer and tiles are the casework desk's own parts: see "The RACC
  Officer". The ISA's console differs from before the desk was lifted out of
  it by the Officer's chip and avatar tone only.
- **A role change is one line in the log**, not two (`UserViewSet.perform_update`):
  the serializer writes the line that names both roles, and the ordinary
  "edited the account" line is written only when something besides the role
  changed in the same save. The edit form resends every field, so this
  compares what the save changed rather than what it sent.
- **Times**: queue rows and health lines ("Locked today at 3:37 PM", "newest file
  Sep 30 at 3:37 AM") are worded by the server in `TIME_ZONE`, as all server
  prose is (see "Times on screen"); the security log, "up since" and "Signed in
  today" are formatted by the browser, but since 20 Dec 2026 through the
  agency-zone helpers (`utils/agencyTime.js`), so the two sets agree in any
  browser zone.
- **The screen**: a queue's rows open in place under the ROW of tiles the tapped
  tile is in (two to a row on a narrow pane, so not always under the whole
  group), right after it in the tab order; Escape closes the list and returns
  the focus to its tile. Refresh and Try again are `aria-disabled` while they
  load, never `disabled`, for the Test buttons' reason. While the first answer
  is awaited the four cards below the queues are placeholders of about their
  height, so the figures and the care gaps do not start at the top and jump a
  screenful when it arrives. Tiles go four to a row from a 680 px pane and the
  card pairs side by side from 740 (a 1280 window has a 692 px pane, a 1366 one
  778; the owner's pictures are 1440 and 1100, which are unchanged). The
  console has no "Review access" button any more.
- **The footer holds every admin action** (owner, 15 Oct 2026: it carried only
  three, and he named the rest; `pages/dashboard/ConsoleActions.jsx`). Accounts:
  Add user, Reset a
  password, Transfer records. System: Send test text, Assistant: On/Off, Agency
  details, Settings. Outlined small buttons that wrap in whatever pane there is
  (checked at 1440, 1280, 1100, 820, 390 and 320; the group labels sit level
  with the FIRST row of their buttons, not centred on the group, so at 1280,
  where each group wraps onto a second line, "Accounts" and "System" stay with
  the line they name), **all seven outlined** as in
  the approved picture. Drawn once the overview has
  answered, and also when it FAILED - a console that failed to load is when Add
  user and Settings are still wanted - but not while the first answer is
  awaited: the placeholder tiles are shorter than the real ones (a real tile is
  96px with one-line text and 129px with the two-line label and hint that an
  all-clear agency or a phone gives), so a footer drawn at once slid tens of
  pixels down under the pointer as the tiles arrived, and a press aimed at one
  button landed on another thing. Four go to another page (Add
  user, Agency details, Settings, and Reset a password once it has been told
  whose); Transfer records, Send test text and Assistant finish here. One that
  is working is `aria-disabled`, never `disabled`, for the Test buttons' reason.
  - *Reset a password* opens a picker (the shared `Modal`) of ACTIVE accounts
    other than the ISA's own - the new password would end their own session -
    from `GET /users/`; the search box has the focus, the arrow keys move
    between rows. Under 420px the role drops under the email
    (`.racco-pick-role`, `!important` because the element's inline style says
    flex none and right-aligned, which a plain rule cannot beat): beside the
    name, at 320, it left the name a few letters wide and a row 180px tall.
    Picking one goes to `/users?reset=<id>`, and that is all the
    console does: Users asks the same question the drawer's Temporary password
    button asks and shows the one-time password in its own dialog. **The
    password is never on the console.**
  - *Transfer records* is a `Drawer` over `POST /api/children/transfer/` (see
    "Each social worker's own records"; since 2 Dec 2026 it is its own file,
    `pages/dashboard/TransferDrawer.jsx`, shared with the casework desk). From
    lists the accounts holding an active record, a deactivated account first
    and marked "(inactive)", an active one that is no longer a social worker
    "(not a social worker)", with their count; To lists ACTIVE social workers
    other than From; the checklist of From's active records is all ticked
    until the ISA unticks ("Select all / none"). Both lists are read when the
    drawer opens (`GET /social-workers/` and `GET /children/`, which the ISA
    and the Officer may both read; no longer `GET /users/`, which is IT's),
    not taken from the overview:
    the overview's workload is as of the last check, and the checklist needs
    the rows anyway, so the counts beside the names are counted from the very
    list that is ticked and cannot disagree with it. Every count the drawer
    prints has its thousands separator (`num()`: "1,200", not "1200" in one
    place and "1,200" in the next). The closed From select holds about 26
    characters at 320px, so a long name still clips its "records"; the count
    is repeated in the checklist header below it and the open list is whole,
    which is why the line was shortened ("active" dropped) and not given a
    second row, which a native select cannot do. "Move N records" asks
    first, then an end dialog reads back how many moved and to whom; the
    console is read again (the archived-holder tile and Workload follow) and so
    is the activity feed. A 409 shows the server's sentence, reads the list again
    and keeps ticked what is still the holder's to move; nothing moved. A 400
    reads it again too: the receiver may have been deactivated since the drawer
    opened, and without it that worker stayed picked and offered, and every
    retry said the same thing. The refusal is scrolled into view
    (`scrollIntoView`): it is drawn at the top of the same scrolling box as the
    checklist, and with the box scrolled it was off screen while the list
    quietly lost a row. **One move takes at most 1,000 records** (the server's
    rule): for a holder with more, the first 1,000 are ticked, Select all means
    those, the rest cannot be ticked, and a line says to open it again for the
    rest. The fields lock only once the request is out, not while the question
    is up.
  - *Send test text* asks first (it costs a credit), then calls the same
    `POST /sms-test/` as Settings; the answer is the end dialog. With no gateway
    (`SMS_PROVIDER` console, the local copy) the server logs the text and answers
    ok, so the dialog says "written to the log", not "sent". An ISA with no
    verified number is told so and offered "Open my profile" (`/profile`).
  - *Assistant: On/Off* reads the overview's `assistant` health row (status
    "off" is off; unknown until the overview answers - which, since the footer
    is drawn only once there are tiles or an error, means the load FAILED - and
    the button then says "on/off", is `aria-disabled` and, when pressed, says in
    a toast that the console has not loaded and to press Try again: a reason in
    a `title` alone is never seen on a keyboard or a phone). **The label carries the state and there is no
    `aria-pressed`**: a toggle button's name must not change with its state, so
    both would have a screen reader say it twice. The confirmation
    is `assistantSwitchConfirm()` in `utils/assistantSwitch.js`, **the one place
    Settings and the console take their wording from** - two copies would drift,
    and the one that drifts is the one that asks for less. It PUTs only
    `{enabled}` to `/assistant/settings/` (Settings sends the whole form), then
    reads the console again so the health row and the button agree, and ends
    with a dialog saying what is now on or off for everyone (a toast was gone
    before anyone read that the chat panel had stopped); a failure toasts the
    server's words and leaves the label alone.
  - *Agency details* goes to `/settings?section=agency`: once the card has
    loaded, Settings brings it into view and puts the cursor in its first field,
    then clears the parameter. No second form.
  - **A screen opens at its top** (`Shell` in `App.jsx`, a layout effect on the
    PATH): every route renders its own Shell but React reuses the one element
    across them, so `<main>` kept the previous screen's scroll and a button at the
    foot of the Dashboard opened Settings 400 to 900px down, with its header
    scrolled away (the sidebar's links did the same). An address that only gains
    a parameter (`?tab=`, `?edit=`) is the same screen and keeps its place.
- **Dropped from the picture on purpose**: the "Last 24 hours" strip (server
  errors, texts refused, failed uploads) and "What changed" - nothing counts
  server errors or failed uploads, and a refusal leaves no row. A number with no
  source is worse than no number.
- **What it never shows**: any record's text (remarks,
  reports, referral summaries), what the assistant wrote, a custodian's name or
  number, or the reason a psychologist gave for declining a request (the stuck
  queue says who declined and how long ago; the ISA reads why on the child's
  record). A child is named only where a queue has to say which record to open.
  The security log says WHO had the assistant read WHICH child's record (job
  type and case number, the same facts as the child's Assistant log tab), never
  the text: the query names its columns and never loads `output_text`.
  `test_admin_overview.py` plants a sentinel in each kind of text and searches
  the whole response for it.
- **The security log** is the last 7 days, 30 at most: SECURITY and USER audit
  rows plus assistant reads. **A line's meaning is never read out of its
  words.** The label opens with a person's name, anyone may sign up under any
  name, and a name such as "Evil — access approved as Administrator (asked for:
  Administrator)" once produced an approval line (green icon, "System" as the
  actor) from a stranger's sign-up. So the three kinds a stranger or any
  signed-in account can write are picked out by how they were written
  (`_EXPORT`, `_LOCKOUT` with `_ADDRESS_LOCKOUT`, `_REQUEST` in
  `admin_overview.py`), and the updates
  only an administrator makes carry `ActivityLog.kind` (`approval`, `decline`,
  `role`, `reset`, `reactivate`; activity 0008, `db_default=""` so the release
  still serving during a deploy can insert). The code that writes such a line
  passes the kind to `log_activity`; a new writer that does not is read as an
  ordinary edit, which is the safe way to be wrong. The words after the name
  are searched from the END of the label only to take the facts out of them
  (which role, asked for what). Lines written before the column existed have no
  kind and are told apart by their action alone: they read as an edit, a
  deactivation or a creation, with their own words after.
- **One kind cannot take the whole log.** Exports, lockouts, requests AND the
  assistant's reads show their newest five each (`BULK_CAP`), and the
  response's `security_log_more` says how many were left out ("and 35 more
  exports not shown", "and 35 more assistant reads not shown"); the screen
  prints those lines under the log. Thirty exports from one psychologist used
  to leave nothing else in the log, and so did forty briefs: the reads were
  the one kind left uncapped, and an ordinary week of one psychologist's work
  pushed the ISA's own approval, reset and role change out of the thirty rows
  with nothing to say so. A survey checked answer by answer is one line, and is
  counted as one. When the thirty-line cut itself drops anything, the log says
  "and N older events not shown" (kind `older`), so a quiet log is never
  mistaken for a complete one. The export note is also throttled per account
  (`exports`, `EXPORT_LOG_RATE`, 20 an hour; off under test, patched in by the
  test that needs it). A job type added to `ACCESS_LOGGED_JOB_TYPES` needs a
  sentence in `_READ_WORDS`; one without still shows as "read a record", and
  `test_every_logged_job_type_has_its_words` fails until it has its own.
- **Exports are logged by the screen, and that is a log of honest use, not a
  control.** The Records list and the result entries are built in the browser
  from the rows already on screen, so the server cannot know a file was made
  unless the browser says so: after the file is saved it fires
  `POST /api/children/exported/` (`{rows}`, and `what: "results"` from Results
  & Reports), fire and forget, never blocking the export. Anyone can skip the call
  or copy the list off the screen. `what` is a closed list, so a caller cannot
  write its own sentence into the trail, and `rows` is a whole number up to a
  million (as digits, at most seven of them: a longer string made Python raise
  and the endpoint answer 500). The Agency Summary's CSV is built by the
  server, counts only, and is not logged. The new activity action `exported`
  (activity 0007) is in `utils/activity.js` and the Users drawer; without it a
  feed would read "Archived child Exported the Records list".
- **Deep links it needs** (Users.jsx, the `useOpenFromLink` pattern):
  `/users?edit=<id>` opens that account's drawer once the directory has
  loaded, `/users?new=1` opens the add-user form. Both clear the parameter;
  an id that is not in the directory says so in a toast, once. A blank `edit=`
  is cleared, and a link that asks for both gets the add form with `edit`
  dropped in the same change to the address (left behind it opened that
  account's drawer when the form was closed, or on a reload).
  `/children?edit=<id>`, `/children?q=` and `/users?tab=requests` already
  existed. Two more for the footer: **`/users?reset=<id>`** asks the existing
  reset confirmation (`setConfirm({kind: 'reset'})`, the drawer's own path) once
  the directory has loaded, clears the parameter, and says so in a toast, once,
  for an id that is not there or an account that is not active (the server
  refuses any but an active one; the signed-in ISA's OWN id is refused since
  24 Dec 2026, with a toast naming My Profile); `new` and `edit` outrank it and drop it from
  the address with them, because two effects each rewriting the address from
  what they read would put back what the other removed. **`/settings?section=agency`**
  scrolls to the agency card and focuses its first field when it has loaded
  (`useOpenFromLink`, so it is used up and does not fire again on a reload).

## Email notifications

Owner's request, 21 Oct 2026: each user gets their own emails, starting with
the psychologist asked to take a child. Design and what was settled in review:
`docs/superpowers/specs/2026-10-21-email-notifications-design.md`.

- **The "Google notification" the owner meant is the existing Brevo sender**
  (`children/notifications.py _post`, `BREVO_API_KEY`, from
  `racco1nacc@gmail.com`). It was what mailed temporary passwords; nothing new
  was added to send. Sending from each user's own Gmail would need Google's
  restricted `gmail.send` scope and the live OAuth app changed.
- **One catalogue, `KINDS` in `accounts/email_notifications.py`**: psychologist
  `case_request`, `request_withdrawn`, `my_calendar`; SW `case_accepted`,
  `case_declined`, `records_transferred` (Transfer records only, from the
  console or the casework desk, not a single Social Worker pick),
  `case_taken_over`, `child_sessions`; ISA `psychologist_to_verify` and
  `new_account` (16 Dec 2026, fired from `SetupView` through
  `email_notifications.new_signup` when a self sign-up finishes set-up, to
  every active Administrator who has not switched it off; the button opens
  `/users?tile=verify` or `?tile=new`, which Users.jsx turns into the strip's
  tile; an invited account never sends one); RACC Officer `declined_unheld`,
  `weekly_unheld` and `isa_transfer` (16 Dec 2026, owner's choice, below).
  **A key is never renamed**: opt-outs are stored by key, and the test pins the list.
- **The RACC Officer's three** (16 Dec 2026; design
  `docs/superpowers/specs/2026-12-16-isa-recovery-and-officer-emails-design.md`),
  each to every ACTIVE Officer who has not switched it off, with a case
  reference or a count and never a child's name or a decline reason.
  `declined_unheld` is fired from `assignment.decline` only when the child has
  no social worker or the holder's account is not active (an active holder
  already has `case_declined`); its button is the record. `isa_transfer` is
  fired beside `records_transferred` and only when the mover is an
  Administrator; one email per move, and an Officer's own move emails no
  Officer. `weekly_unheld` (`send_weekly_unheld`) counts ACTIVE records with no
  social worker, once per ISO week per Officer, from Monday 8:00 AM agency time
  through Saturday (never Sunday), and not at all when the count is 0. The claim
  is a `WeeklyDigestSent` row (accounts 0026, unique per user, week and kind),
  given back when the email did not queue; with no mail service the claim stands
  so the console line is not repeated every minute. It runs from `maybe_sweep`
  and `send_session_reminders`, and is sent with **no `by`**, so it is counted
  against nobody and the limits can never hold it. The route table did not
  change. My Profile mounts the Email notifications card for every role.
- **Fired from the domain functions, never from `log_activity`.** The bell
  addresses lines to the psychologist even for their own actions and every
  line names the child.
- **No child's name, ever**, in a subject, body, text part or invite: the case
  reference (`case_ref`), session times, staff names and counts only. People
  are named through `accounts.display.entered_name`, never `display_name`:
  `username` is the email address, so a nameless colleague would have read as
  their address in someone else's subject line. `entered_name` also makes the
  name one plain line of at most 60 characters (no control, bidi or zero-width
  characters, no newlines): a colleague's typed name lands in genuine agency
  mail. The privacy tests plant a token in every free-text Child column
  (`children/tests/payloads.planted_text`).
- **Links come from `SITE_URL`** (23 Oct 2026), the address people actually
  open NACC SYS at, checked by `config/guards.checked_site_url` (http/https,
  a host, no user/password, query, fragment or path; https unless DEBUG; a bad
  value is ignored with a warning). Unset, `sign_in_url()` falls back to the
  first non-localhost CORS origin, as before - on the local copy that is
  `localhost`, a link that opens only on the host PC. **Never from the
  request's Host header**: that is password-reset poisoning. Forced to '' under
  `manage.py test` so a developer's .env cannot change pinned links. A button
  path must start with `/` or `render()` refuses it.
- **Every notification email shows the site address in plain text under the
  button, and a safety line**: "NACC SYS never asks for your password or a code
  by email, and nothing in this email signs you in. Not sure it is from us? Do
  not use the button: open NACC SYS from your bookmark ...". It deliberately
  does NOT say "check the address above": a clone can print the same address.
  **Never add a link that signs someone in** (forwarded mail, link scanners,
  tokens in history). `case_request` has its own fuller layout (an "Action
  needed" chip, greeting, fact card, three steps naming "Waiting for your
  answer").
- **Never for your own action**, except the psychologist's "Calendar update":
  moving or cancelling a session they hold an invite for re-sends the invite,
  or Google Calendar keeps the old time.
- **Session emails carry an `.ics` invite** (`scheduling/calendar_invite.py`,
  `scheduling/session_mail.py`), the psychologist's only. `CalendarInvite`
  counts SEQUENCE per (appointment, attendee), under a row lock, and only when
  the email is really queued. **The event UID is stored** (`CalendarInvite.uid`,
  scheduling 0007): drawn at random for an appointment's first invite, under
  the appointment's row lock, and reused for every later invite to anyone, so
  changing `SITE_URL` or CORS never gives a session a second event. A row from
  before the column keeps the old CORS-derived value (`legacy_uid`). **Not yet seen in a real Gmail inbox** - this was
  built with no Brevo key. Book a session as a SW with the key set and check the
  psychologist's Gmail shows an invitation before relying on it. A 400 from
  Brevo for a message with an attachment is sent again without it.
- **"Accepted" and the first session are ONE email** (owner, 24 Oct 2026).
  Accepting no longer mails the social worker; the acceptance is owed
  (`AssignmentRequest.answer_mailed_at` NULL, children 0032) until the first
  of: the psychologist books (one `case_accepted` email, "... and booked the
  first session" with its time, and no "booked" email for that booking - only
  when it is their first non-cancelled session with the child); the
  "When will you see them first?" dialog ends without a booking (Book later,
  Finish, X, Escape, or `pagehide` with `fetch keepalive`) and calls
  `POST /api/assignment-requests/<id>/mail-answer/`; or the sweep
  (`mail_overdue_answers`), 10 minutes after the acceptance
  (`ANSWER_MAIL_GRACE`), run by `GET /api/activity/` at most once a minute per
  process and ten at a time, and by `send_session_reminders` (fifty, then it
  waits for the send threads). One conditional UPDATE claims it, so the three
  can race and the SW still gets one email. A superseded acceptance (the child
  moved on, or a later one accepted) is dropped, a closed case says so, and a
  send that fails gives the claim back. The dialog ignores its close buttons
  while a booking is in flight; leaving the page by Back leaves it to the
  sweep (StrictMode runs unmount cleanups, so sending there would mail at
  once). A request accepted by the release still serving during the deploy
  that adds 0032 can be mailed twice; accepted.
- **Each person's switches** are `EmailOptOut` rows (a row means OFF, so a new
  kind starts on), at `GET/PUT /api/auth/me/email-notifications/`, shown on My
  Profile under the mobile number. Only the caller's role's keys are accepted.
- **One account can cause only so many of them** (25 Oct 2026, design note
  "Round four"): counted per ACTOR (the `by` of the domain function, passed to
  `notify(..., by=)` by every caller - a test reads the source for a call that
  leaves it out) in `EmailSendRecord` rows: 20 an hour to one colleague, 60 an
  hour in all, 150 in 24 hours (`EMAIL_LIMIT_PER_RECIPIENT_HOUR`,
  `EMAIL_LIMIT_PER_HOUR`, `EMAIL_LIMIT_PER_DAY`; 0 = off; all off under
  `manage.py test`, the tests of the limit switch them on). A table and not the
  cache: each gunicorn worker has its own cache. Past a limit the email is HELD
  - not built, `attachment` not called, so no invite SEQUENCE moves, and never
  tried again later, an acceptance included (`claim_answer_mail` stands; the
  social worker has the notice) - and the colleague gets a "More updates are
  waiting" notice (no case, no kind of change; not counted by the limits): at
  most one an hour and `OVERFLOW_PER_DAY` (3) in 24 hours per actor and
  colleague, because the daily limit can hold an account for most of a day and
  a notice every hour was 428 emails a day from one account measured, not 150.
  So what one account can cause in 24 hours is 150 plus three notices to each
  colleague it reaches. The ISA's security log gets one `email_limit` line an
  hour per account (a bulk kind there, newest five shown; picked out by
  `ActivityLog.kind`, not by its words); the ISA's bell leaves it out
  (`/api/activity/`), or a held account would fill its 50 lines. Hourly holds
  lift within the hour, the daily one can take up to a day, and neither the
  notice nor the line promises the hour. The "once" is checked, not locked: two
  held emails in the same instant can each send a notice, as two can each pass
  the limit. Rows are pruned at 25 hours by the once-a-minute sweep and
  `send_session_reminders`.
- **With no `BREVO_API_KEY`** (the local copy) each email is one WARNING line,
  `EMAIL (console) <kind> to <address>: <subject>` (`EMAIL (held: limit) ...`
  when the limit holds it, so the limit can be watched working locally; console
  lines are counted for it), and no CalendarInvite is recorded - so the
  Calendar update cannot happen locally.
- **A link in an email opens a new tab**, which borrows the sign-in of a tab
  already open (see "Signing in"). With none open it is signed out, so
  `ProtectedRoute` passes `state.from` and `Login` returns there after any
  sign-in (`returnPath`: a single leading `/`, never `/login`). The button's
  `for=<recipient id>` says whose open session to borrow. It is not a secret
  and signs nobody in.
- **Left open for the owner**: the footer's "No case details are included" is stronger than
  a session's date and time; dark mode is unchecked on a real phone. **The sender is the bigger risk**: gmail.com sent
  through Brevo cannot pass DMARC, so it is spoofable and spam-prone - send
  from an agency-controlled domain with SPF/DKIM/DMARC. Brevo also rewrites
  links for click tracking (no API switch; support only).

## Text messages (Semaphore)

Audited 26 Sep 2026 when the owner chose Semaphore. `SMS_PROVIDER` picks the
gateway in `accounts/sms.py`; unset writes every message, verification codes
included, to the API log. Local setup: docs/LOCAL-SETUP.md "Text messages".
Since 29 Sep 2026 a child's custodian is texted too - the only recipient who
is not a system user; see "The custodian and their texts".

- **Only a `message_id` counts as sent.** Semaphore puts refusals in 200
  bodies in several shapes (`{"field": ["reason"]}`, a list of sentences,
  `[]`), and the old reader called every one of them sent.
  `test_sms_semaphore.py` pins each; it is the only gateway that had none.
- **Semaphore silently discards a message that begins with TEST** - accepted,
  never sent, nothing said. The sender refuses one, and a test reads every
  message the system sends for it.
- **One segment means GSM-7.** One character outside it (an em dash, a curly
  quote) makes a segment 70 characters, not 160, and the text costs three
  credits. The trim used to append "…", which did exactly that. Measure with
  `fits_one_segment()`, never `len()`.
- **Verification codes go by Semaphore's OTP route**: `send_sms(...,
  otp_code=)` with `{otp}` in the text, 2 credits, never trimmed, once a
  minute and five an hour per account. Skipped while `SMS_ENDPOINT` is set.
- **Nothing SMS keeps state in the cache.** The cache is per-process LocMem.
  The session reminder records who was told in `SessionReminder`: the
  management command is a fresh process each run, so a cache record was
  always empty, and a `queue_sms` daemon thread dies when the command exits
  (`queue_sms` is for request threads in a long-lived server only). The
  phone code and its resend limits are a `PhoneVerification` row: under
  gunicorn each worker had its own cache, so a code stored by one worker was
  "expired" to the next and the limits multiplied by the worker count.
- `send_session_reminders` exits non-zero when any reminder was refused.
  The sign-up email code moved to a database row for the same reason on
  4 Oct 2026 (see "Getting an account").
- **"No active sender name found" does not mean the account has none.** The
  owner's live account, sender name approved, answered with it under HTTP 500
  on 1 Oct 2026. It means the name SENT is not an Active name on the key's
  account: unset, misspelt (exact match, capitals included), still pending,
  or another account's key. Check the key reads `account/sendernames` and
  says which; a sender error at any HTTP status gets that hint.
- **The ISA has a profile page too** (1 Oct 2026). The Settings test text
  goes to the caller's own verified number, and `/profile` used to admit
  only Staff and Psychologists, so an administrator could never verify one
  and the button could never work. The ISA sees the personal column only:
  the right-hand column reads `/children/`, `/appointments/` and
  `/activity/`, which for an administrator are the whole agency's.
- **The reply is read whole** (27 Oct 2026). `_post` kept its first 400
  characters, and Semaphore echoes the message, the account email and the
  sender name: real replies run 400-460, so nine of eleven texts sent live
  that day were recorded as failed although every one was delivered and
  charged. Custodian numbers could never be confirmed (the code was wiped
  on "failure"). The tests' fake replies were short - write a gateway
  fixture from a REAL reply, at its real length. Design:
  `docs/superpowers/specs/2026-10-27-sms-credit-safety-design.md`.
- **A new SMS feature is a catalogue entry and a `send_sms(kind=)` call,
  nothing else.** `accounts/sms_catalogue.py` holds every message: wording,
  route, recipient, worst-case sample values and its own limits.
  `test_sms_catalogue.py` fails on a message over one segment, outside
  GSM-7, opening with TEST, with no limits decided, or sent under a kind
  not in the catalogue (it reads the call sites). The limits, the spend
  record and the live check then cover it with nothing more written.
- **Four outcomes** (`SmsResult.outcome`): sent, refused, unknown (a timeout
  or lost answer - it may have gone), limited. Give a limit back, wipe a
  code or delete a reminder claim ONLY on `result.refused`; an unknown one
  is kept and never resent automatically ("UNCONFIRMED" in the reminder
  report).
- **Every send is a `SmsSend` row** (accounts 0016): kind, route, credits,
  outcome, Semaphore's message id, and the number as a keyed hash plus its
  last four digits - never the number or the text. The limits are counted
  from it, in `send_sms`, before the network: 10 texts a day to one number
  (`SMS_PER_NUMBER_DAILY`), 300 credits a day for the agency
  (`SMS_DAILY_CREDIT_LIMIT`), then each message's own rules (codes 2 an
  hour and 4 a day per number across both code kinds, 10 a day per
  account; the password notice once per 10 minutes; "case waiting" once an
  hour per child; the test text 1 a minute and 5 an hour; 4 custodian
  event texts per appointment a day). The console's Text messages row shows
  the last 24 hours from it and turns amber at 80%, red at 100%.
- **The phone code's wording matters to the network** (28 Oct 2026, owner's
  handset): "NACC SYS: your verification code is {otp}. It expires in 10
  minutes." was accepted and marked Sent three times and never arrived;
  "NACC RACCO I: ..." with the same sentence arrived. It is the catalogue's
  wording now, and a test refuses "NACC SYS" next to "expires in".
- **The social worker is texted when a psychologist answers** (owner, 28 Oct
  2026): `case_declined`, `case_accepted`, or `case_accepted_booked` with the
  first session's time - before this only the email and the bell said so, and
  the owner, testing on the demo, read the missing decline text as a fault.
  Sent by whoever wins the `answer_mailed_at` claim (decline, the combined
  booking email, the dialog's mail-answer, the sweep), so once per answer and
  at the email's moment, whatever the email opt-out or limit did; a
  superseded acceptance texts nothing. Case reference only - no child,
  psychologist or reason. Limited per ANSWER (`answer:<request id>`), not per
  child: a second psychologist declining the same child within the hour is a
  second answer. `children/tests/test_answer_texts.py`.
- **Two gaps the owner hit on the demo, closed** (28 Oct 2026). An acceptance
  with NO case referral is answered at once (`assignment.accept` claims
  `answer_mailed_at`, emails and texts): nothing can be booked, so waiting for
  the dialog or the 10-minute sweep - which on the demo runs only when some
  browser loads the activity feed - only left the SW untold. And a session
  booked by someone other than the SW, not folded into the acceptance (Book
  later, a referral filed later, the calendar), texts `session_booked_sw`
  (`session_mail._tell_social_worker`; skipped when `accepted_with_first_session`
  set `acceptance_claimed`, so never both). Bookings only, not moves.
  `children/tests/test_sw_answer_and_booking_texts.py` runs the REAL
  queue_sms -> send_sms -> SmsSend chain: the earlier answer-text tests
  patched `queue_sms`, which is how the second gap went unseen.
- **Codes stay on the OTP route** (2 credits); since 2 Nov 2026 the only
  code is a user's own phone (the custodian's is gone, above). Measured
  27 Oct 2026: the normal route delivered, but a text sent at 18:08 reached
  the handset after ones sent at 18:15, while the OTP code arrived at once.
  A code is read back by somebody waiting for it.
- **Custodian texts**: "moved" only when the start differs from what they
  were last told (`Appointment.custodian_told_start`); no day-before
  reminder within 12 hours of the booked text; children sharing one
  custodian number get ONE reminder (`custodian_reminder_group`, or
  `_many` from five). An already-verified own number gets no code.
- **`manage.py sms_live_check --to 09...`** sends every catalogue message
  once (asks for the number to be typed back first; `--dry-run` sends
  nothing; refuses a hosted database), then asks Semaphore for each one's
  status and marks MISMATCH where the system and Semaphore disagree - the
  check that found the 400-character bug. About 15 credits. Never part of
  `manage.py test`. Semaphore's "Sent" means the network took it; look at
  the handset too. Live-check rows count toward the agency's credits but
  not toward any per-number limit, so the tester's own number still works.

## My Profile and the profile picture

Owner's request, 18 Dec 2026; design in
`docs/superpowers/specs/2026-12-18-profile-layout-and-photo-design.md`.

- **The page is tabs, not one long column** (`?tab=`): Overview (stats,
  activity, Intro), Profile (photo, links), Notifications (how you sign in,
  mobile, email). There is no PRC license field (removed, see above). The ISA
  and the RACC Officer get no Overview, for the old reason (their data would be
  the whole agency's); the Intro facts sit on the ISA's and the Officer's
  Profile tab. The old sticky left column hid its own bottom cards.
- **Any size of photo is picked, like Facebook**: the browser checks the type
  only, the person crops it in a SQUARE box (drag, arrow keys, zoom), and only
  Save shrinks it to a 512px WebP (~40 KB) and sends it. The server's 8 MB and
  40-megapixel limits only ever meet what the browser made; they guard a
  request that skipped the editor.
- **The server never trusts the file** (`accounts/photos.py`): Pillow sniffs
  the format (JPEG, PNG, WebP only), the pixel count is read from the header
  BEFORE decoding, then it re-encodes to 512 and 128 WebP, which drops EXIF and
  GPS. Old files are deleted on commit.
- **Photos are fetched as blobs with the token** (`api/photo.js`): an
  `<img src>` cannot carry it. `clearPhotoCache()` runs on every sign-out.
  `photo_version` on the user is the cache key; `v=` that matches gets an
  immutable cache header.
- **Colleagues see each other's photos** (owner, 18 Dec 2026): any signed-in
  account sees an ACTIVE account's photo; a pending, setting-up or archived
  one's only its owner and the ISA (a stranger's sign-up must not put a picture
  in front of staff). The Officer does not administer accounts, so is not
  added. `GET /api/people/photos/` is one `{id: version}` map, so a screen
  that knows a person's id gets their face through `UserAvatar` with no change
  to its own endpoint. Refreshed on focus at most every 5 minutes.

## Role names on screen

Administrator shows as **"ISA (Administrator)"**, Staff as **"SW (Staff)"**
(24 Sep 2026) and the RACC Officer as **"SWO IV/OIC (RACC Officer)"** (owner,
19 Nov 2026), through `roleLabel()` and `ROLE_META` in `ui/index.jsx`. The
Officer's header chip reads its short form, "RACC Officer"
(`ROLE_META.Officer.short`), because the full label is six characters longer
than the ISA's and the chip's line is one line; the long form, "Social Welfare
Officer IV/OIC - RACC Officer" (`.long`), goes where there is room, and the
server's sentences say "the RACC Officer". Its dot and badge are violet
(`--violet-*` in `index.css`): red means an alert and green means healthy, so
a role never borrows them. Display only: the stored `role_name`, every
permission check and every API answer still say "Administrator", "Staff" and
"Officer". Never compare anything against the label. Every table keyed by
role reads `ROLE_META` or names every role, and
`accounts/tests/test_capabilities.py`
(`test_every_role_keyed_object_names_every_role`) fails on one that lacks a
role.

## Times on screen: the 12-hour clock

Owner's request, 29 Sep 2026: no military time anywhere. Every time a person
reads says "9:30 AM", never "09:30".

- **Screens go through `clock()` / `clockRange()`** in `utils/time.js`, built
  by hand. `toLocaleTimeString` lets the browser's region pick the clock, so
  an en-GB machine printed 14:05 - and with `hour12: true`, "2:05 pm".
- **A time is TYPED: a box that says HH:MM, and AM/PM in a dropdown beside
  it** (`TimeInput` in `ui/index.jsx`; availability From/To and "Schedule
  now"). The owner's design, 30 Sep 2026, after a 15-minute list, the
  browser's time box and two pickers were each tried and turned down. The
  typing rules are `typeTime()` in `utils/time.js`: the colon is put in, never
  typed; the hour stops at 12 (a 13th hour's digit is not taken); after 10,
  11 or 12 the next digit starts the minutes; a space moves on after a
  one-digit hour, so "3 00" is 03:00 and "12 30" is 12:30; minutes stop at
  59. Leaving the box or pressing Enter finishes it ("3" -> 03:00). No
  `<input type="time">` anywhere. It still reads and writes "HH:MM", and
  sends '' while the box or AM/PM is unfinished.
- **The AM/PM arrow carries `zIndex: 2`.** index.css lifts every
  `:focus-visible` control to `position: relative; z-index: 1`, which paints
  a focused select over an arrow drawn beside it - the shared `Select`'s own
  arrow vanishes the same way.
- **Screens use the agency's zone, not the browser's** (20 Dec 2026).
  `frontend/src/utils/agencyTime.js` (re-exported by `utils/time.js`) holds
  `AGENCY_TIME_ZONE`, pinned to `settings.TIME_ZONE` by
  `config/tests/test_agency_time_zone.py`, and the helpers: `agencyParts`,
  `agencyDay`, `agencyToday`, `addDays`, `dayDiff`, `agencyDateText`, and the
  wall-clock bridge for react-big-calendar (`toWall`, `addWallMinutes`,
  `wallClock`, `fromWall`). `clock(Date)` reads an instant in the agency zone;
  a calendar wall Date uses `wallClock`. `npm run test:time` runs
  `scripts/agency-time.test.mjs` under five `TZ` values.
  **The Schedule screen holds wall Dates** (20 Dec 2026): every Date the
  calendar holds or is handed back (`calDate`, event start/end, a slot, a drop)
  has local fields that read the agency's clock, built by `toWall` and sent back
  by `fromWall` (a naive string the server reads in `TIME_ZONE`); `getNow` is
  `agencyNowWall`. A drag in another zone used to move a session by the zone's
  offset. Accepted: a wall time inside the browser's own DST gap shifts an hour
  on the grid.
- **Guard** (20 Dec 2026). `scripts/check-local-time.mjs` (part of `npm run
  lint`) fails on `.getHours(`, `.getMinutes(` or `toLocaleTimeString(`
  anywhere in `src` except `agencyTime.js`; its ALLOWED list needs a reason
  per entry. A naive 'YYYY-MM-DDTHH:MM' string is agency wall time in the
  helpers, never the browser's.
- **The calendar's formats are pinned** (`CAL_FORMATS` in `pages/schedule/ScheduleCalendar.jsx`); the
  localizer's defaults ask the locale.
- **Server prose goes through `config/clock.py`**: booking refusals, the
  availability overlap, the assistant's schedule answers, Monitoring's next
  session, custodian texts. `scheduling/tests/test_twelve_hour_clock.py`.
- **Data stays "HH:MM".** A slot's `start`, `availability_today`, the Today
  strip's `time`: the screen sends them back when booking and compares them as
  strings, so it formats them, and the API does not.

## The demo deployment

Built 27 Aug 2026. Public, free, fictional children, real accounts. Runbook in
`docs/CLOUD-DEPLOYMENT.md` §11-12; design in
`docs/superpowers/specs/2026-08-27-free-secure-web-deployment-design.md`.

- **The RACC Officer branch has a deploy order**: WP1 alone first, verified on
  both demo services (done, 2 Dec 2026, `1fb6a0a`), then migration 0020 with WP2 and WP3, and nothing
  Officer before the lifecycle. The lifecycle merged into this branch on
  3 Dec 2026, so one push carries both. See "The RACC Officer", "Deploying it",
  and `docs/CLOUD-DEPLOYMENT.md` before any push of this branch.

- **It builds from `NACC-SYS-V3.1-LOCAL-VER`, branch `cloud-setup`.** Services
  are `nacc-v3-demo-*`; the live ones are `nacc-v3-api`/`nacc-v3-web`, built
  from `NACC-SYS-V3`. Read off the API service's own header in the Render
  dashboard on 23 Sep 2026 — `cloud-setup` → `79466d7`, Live — which is the
  only authority for this. The web service was not checked; do not assume it
  matches. `main` is not what the API watches: a push there built nothing.
  (This bullet used to name REMOTES — "from `local-ver`, never `origin`" —
  the framing the 20 Sep correction above disowned.) Whether a push actually
  reaches the demo is still a question with an answer rather than an
  assumption — see "A push is not a deploy" above.
- **GitHub’s deployment records lie about the branch and the commit.** Render
  writes a row per build to `api.github.com/repos/<owner>/<repo>/deployments`,
  but with `ref=main` and an environment named `main - nacc-v3-demo-*`, stale
  from whenever that name was set — and GitHub fills in `sha` by resolving
  that ref, so every row shows `main`’s head at that moment, not what Render
  built. On 23 Sep a session read 100 of these as proof the demo builds from
  `main`, wrote it into this file, pushed to `main`, then spent half an hour
  diagnosing a "missing" deploy. Lined up against commit times, each row had
  landed about five seconds after a `cloud-setup` commit. The timestamp and the
  success status are real; the branch and the sha are not. Same lesson as the
  axe-core note under Accessibility: an instrument less reliable than what it
  measures is worse than none.
- **The database is a Neon BRANCH** named `demo`, off a default branch called
  **`production`** (not `main`). It exists so the demo inherits the real
  accounts while its writes — and this repo's newer migrations — never reach
  production.
- **Three settings broke it, all silently.** `DATABASE_URL` unset fell back to
  SQLite on the container disk while `/healthz/` still said "ok";
  `VITE_API_BASE_URL` unset baked `localhost` into the bundle; and
  `CORS_ALLOWED_ORIGINS` unset blocked every browser request while `curl`
  worked. The first is now fatal at boot, `/healthz/` names the engine and
  host, and the third warns.
- **The Dockerfile needs those values too.** `collectstatic` runs with
  `DJANGO_DEBUG=False`, so the boot guard fires during the image build; the
  build step passes throwaways, and a test asserts it still does.
- **A hosted model needs `ASSISTANT_ALLOW_HOSTED_MODEL=true` as well as
  credentials.** Credentials alone are not consent, and the live blueprint sets
  none of these.
- **The model must return structured `tool_calls`.**
  `@cf/qwen/qwen3-30b-a3b-fp8` returns them as raw `<tool_call>` text and the
  chatbot then refuses everything while looking healthy.
  `@cf/meta/llama-4-scout-17b-16e-instruct` measures 39/39 at 611ms — about
  four times faster than the local 3B, same accuracy.
- **Only the chatbot is hosted.** Polish drifts 67% on Taglish and the
  self-report detector missed 28%; both belong to `qwen2.5:3b` and transfer to
  nothing. Enforced in code since 27 Sep 2026 (`allow_hosted`, above); until
  then every drafting feature used the hosted model once the flag was on.
  The one exception since 29 Oct 2026 is record polish (owner's decision); its
  quality on the hosted model is unmeasured.
- **The free API sleeps after ~15 minutes idle** and the first request then
  takes about a minute (entrypoint.sh re-runs migrate and the PSGC steps on
  every boot). A refresh in that minute used to show a bare "Loading…" that
  read as broken; `ProtectedRoute`'s `WaitingForServer` now says the server is
  waking after 3 s and offers "Try again" after 75 s. Not a fault to debug.
  Signing in was the same wait with less said (owner, 14 Oct 2026: "20 to 30
  seconds or more"), so three things changed, none of them touching
  `entrypoint.sh`:
  - **`seed_psgc` writes only what changed.** It asked `update_or_create`
    about all 3,394 places on every wake-up: a lookup, an update and a
    savepoint pair apiece, 13,578 statements to Neon to learn that nothing
    had changed. It now reads each table once, compares in Python and bulk
    writes only the rows that are missing or differ, so a run with nothing to
    do is 3 reads (5 statements with BEGIN and COMMIT). Measured locally on
    SQLite: 13,578 -> 5 queries, 1.9 s -> 0.04 s; not measured against Neon,
    where the saving is the round trips. Rows still update in place on the
    PSGC code, so no primary key moves. `test_locations.py` pins the count and
    checks it does not grow with the number of rows.
  - **The sign-in and sign-up pages wake the server on open** (`wakeServer()`
    in `api/client.js`): one GET to `/healthz/`, which also touches Neon, once
    per page load, so the server is waking while the person types and their
    request finds it up. Fire and forget, never a toast. It overlaps the boot
    with the typing; it does not shorten the boot, which still runs migrate
    and both PSGC steps.
  - **The sign-in says what is happening after 3 s** (`SlowSignIn` in
    `Login.jsx`, tied to `busy`): "Waking the server (up to a minute)" and
    "Keep this page open" with the seconds so far, a small spinner beside the
    first line. It takes the place of the "Request access" links under the
    divider and their size - two centred lines of the same type, no box - not a
    spot under the button: the card is centred, so anything that changes its
    height moves the fields, and the button slid out from under the pointer of
    someone waiting on it. The links stay in the flow, hidden while signing
    in, and give the footer its height; the note lies over them in the same
    grid cell, so the card is exactly its idle size at the click and at 3 s
    (measured 0 px on the fields, the button and the card at 1280x800,
    375x667 and 320x568; the idle card is the size it was before the note
    existed). Keep it no taller than the links: on a 320-wide phone
    they are three lines and the note two. Gone the moment the request
    settles, the links back in the same space; a quick sign-in never sees it.
    The Google door shares `busy`, so it gets the line too.
- **A deploy that times out on the health check is usually Render, not the
  code.** It happened on 24 Sep and again on 5 Oct, both times on a deploy
  that carried new migrations; each time a manual redeploy of the same commit
  went through. The free instance runs migrate, `seed_psgc` and
  `backfill_psgc` before Gunicorn answers, and that is close to the limit.
  Redeploy once before debugging; if it fails again, the deploy log's last
  `==>` line says which step is too slow.
- **Cloudflare retires models** — `llama-3.1-8b` returns 410. Check
  `/api/assistant/model-health/` before assuming the code broke.
- **The Blueprint follows `main`; the services deploy `cloud-setup`**
  (found 9 Nov 2026). The Blueprint "NACC-SYS-V3.1" is linked to this repo's
  `main`, which stopped at `ab447f2` (5 Nov) and is BEHIND `cloud-setup`.
  Its sync offered to "Update web service nacc-v3-demo-api / -web branch to
  main" and to set `USE_S3` from the file: approving it would have rolled the
  demo back 11 commits, stopped `cloud-setup` pushes deploying, and possibly
  sent uploads to the container disk. **Never approve a Blueprint sync without
  reading every line it lists.** So `render.yaml` changes do NOT reach the
  demo by a push: the cache headers and `RUN_SEED=false` were set by hand in
  the dashboard on 9 Nov. The file now matches the service (`USE_S3: "true"`,
  the demo's own bucket `nacc-v3-demo-media`, the four `AWS_` keys declared
  `sync: false`), and **since 9 Nov the Blueprint follows `cloud-setup`**: its
  first sync (`b51af17`) listed only the web service's headers and was
  approved. A `render.yaml` change now reaches the demo as a sync to approve,
  still read line by line first. This Blueprint manages the demo services
  only; live is `NACC-SYS-V3` and not connected to it.
- **A keep-awake pinger runs on cron-job.org** (owner's account, job "NACC
  demo keep-awake", 9 Nov 2026): `*/10 7-18 * * 1-6`, Asia/Shanghai (the same
  clock as Manila), so the API stays up 7 AM-7 PM Monday to Saturday and
  sleeps outside that. It fetches
  `/static/admin/css/base.css` from the API: WhiteNoise answers 200 from the
  Django process with no query. Not `/healthz/` (a `SELECT 1` keeps the Neon
  compute awake, and the demo is a branch of the production project), not a
  401 route (cron-job.org counts non-2xx as failures and can disable the
  job). Round the clock was rejected: ~744 h a month against the workspace's
  750 free instance hours (24 used by 9 Nov without it), and running out
  suspends every free service in the workspace. Office hours is ~310 h. A
  healthy run takes under a second; a run of 15-60 s mid-day means the
  instance restarted or slept.
- **This sandbox cannot measure the demo API**: Cloudflare in front of
  Render answers a cloud session with a bot challenge (429,
  `cf-mitigated: challenge`) or holds the request, so a curl timeout from a
  sandbox says nothing about the API. The web host answers normally. Judge the
  API from the owner's browser or the Render log.

### Making it load faster (9 Nov 2026)

The owner: "too much time of waiting to load the site". Diagnosed live and in
code; the free API's sleep (20-60 s on the first visit after ~15 min idle) is
most of it, and no code removes that - only a keep-warm pinger or a paid
instance. The pinger now runs in office hours only (the bullet above says
what it fetches and why not `/healthz/`). The Render log measured our own
boot at about 4 s of the wake; the rest is Render starting the container.
What was cut, commit `c016312`:

- **Start-up is one process**: `entrypoint.sh` runs `manage.py boot_tasks`
  (`accounts/management/commands/boot_tasks.py`): migrate, `seed_initial_data`
  only when `RUN_SEED=true`, `seed_psgc`, `backfill_psgc --apply`, the same
  order and the same `==>` lines, each followed by its seconds
  (`==> Loading PSGC addresses (0.4 s)`) so the Render log says where a wake
  goes. A failure still exits non-zero before Gunicorn. Locally the no-op boot
  a wake hits went 2.5 s -> 0.9 s; four Django imports were nearly all of it.
- **Gunicorn has `--threads ${GUNICORN_THREADS:-4}`** (gthread) beside the 2
  workers: a page fires 5-9 requests at once and sync workers served two at a
  time. Audited for module-level state first: the assistant lock, retention
  and prefetch throttles were already locked; the cache-counted rate limits can
  undercount by one under a race, as multiple workers already allowed. A new
  per-process global mutated in a request needs a lock.
- **The web build is split**: every page but sign-in and the shell is
  `React.lazy` in `App.jsx`, under `Suspense`; `manualChunks` in
  `vite.config.js` makes `react`, `vendor`, `calendar` (react-big-calendar)
  and `qrcode`. First download 472 KB -> ~155 KB gzip. A page with a named
  export another module imports cannot be lazy - none has one today.
- **Icons are an explicit map**, `ui/icons.js` (129). `import * as Lucide`
  defeated tree-shaking. An unknown name draws a circle (and warns in dev), so
  **`npm run lint` runs `scripts/check-icons.mjs`**: every string literal that
  is a lucide name must be in the map or in its `NOT_ICONS` list with a reason.
  The first version only looked at lines that said "icon" and missed six
  (brand icons on My Profile among them); a browser count of
  `svg.lucide-circle` found them.
- **The seal is `racco-seal.webp`**, 7 KB at 160x160 (was a 518 KB JPEG).
- **`wakeServer()` runs at start-up** in `main.jsx`, so every entry route
  wakes the API while the bundle loads, not only `/login` and `/signup`. It
  has a once-guard.
- **Google Fonts load without blocking** (`media="print"` + onload, with a
  noscript copy); Baloo 2 500 and Plex Mono 500 were unused and dropped.
- **Queries cut, each pinned in `clinical/tests/test_endpoint_query_counts.py`**:
  availability 31 -> 2 (`BookedAhead`, one grouped query for the list), a
  child's page 22 -> 15 (one pre-assessment prefetch, sorted in Python), the
  census 18-20 -> 13-16, the console 42 -> 40. (The ISA's pending-access badge, which read `GET /api/users/pending-count/`,
  went with the access-request queue on 16 Dec 2026.)
- **Hashed assets are cached for a year** (`/assets/*`
  `public, max-age=31536000, immutable`; `/index.html` `no-cache`), set in the
  web service's Headers page; also in `render.yaml`, which the demo does not
  read (above).
- **One child list for every screen** (commit `021c199`,
  `context/ChildrenContext.jsx`, `useChildren()`): Records, the calendar,
  Results & Reports, the pre-assessment picker, My Profile and the header
  search read one copy of `/children/?include_archived=true`, each filtering
  for itself. Stale-while-revalidate: a screen shows the copy at once and
  `revalidate()`s as it opens (joining a request already out); a write that
  changes the list calls `refresh()`, which never joins an earlier request.
  Since 28 Dec 2026 a list under 15 s old (`FRESH_MS`) is not asked for again
  as a screen opens, unless this tab has sent a write since (`writeStamp()`,
  `api/client.js`); another person's change can show up to 15 s late there. The
  psychologist's pending requests follow the same rule, held once in
  `CensusContext` for both the badge and the panel.
  Memory only, owned by the account that fetched it, dropped when the account
  changes; a reply for a previous account is discarded. `loaded` is false
  until the first answer - an empty list before it is not "no children".
  Transfer records still reads its own list on open (its counts must match
  the list it ticks). Measured: a repeat Records visit drew rows in ~60 ms.
- **The console is 25 queries** (was 40): the security log's kinds counted and
  rowed in one window-function query, counts read with their rows. Every
  signed-in request loads the user's role with the user
  (`ForcePasswordChangeJWTAuthentication.get_user`, a copy of SimpleJWT
  5.3.1's without `CHECK_REVOKE_TOKEN`). `/children/` was already flat at 8-9
  queries. Pinned in `test_endpoint_query_counts.py`. Measured on SQLite only.
- API answers are compressed (brotli, checked 28 Dec 2026).
- **The appointment list reads only `LIST_COLUMNS`** (`scheduling/views.py`): a
  field added to its serializer goes there too, or it costs a query a row.

## List order: newest edited first

Owner's request, 8 Nov 2026: "last in first out - the latest edited will be
shown first". Work lists open on the record touched most recently.

- **Progress Monitoring** sorts by `last_updated` (`MonitoringListView`): the
  newest of the child's own `updated_at`, its appointments, remarks, result
  entries, report files and pre-assessments - counting only what
  `hide_earlier_history` / `visible_pre_assessments` let the reader see, so a
  note hidden from a new psychologist cannot lift its child. Appointments
  count for everyone: the calendar shows every session anyway. A "Sort:
  Recently updated / A-Z" switch keeps alphabetical one click away.
- **Records'** sort is "Recently updated" (`updated_at`, then newest id); it
  was newest CREATED. **Results & Reports** orders children's result groups,
  report files and referrals newest first.
- **The child's page** (`ChildReportView`) lists every tab newest edited first:
  `-updated_at` where a model has it, else `-created_at`, then `-id`, applied
  after the carry-history filter. **Open problems stay above resolved ones**
  (`resolved` first in the order), or resolving one would put it on top.
- `ResultEntry`, `PsychologicalReport`, `CaseReferral`, `OpinionnaireInvite`
  and `SelfReportFlag` have no `updated_at`: for them "edited" is "filed", and
  a result backdated by its `date` sorts by when it was filed.
- **The printed report keeps its own order** (owner): results by date
  oldest first, instruments in the order given (pre-assessments sorted
  oldest first in `PsychReportPrint.jsx`); interviews and problems follow the
  page.
- Left alphabetical on purpose: pickers (reset password, transfer records),
  the pre-assessment child picker (pipeline stage), Users (its own column
  sort). `clinical/tests/test_monitoring_order.py`,
  `test_child_page_order.py`.

## Accessibility

Text tokens clear WCAG AA — measured against white, `--ink-50` AND `--ink-100`,
because most text sits on a card and the card is the stricter test.
`--ink-400`/`--ink-500` are untouched and still drive dots and borders, which
are decoration and not held to the text rule.

**`FormField` generates an id and injects it into its child**, so controls are
labelled without touching ~200 call sites. Pass your own `id` or `aria-label`
to opt out.

**Toasts are two live regions** (`ToastContext.jsx`, 20 Oct 2026): errors
`role="alert"`, gone by themselves after 8-20 s by length (owner, 3 Nov 2026:
the sign-in error sat until clicked), the rest `role="status"`, 5-15 s. All are
held while pointed at, focused, or the page is hidden, and start over in full
afterwards. An identical toast already showing is replaced, not stacked, and
read again. A sign-in that succeeds clears the failures it showed
(`Login.jsx`). An assistant failure that matters (Polish, AI
summary, the brief, the census narrative, a 503 saying it is switched off) is
also said inline beside its button, persistently - a toast alone is gone
before anyone reads it. A status that announces stages (`LiveStatus` in `ui`)
stays mounted and changes its words; one that mounts with its text is not read.

Audit with **axe-core**, never a hand-rolled probe. Mine gave three different
answers and each was its own bug: it missed a fixed header's background, read
`rgba(255,255,255,0.1)` as opaque white, then sampled a badge's coloured dot
and called it the text's background. An instrument less reliable than what it
measures is worse than none.

Every screen has now been audited with real axe-core, `/reports` and
`/report/child/:id` included — both clean on WCAG A/AA. Check the page
actually rendered before believing a clean result: an empty shell has no
violations either, so the audit records element and text counts beside the
verdict. Known violations remain: on `/schedule` react-big-calendar's own
Week/Day markup; the Records tiles' `label-content-name-mismatch` (an axe false
positive: it joins the tile's spans with no space, the words match). Older ones
not yet fixed: closed-record rows on `/children?status=inactive` (3.51:1), an
unlabelled select in Add instrument, no h1 or main on `/survey/` and on the
child-not-found page.

**The signed-in sweep** (22 Dec 2026, every screen as all four roles at 1440
and 390, ~400 runs, screenshots compared with the commit before):
- **The calendar's contrast was ours, not the library's.** `react-big-calendar.css`
  comes with the lazy calendar chunk, so it loads AFTER index.css and wins
  every tie: the active view button lost our blue and kept our white text
  (1.24:1), and off-range day numbers stayed #999. Two colour-only rules start
  with `html` to outrank it. Do NOT prefix the other `.rbc-*` overrides: doing
  so restyled the whole calendar and cut the weekday names to "S…" on phones.
  The rest of index.css's `.rbc-*` rules lose that tie today and nobody misses
  them.
- **One h1 per screen**: `PageHeader`, the Dashboard greeting, the child's name,
  My Profile's name, the Pre-assessment title. Section titles are h2 (`Card`,
  the Calendar panel headings, "What to do next"); `CardHead` takes `level`,
  3 under a desk's h2, 2 on the Dashboard. A new screen title is an h1, a new
  section under it an h2 - axe `heading-order` fails a skipped level.
- **Header popovers are `role="group"`**, not menus (they held headings and
  filter buttons, with no arrow keys), and Escape puts the focus back on the
  button that opened them. The account button's name starts with what it
  shows (initials, first name, role; never an email address).
- **A `Drawer` with `as="form"` keeps its dialog panel a div** and wraps the
  contents in a `display: contents` form: `role="dialog"` on a form is not
  allowed. Sideways-scrolling tables are focusable named regions; empty
  actions headers carry a `racco-sr-only` "Actions".

**A `Button` shows where the keyboard is** (`.racco-btn:focus-visible` in
index.css). `Button` sets its own `box-shadow` inline (none for the plain and
outlined ones, a drop shadow for the filled ones), and an inline style beats the
global `button:focus-visible` ring, so no `Button` in the app - the console's
eight, the Dashboard's quick actions - had a visible focus until 18 Oct 2026. The
rule is `!important`, the one thing that outranks an inline style, and is kept
to the Button's own class so the inset rings of `.racco-queue-tile` and
`.racco-pick-row`, which are plain buttons, are not overruled. The Dashboard's
quick-action row is hand-built with the same inline shadow and carries the class
by hand. **Swept 9 Nov 2026**: the assistant launcher, the sidebar rail links,
the psychologist picker rows, the sign-up role choices and the calendar's
psychologist rows carry `racco-btn` too, each checked for a ring and an
unchanged size. A new hand-built control that sets `boxShadow` inline needs the
class: give it `racco-btn`, do not drop the shadow. A computed-style
check needs a wait after focusing: the shadow transitions in, and a read straight
away says `none`.

**Toasts are announced** (`ToastContext.jsx`): the stack is a polite live
region that is always in the page. It was a plain `div`, so the only feedback of
`/users?reset=` for an account that is not there, or of a button that cannot act
yet, was silent to a screen reader. A toast is still not a place for anything
that must be read: the end dialogs (`useNotice`) are.

## The glass look and the page layouts

Owner, 28 Dec 2026: "use Embrace and start building it into the system", then
full freedom over layouts and additions. Design and what was left out:
`docs/superpowers/specs/2026-12-28-glass-look-design.md`.

- **`src/glass.css` holds the look; the tokens are scoped to `.racco-shell`.**
  Inside it `--surface`, the ink tints, borders and text greys are translucent
  or darker; anything portalled to `<body>` (Drawer, Modal, toasts) keeps the
  opaque ones. The background is `src/assets/embrace*.svg`, behind the shell and
  sign-in only, never `/survey` or paper (all glass rules are `@media screen`).
- **Three strengths**, account menu > Glass: `html[data-glass]`, kept in
  `localStorage` `nacc-glass` per browser (`utils/glass.js`). Regular is the
  default; a computer asking for less transparency or more contrast starts on
  Solid.
- **The blur is not live** (owner, 28 Dec 2026, "the demo site is lagging").
  `backdrop-filter` was redone for every panel on every scrolled frame: 50-67
  ms a frame without a graphics card, against 17 on Solid. Each panel now shows
  its own part of a picture of the drawing, already blurred AND tinted
  (`assets/frost-*.webp`, `background-attachment: fixed`, the end of
  `glass.css`): 17 ms, the same look. **After changing the drawing, a night
  colour, a `--surface` tint or `--glass-filter`, run
  `frontend/scripts/make-frost.mjs`**, or the panels keep the old one. One
  layer only: a second for the tint, or a blurred inset shadow, brings the lag
  back. iOS ignores fixed backgrounds and keeps the live blur. Do not add a
  `backdrop-filter`, or an endless animation under glass (the homepage's glow
  took half a core until it was held to two breaths).
- **Classes**: `.racco-glass` an outer panel (never a row; nested ones do not
  blur again), `.racco-tiles` a tile grid as one panel, `.racco-solid` for
  anything that floats over content or sticks inside the shell,
  `.racco-on-wall` a pill behind a word that would sit on the drawing.
- **Traps**: a blurred panel traps `position: fixed` and is a stacking context,
  so portal overlays and dropdowns. Never `#fff` or a grey hex for a panel or
  row. Text is measured on real pixels (4.5:1) in all three strengths; axe does
  not see it, nor placeholders.
- **Dark mode** (owner, 28 Dec 2026, "just the button only"): the sun/moon button
  in the header from 1024px, in the account menu below that, and on `/` and
  `/login`. `html[data-theme="dark"]`, `localStorage` `nacc-theme`
  (`utils/theme.js`), always light until pressed; never read the computer's own
  setting. `index.html` sets it before the first paint. `/survey` and paper are
  always light, so every dark rule sits inside `@media screen`.
  - Dark values live in `src/dark.css` alone. There the `-50`/`-100` steps are
    dark and `-600`/`-700` are light, so **a solid fill under white text must be
    `var(--fill-brand, var(--blue-600))`** (also `-danger`, `-success` and the
    rest), or it turns pale. The fallback is the light value.
  - The night drawing is the same artwork recoloured in `utils/embraceArt.js`:
    change a colour in the SVG and its pair in `NIGHT` stops matching.
  - A new screen is looked at in both.
- **Changed on purpose, against older notes here**: the assistant's
  floating launcher shows only under 1024px, the header button serving above;
  typing suggests the asker's own children and sends the id, never the name.
  Notification switches save when flipped, with an Undo, and do not ask first.
  The Agency Summary has no right rail. The Officer's children needing
  follow-up come straight after the figures, before the desk.
- **Added**: a day timeline and Held/Missed on the Dashboard, reminders grouped
  by child, figures that refresh every minute while someone is using the page
  (paused after 10 idle minutes, or a forgotten tab keeps the free demo awake),
  Previous/Next child (ids only in sessionStorage, `utils/childList.js`), a
  Timeline tab built only from the page's own payload, the calendar's To mark
  tab, soonest open times and phone day list, "Pick up where you left off", a
  Missing tile on Results & Reports, a remark from a Monitoring row, sections
  in Settings, day headings in the audit trail.

## Less scrolling: Records, the ISA's and the Officer's Dashboard

Owner, 1 Jan 2027: fit each page "without scrolling too much", still readable,
logic unchanged. Records and the ISA's Dashboard first, the RACC Officer's on
2 Jan 2027; any other page waits for the owner's OK.
Design: `docs/superpowers/specs/2027-01-01-less-scrolling-design.md`.

- **Records pages its list**: 10 rows (default), 25 or All, kept in
  `localStorage` `nacc-records-rows`. In `Children.jsx` `visible` is the WHOLE
  filtered list and `shown` the page; only the rows and phone cards read
  `shown`. Export CSV, its logged count, the tiles and Previous/Next child must
  keep reading `visible`. Any change of search, tab, tile, filter or sort goes
  to page 1 (`listKey`); a background refresh does not. The page is kept in the
  history entry, so Back from a child returns to it. **A last page of five rows
  or fewer joins the page before it**: 11 to 15 children are one page.
- **The toolbar and column titles stick** inside `<main>`. The card is
  `overflow: clip`: `hidden` makes it a scroller and nothing sticks. The titles
  stick only while the table fits its card, which is measured.
- **"All set" is muted**, so a row that needs something is the coloured one.
  Psychologist caseloads start folded.
- **The console folds queues at zero** into one "Nothing waiting: ..." line
  (`foldClear`), and so does the Officer's casework desk.
- **Health, People, Workload and Security are four tabs of one card**
  (`ConsoleTabs`). All four stay mounted, `hidden`, or a Test's answer is lost
  on a switch. A tab wears a badge only when something inside wants a look. The
  lockout badge reads the queue, not the log, which keeps the newest five. The
  recovery-key warning stands above the tabs.
- **The Officer's Workload and Clinical team are two tabs of one card**, the
  console's own tab part (`DeskTabs` in `consoleParts.jsx`). Their
  pre-assessment card is one line when nothing is open, and only once the
  figures have loaded: a failed load must never read as "nothing waiting".
- **A zero is never red**: Reminders and the pre-assessment labels are muted
  at 0, on every role's Dashboard.
- **The assistant's first-time tip is a line under the header**, not a popover
  over the page. Under 1024px the round launcher slides away on scrolling down
  and returns on scrolling up, at the foot, on a new screen and for the keyboard.

## The public homepage

Owner, 28 Dec 2026 ("minimal as possible", approved from a mock).
`pages/home/Home.jsx`, a lazy chunk, at `/`.

- **`/` is the homepage signed out and the Dashboard signed in** (`ProtectedRoute`'s
  `guest`, given in `App.jsx`). Every other path still goes to
  `/login`. A signed-out tab opened by an email's button (`for=`) goes to
  `/login` too, and signing out ends there, not here.
- **One screen, and the heart is the stage**: Contact and the four kinds of care
  open one glass card on the sun. Sign in is the real `/login`, whose drawing
  lies in exactly the same place (`utils/embraceArt.js` sets the view for both),
  so only the card seems to appear. Change one page's placement, change both.
- **Contact is `GET /api/agency-contact/`**: public, read-only, the office
  address and contact details from Settings > Agency details and nothing else.
  Whatever the ISA types in those two fields is on the internet, and Settings
  says so. Never add a field to that answer without asking the owner.
- No child, case number, photo or figure belongs on this page.

## Before committing or bundling anything

Both of these, every time:

```
cd backend && .venv/Scripts/python.exe manage.py test --parallel 4   # 4,670 tests, ~30 s; DATABASE_URL unset
cd frontend && npm run lint && npm run build
```

**Tests hash passwords with MD5** (`settings.py`, only `if _TESTING`; 10 Oct
2026). PBKDF2 at Django's default costs ~0.22 s a hash and the suite hashes
thousands in setUp: the full run went from ~23 minutes to ~50 seconds.
Production hashing is unchanged - check `manage.py shell` still reports
PBKDF2 if this is ever touched. Nothing asserts a hash prefix; a test that
genuinely needs PBKDF2 sets it with `override_settings`.

**A test never reads the wall clock** (4 Oct 2026). Three failed only between
11 PM and midnight, Manila time (`TIME_ZONE`), and a run that straddles that
window fails them. A late-evening availability window, "now minus five
minutes" as today, and `next_weekday()` disagreeing with itself across one
morning. A test that needs a time pins `django.utils.timezone.now` with
`patch` (`localtime`/`localdate` follow it). To prove a test does not depend
on the clock, run it with the clock faked to Sat 23:58, Sun 00:02 and Wed
09:30. A faked-clock runner must keep "test" in `sys.argv`, or settings.py
turns throttling on and ~43 unrelated assistant tests fail.

**`npm run build` is not enough on its own.** Vite only reports syntax errors —
a reference to a deleted variable, or a hook left below an early return, builds
perfectly and then throws at runtime. Both have already happened here: removing
the AI layer left a `setPolishJob` call behind, and an inserted `useState`
landed under `if (!data) return …`, which crashed the child report for every
user until someone opened that page.

`npm run lint` catches both. It is already configured with
`plugin:react-hooks/recommended`, so `rules-of-hooks` is on and reports
*"Did you accidentally call a React Hook after an early return?"* by name.

After a change that spans several screens, load each one — a page that renders
nothing still exits `npm run build` with code 0.
