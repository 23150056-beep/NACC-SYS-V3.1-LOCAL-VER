# Owner's suggestion checklist: what exists, what is missing, what to build first

20 Dec 2026. Written as an analysis; everything in it has since been built
the same day - see section 8 for what was built, how it was checked and what
is still open. Every claim was checked against the code (file:line in the
reader notes). Local copy only
(SQLite, `run-local.bat`); Render, Neon, R2 untouched.

## 1. The checklist, grouped

The thirteen lines are really **five features**. Several lines say the same
thing in different words.

| # | Checklist line | Feature | Today |
|---|---|---|---|
| 1 | Date choosing by staff from the psychologist's logged availability | E. Booking | **Built** (month calendar, 3 Nov). Gap: only after the psychologist accepts |
| 2 | Notifications to psychologist, custodian, staff about the schedule | D. Notifications | **Mostly built**. Gap: SW gets no day-before reminder |
| 3 | Pre-Assessment: psychologist options (termination / follow-up / not yet) | A. "What next?" | Half: only "Not yet - save and quit" exists |
| 4 | Pre-Assessment: reopen the case if something needs it ASAP | C. Reopen | Missing for psychologists (403) |
| 5 | Google notification: findings/result when the report is uploaded | D. Notifications | Missing (bell line only, to the psychologist) |
| 6 | Report upload: automatic viewing as part of verification | D. Notifications | Missing (viewer exists, no read receipt, no auto-open) |
| 7 | Termination: if another service is needed, where/who/when/why + multi-reason checklist | B. Referral on closing | Missing (one reason, one free-text note) |
| 8 | Add record: pop-up message | E. Small UX | Half: end dialog only in some cases |
| 9 | Real-time automatic alert: no-show | D. Notifications | Missing (no-show is manual; nothing flags an unmarked past session) |
| 10 | Pre-assessment: "another next session", "another schedule" for continuity | A. "What next?" | Missing in the wizard (booking exists elsewhere) |
| 11 | Reopen case: recommend another session; reopen for staff | C. Reopen | Missing |
| 12 | Continuity button beside "Mark as completed" | A. "What next?" | Missing (two buttons there today) |
| 13 | After "Mark as completed": terminated? not yet? follow-up? | A. "What next?" | Missing (completion changes nothing on the case) |

## 2. What the code does today (the facts the plan rests on)

**Pre-Assessment completion** (`clinical/views.py:380-401`): `complete` sets
`status=completed` and `completed_at`, after checking a signed consent and at
least one instrument. It does not touch the child, does not close, does not
book. The wizard's last step (`PreAssessment.jsx:479-502`) has "Not yet - save
and quit for now" and "Mark as completed"; the completed card offers only
"Start another" and "Open child report". `PreAssessment` has **no outcome or
recommendation field** (`clinical/models.py:152-198`). A completed
pre-assessment is immutable; a re-assessment is a new row.

**Booking is ready to reuse**: `Appointment.purpose` already has Follow-up, and
`Appointment.pre_assessment` is an FK, so a follow-up can be linked to the
pre-assessment that led to it. Every offer goes through `booking.Diary`.
`/schedule?book=1&child=<id>` opens the booking drawer from anywhere.

**Termination** (`children/termination.py`, `TerminationRecord`): one
`reason_category`, one required `note`. Psychologists close from the CLINICAL
list, which includes "Referred to another specialist or service" (always
offered) and "Other". **A social worker cannot terminate**
(`is_admin_or_assignee`, `children/views.py:257`). Right after a completion,
the reasons a psychologist can pick are "Favorable pre-assessment, no sessions
needed", "Pre-assessment only", "Referred..." and "Other".

**Reopen** (`children/views.py` `reopen`): ISA and SW only, terminated cases
only. It sets the case active, back to pre-assessment, and **clears the
assigned psychologist**. Found while reading: the activity line is addressed to
`child.assigned_psychologist` AFTER it was set to None (`views.py:344` then
`:354`), so an ordinary reopen tells nobody. Likewise, when a psychologist
terminates, the line is addressed to the psychologist themselves, so **the SW
is not told that their child's case was closed**.

**Notifications**: psychologist (email + `.ics`, day-before SMS count),
SW (email + SMS on booking and on the psychologist's answer), custodian
(booked / day-before / moved / cancelled / missed texts). No email kind for a
report. No read receipt anywhere. No-show is set by hand; nothing looks for a
past session still marked "scheduled".

**There is no scheduler on the local copy.** The day-before reminders run from
a GitHub Actions cron (`.github/workflows/session-reminders.yml`, 03:00 UTC)
that calls the HOSTED demo. On `run-local.bat` nothing runs them unless someone
types the command. Anything "real-time" needs a decision here (section 5).

## 3. The proposed design

### A. "What next?" after a pre-assessment (lines 3, 10, 12, 13) - PRIORITY 1

The centre of the checklist, and most of it is reuse.

- **"Mark as completed" stays non-terminal.** Closing archives the child and
  withdraws open requests, and it needs a reason and a closing summary. It
  should never happen as a side effect of one button.
- **After completing, the wizard asks "What next for this child?"**, three
  choices, on the completed card (no new wizard step key: `STEP_CHOICES` is
  pinned in two places and a test):
  1. **Schedule a follow-up session** - books on the psychologist's own
     calendar through the existing month picker, with `purpose=follow_up` and
     `pre_assessment=<id>`. Offered only when a case referral is on file (the
     booking rule); otherwise it says why.
  2. **Close the case** - opens the existing terminate dialog with the reasons
     the record allows (pull `TerminateModal` and `terminate()` out of
     `Children.jsx` into a shared helper so it is one dialog, not two).
  3. **Decide later** - leaves the case open and records that.
- **The continuity button beside "Mark as completed"** (line 12): "Complete and
  schedule follow-up", which does steps 1 and 2 in one go, so the common path is
  one press. "Not yet - save and quit" stays where it is.
- **Record the decision**: additive fields on `PreAssessment`:
  `outcome` (`follow_up` / `close` / `undecided`, blank by default),
  `outcome_note`, `outcome_at`, `outcome_by`. The child's page and Monitoring
  show it ("Pre-Assessment: Completed - follow-up recommended").
- **"Another schedule"** (line 10): when a follow-up session is marked
  completed on the calendar, offer "Book the next session" there and on the
  child's page, so continuity is a loop and not a one-off.
- **Rules it must keep**: one save at a time (`useSingleFlight`), `useConfirm`
  before, `useNotice` after; booking only through `booking.py`; the demo seeder
  must produce outcomes that obey the same rules.

### B. Referral details when closing (line 7) - PRIORITY 2

- Keep `reason_category` single (the archive filter and `caseData.js` key off
  it). Add, additively:
  - `referral_reasons` - a list from a fixed catalogue, ticked in a checklist
    (multi-select, the "why");
  - `referral_to` (where: facility or service), `referral_contact` (who),
    `referral_date` (when).
- **Required only when the reason is "Referred to another specialist or
  service"**, hidden otherwise; checked by `termination.py` for the dialog AND
  the endpoint, mirrored in `caseData.js`, pinned by a test.
- Printed on the psychological report and shown on the closed record.
- Kept outside the polished closing summary, so Polish never rewrites it.
- Fix in the same change: the SW is told when a psychologist closes their case
  (bell line addressed to the SW, plus an email kind `case_closed`, case
  reference only).

### C. Reopen and "recommend another session" (lines 4, 11) - PRIORITY 3

- **A psychologist asks; the SW reopens.** Reopening is the ISA's and SW's by
  the owner's earlier decisions, so a psychologist gets a request, not a power:
  "Recommend reopening" on a closed case and "Recommend another session" on an
  open one, with a reason and an "urgent" tick.
- One new additive model, `CaseRecommendation` (child, from psychologist, kind
  `reopen` / `another_session`, reason, urgent, status, handled by, dates),
  addressed to the child's SW. It shows on the SW's Dashboard as a care gap
  ("Psychologist recommends reopening - urgent") and in Records' Needs
  attention, the same rule in both.
- The SW's "Reopen" then offers **"Keep the same psychologist"**. That must go
  through the assignment path (an `AssignmentRequest` the psychologist can
  accept at once, or auto-accepted because they asked), since nothing else may
  write `assigned_psychologist`.
- Fix in the same change: reopen tells the previous psychologist and the SW.

### D. Notifications (lines 2, 5, 6, 9) - PRIORITY 4

- **Report filed** (line 5): new email kind `report_filed` to the child's SW
  (and a bell line): "A psychological report was filed for C-0042. Open NACC
  SYS to read it." **The findings cannot be in the email**: no child name or
  clinical text ever goes to Brevo. Depends on question 6 below (can the SW
  read the report?).
- **Automatic viewing** (line 6): after a psychologist uploads, the report opens
  in the viewer before the upload is confirmed ("Is this the right file for
  this child?"), next to the existing pre-filing check. Optionally a read
  receipt (`ReportView`: who, when) so the psychologist sees "Seen by the SW on
  Dec 21". Depends on question 7.
- **No-show** (line 9): do **not** auto-mark a no-show: it is a claim about what
  happened and it texts the custodian. Instead, a session still "scheduled" 30
  minutes after its end becomes a flag for the psychologist ("Mark what
  happened: completed / no-show") on the Dashboard and the bell; when a no-show
  is marked, the SW is told (bell + email + SMS). Repeated no-shows (e.g. 2 in a
  row) become a care gap for the SW.
- **SW day-before reminder** (line 2): add the SW to `send_session_reminders`
  (email, optional SMS), opt-out per person like the other kinds.

### E. Smaller items (lines 1, 8) - PRIORITY 5

- **Add Record end dialog every time** (line 8): today a record saved with no
  psychologist ends with a toast. Always end with a dialog: case number, then
  "what to do next" from `brief_facts.next_steps` (referral, psychologist,
  consent, booking), with a button to open the record. A failed referral upload
  becomes a dialog too, not a toast.
- **New request pop-up for the psychologist**: poll pending requests every 60 s
  and on window focus, and show a persistent banner, not a toast.
- **Date choice before acceptance** (line 1 gap): optional "preferred first
  session" on the assignment request, picked from the asked psychologist's month
  calendar, booked only when they accept. Only if the owner wants it.

## 4. Order of work

| Order | Feature | Size | Why this order |
|---|---|---|---|
| 1 | A. What next? + continuity button + outcome fields | M | Five of the thirteen lines; the core clinical flow; mostly reuse |
| 2 | B. Referral details on closing + tell the SW on close | S-M | Self-contained, one additive migration, finishes the close path A opens |
| 3 | C. Recommendation / reopen request + reopen notice fix | M-L | New model and queue; design decisions needed first |
| 4 | D. Report-filed email, upload preview, no-show flag, SW reminder | M | Needs a scheduler decision and the sender-domain caveat |
| 5 | E. Add Record dialog, request banner, preferred date | S | Quick wins; can slot in anywhere |

Two bugs found on the way, worth fixing first regardless (small): reopen's
notice goes to nobody, and a psychologist's close does not tell the SW.

## 5. Things the checklist does not cover

- **A scheduler for the local copy.** No-show flags and reminders need
  something that runs every few minutes. Options: a loop started by
  `run-local.bat`, or a check run whenever the activity feed is read (as the
  acceptance-email sweep already does). The second needs nothing new running.
- **Who marks sessions completed.** "Sessions completed" as a closing reason,
  and the continuity loop, both depend on psychologists marking sessions
  completed. Today an unmarked past session silently stays "scheduled".
- **The email sender.** More email means more reliance on gmail.com via Brevo,
  which fails DMARC and lands in spam. An agency-domain sender should come
  before D.
- **Session notes for follow-ups.** Remarks exist; should a follow-up session
  require a note before it can be marked completed?
- **Custodian and follow-ups.** Booking a follow-up already texts the custodian
  (with consent). Confirm that is wanted for every follow-up.
- **Demo data.** Every new rule needs the seeder and `import_demo_data` to obey
  it, with a test through the real rule (the lesson in CLAUDE.md).

## 6. Questions for the owner

1. After "Mark as completed", must the psychologist choose what's next, or can
   they skip it?
2. Who books the follow-up: the psychologist, the SW, or either? One session at
   a time, or a series (e.g. weekly for 4 weeks)?
3. Can a psychologist reopen a case directly, or only ask the SW (proposed)?
   When it reopens, does it stay with the same psychologist?
4. "Reopen for staff": does it mean the SW reopens, the SW is told, or
   something else?
5. Closing with a referral: what are the reasons on the checklist (the agency's
   list)? Are where/who/when required, or optional?
6. Report filed: who should be told (the SW? the ISA?)? Today a SW may not be
   able to open a psychologist's report, so a notice may point at something
   they cannot read. Should the SW be able to read it?
7. "Automatic viewing": open the file on screen before filing, or record that
   the reader opened it (a read receipt), or both?
8. No-show: flag it for the psychologist to mark (proposed), or mark it
   automatically? Who is told, and how soon?
9. "Add record: pop up message": which moment, and what should it say?
10. Should the SW be able to pick the first session date when asking a
    psychologist, before they accept?

## 7. Owner's answers (20 Dec 2026) and what they change

Where this section and sections 3-6 disagree, this section wins.

| Q | Answer | What it changes |
|---|---|---|
| 1 | After "Mark as completed", offer a shortcut to terminate; skipping is allowed when unsure | A: the completed card offers **Close the case** (the existing dialog) and **Schedule a follow-up**; neither is required. A skip leaves the case open. `outcome` records which was chosen, blank if skipped |
| 2 | The psychologist and the SW both book; one session at a time or a series | A: the follow-up booking takes **a series** too (e.g. every week for N weeks). **New**: each date in a series is checked by `booking.Diary`; a date that cannot be booked is shown and skipped or moved, never booked past the rule |
| 3 | A psychologist cannot reopen a terminated case; it goes back to its SW. The psychologist's path is continuity, before closing | C: **no psychologist reopen request.** "Recommend another session" is the continuity feature (A) on an open case. `CaseRecommendation` is dropped |
| 4 | A SW reopens a terminated case only if it is their own | C: reopen is refused for another SW's case. **Conflicts with the 30 Sep rule** (Add Record offers "Reopen it - it becomes yours" for another SW's closed case) - see 7.1 |
| 5 | The closing list exists but allows one pick; make it several. Where / who / when are required | B: the reason list becomes **multi-select** (a new `reasons` list; `reason_category` keeps the first pick so the archive filter and exports still work, and the filter matches any pick). Every pick passes `termination.py`'s record check. Where / who / when are **required** |
| 6 | Tell people when a report is uploaded; SWs may read reports | D: a SW **can already read** their own children's reports (`PsychologicalReportViewSet` is scoped by `scope_to_visible`). Only the notice is missing: email kind `report_filed` + bell line to the child's SW, case reference only |
| 7 | Both | D: the uploaded file opens on screen before filing is confirmed, AND a read receipt (`ReportView`: who, first opened) shows "Seen by ..." |
| 8 | Flag it, and tell every user related to the child | D: a past session still "scheduled" is flagged; the flag and a marked no-show go to the child's psychologist and SW (bell + email; SMS for a marked no-show). See 7.1 for the ISA and the custodian |
| 9 | Proper wording | E: an end dialog after every Add Record (wording in 7.2) |
| 10 | Yes | E: the SW may pick a **preferred first session** from the asked psychologist's month calendar when sending the request; booked when the psychologist accepts if it still books, otherwise the psychologist picks another time |

### 7.1 Still open

1. **Another SW's closed case at intake.** Since 30 Sep 2026 Add Record lets a
   SW reopen ANOTHER SW's closed case when the same child comes back ("Reopen
   it - it becomes yours"). Answer 4 says only their own. Remove that, or keep
   it as the one exception for a returning child (then it goes to the ISA or
   the old SW)?
2. **Where / who / when for every closure, or only "Referred to another
   service"?** For "Adoption finalized" or "Sessions completed", where/who/when
   has no obvious meaning. Proposed: required for a referral, the ISA's case
   outcomes ask "where the child went" only.
3. **"Every user related to the child" for a no-show**: the psychologist and
   the SW, proposed. The ISA too? The custodian already gets the "missed" text
   when a no-show is marked the same day.
4. **A SW reopening their own case**: does the psychologist stay (asked again
   through an assignment request, accepted by them), or is the case left
   without one, as now?
5. **A series**: how many sessions at most, and how often (weekly, every two
   weeks)?

### 7.2 Add Record end dialog (proposed wording)

> **Record saved - C-0051**
> Ana Cruz's record is saved and is now in your Records.
> Next steps:
> 1. Upload the case referral - no session can be booked without it.
> 2. Ask a psychologist to take the case.
> 3. Record the custodian's signed consent.
> [Open the record]  [Add another record]  [Done]

The steps come from `brief_facts.next_steps`, so the dialog lists only what is
still missing, and it says "Request sent to Dr. M. Bulan" in place of step 2
when a psychologist was asked.

### 7.3 Order now

1. **A** - completion shortcut to close, follow-up booking (single and series),
   the continuity button, `outcome` fields, "Book the next session" after a
   completed follow-up. Unaffected by 7.1 except question 5.
2. **B** - multi-select reasons + required where/who/when + tell the SW on close.
3. **E** - Add Record end dialog; preferred first session on the request.
4. **D** - report notice + upload preview + read receipt; no-show flag and notices.
5. **C** - reopen own case only (after 7.1 Q1 and Q4); fix reopen's notice.

## 8. What was built (20 Dec 2026)

All five features, in the order of 7.3, each on branch
`claude/jolly-cerf-43fohj` of `NACC-SYS-V3.1-LOCAL-VER` (the repository that
deploys nothing live). Each was checked the same way before its commit: the
full backend suite, `npm run lint` (0 errors) and `npm run build`, then a
browser run as the roles involved against a throwaway seeded database. The
rules themselves are written up in CLAUDE.md, under the section named for each.

| Feature | Commit | Tests after | CLAUDE.md section |
|---|---|---|---|
| A - What next after a pre-assessment | `9e4870c` | 3,858 | "What next after a pre-assessment" |
| B - Several closing reasons, where/who/when | `7a6965b` | 3,871 | "Closing a case: two reason lists" |
| E - Add Record end dialog, preferred first session | `3793ddf` | 3,888 | "The record form", "Assigning a psychologist is asking" |
| D - Notices about reports and sessions | `88923a8` | 3,927 | "Notices about reports and sessions" |
| C - Reopening a case | `015bcfc` | 3,939 | "Reopening a case" |
| Fix - preferred time in agency time | `70d5bab` | (frontend only) | - |
| Demo data - four seeded closures | `8997392` | 3,946 | "Closing a case: two reason lists" |
| Fix - seeded closure dates and closers | `8ce9909` | 3,949 | - |

### 8.1 What each checklist line became

| Line | Built |
|---|---|
| 1. Staff choose a date from the psychologist's availability | The SW picks a **preferred first session** from the asked psychologist's month calendar when sending the request (E), and again when reopening (C). It books nothing; after accepting, the psychologist books it with one press, through the normal booking rule |
| 2. Notify psychologist, custodian, staff about the schedule | Already existed for bookings. Added: the SW's **day-before email** of tomorrow's sessions in their own records (D) |
| 3, 13. After "Mark as completed": terminate / not yet / follow-up | A **"What next for <name>?"** panel after completing: Schedule a follow-up, Close the case, or leave it ("Not sure yet? ... the case stays open"). The choice is recorded on the pre-assessment (`outcome`), set by the server only (A) |
| 4, 11. Reopen; recommend another session; reopen for staff | A SW reopens their own closed case (the 30 Sep intake takeover kept); the psychologist who had the case is **asked again** (a normal request, ticked by default), with an optional suggested session; an end dialog recommends booking the next session once they accept. A psychologist cannot reopen and is told who can (C) |
| 5. Notice when a report is uploaded | Email `report_filed` and a bell line to the child's SW, case reference only (D) |
| 6. Automatic viewing as verification | The chosen file **opens in the upload form**; Upload stays blocked until "I opened this file and it is the right report for <child>" is ticked. Same for case referrals, Word files included for SWs. Each report says **"Seen by ..."** (D) |
| 7. Termination: where / who / when, several reasons | Reasons are **multi-select** for both roles; Where / Who / When are **required on every closure**; the SW is emailed `case_closed` when someone else closes their case (B) |
| 8. Add record pop-up | **"Record saved - C-xxxx"** end dialog with the request sent, the preferred time and the next steps; Open the record / Add another record / Done (E) |
| 9. No-show alert | A session left "scheduled" 30 minutes after it ends is **flagged** (never marked) and the psychologist and SW are told (bell + email, only for sessions that ended within 48 hours). A no-show marked by someone else tells the SW by bell, email and text. Care gaps: "Session not marked", "Missed two sessions in a row" (D) |
| 10, 12. Another session for continuity; button beside "Mark as completed" | **"Complete & schedule follow-up"** beside "Mark as completed"; follow-ups book **one session or a series** (2-12, every 1 or 2 weeks), each date checked by the booking rule and a date that cannot book skipped and shown; **"Book the next session"** on a completed session card (A) |

### 8.2 How the open questions in 7.1 were settled

The owner said "start feature C" with these defaults stated; none was
contradicted.

1. **Another SW's closed case at intake**: kept as the one exception (it
   becomes the reopener's; the old SW is told).
2. **Where / who / when**: required on **every** closure, as the owner's answer
   5 said. Making them required for referrals only is a small change if wanted.
3. **No-show, who is told**: the psychologist and the SW. Not the ISA; the
   custodian keeps the existing same-day "missed" text.
4. **Reopening own case**: the previous psychologist is asked again through a
   request; nothing but acceptance gives the child back to them.
5. **A series**: 2 to 12 sessions, every week or every two weeks.

### 8.3 Found and fixed along the way

- **The reopen notice went to nobody**: it was addressed to the psychologist
  field just after it was cleared. Now the SW is told when someone else
  reopens their case (C).
- **A SW could not preview a Word referral** before uploading: the check that
  shows the file refused Staff. They may now use it for their own children,
  with the report-content check left off (D).
- **Preferred times read in the computer's own zone**: a computer not on
  Philippine time showed 8:30 AM as 12:30 AM, and booking it sent the wrong
  hour. Now read and booked as Manila time everywhere; checked in a browser on
  UTC, Manila and Los Angeles clocks, and the booked session landed at exactly
  the requested time (`70d5bab`).
- **Seeded closures did not add up** (`8ce9909`). Both psychologist closures
  went to Marivic Bulan; the referral files read the day the seeder ran, so a
  closed case's referral was filed after it closed; and closures were
  back-dated a fixed 10-55 days, so a case could be closed before sessions and
  notes it held, or before its own intake. Now the second psychologist closure
  goes to a different psychologist (Anabelle Suguitan on a fresh seed),
  seeded referrals are dated the day after intake, and each closure falls 1-7
  days after the child's latest session, remark, self-report, pre-assessment
  or referral, never later than today. Reports and treatment plans do not
  count: their dates are the seeder's run time. Tests in
  `children/tests/test_demo_closures.py` hold all three.

### 8.4 Still open

- **Nothing runs on a schedule on the local copy.** The unmarked-session check
  runs at most once a minute when someone opens a page; the SW's day-before
  email and the reminders run only when `manage.py send_session_reminders` is
  run (the GitHub Actions job reaches the hosted demo only).
- **No email has been seen in a real inbox.** Locally every email is a log line;
  the new kinds (`case_closed`, `report_filed`, `session_unmarked`,
  `child_session_unmarked`, `session_no_show`, `child_no_show`,
  `sessions_tomorrow`, `case_reopened`) need a check with a Brevo key. The
  gmail.com sender still fails DMARC (section 5).
- **The SW's no-show text** (`no_show_sw`) has not reached a handset: the demo
  SW has no verified number.
- **"Seen by" in the reader's own view** leaves the reader out, so the SW who
  just opened a report still reads "Not opened by anyone else yet" there; the
  psychologist's list shows them. Fine as it is unless the owner says
  otherwise.
- **The shared confirm dialog** uses `disabled` rather than `aria-disabled`
  while it works (existing, not changed here).
- **Demo data**: `seed_demo_data` now closes four steady-cohort cases through
  `termination.close` (two by two different psychologists, two by the ISA,
  each social worker holding at least one, each dated after the child's own
  history), so the archive and reopen screens can be tried straight away.
