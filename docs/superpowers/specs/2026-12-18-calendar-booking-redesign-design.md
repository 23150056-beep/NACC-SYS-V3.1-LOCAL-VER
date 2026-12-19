# Calendar & booking: one page, a side panel, and the fixes

Owner's request, 18 Dec 2026: "improve the layouts of Calendar & booking page,
make it easier to see all in one page, add dynamic features". Audited first
(screenshots of every role at 1440, 1100 and 390, and a read of
`pages/Schedule.jsx`). From the options he chose:

- **Layout A1**: calendar with a side panel.
- **Features**: all four groups. Quick wins 1-7, the Needs booking worklist (8),
  open-slot shading and who is free (9, 10), and drag, live refresh and
  outcomes (11, 12). The printable day sheet (13) was not chosen.
- **Fixes**: all eleven, C1-C11.

Nothing about who may do what changes. Every rule below already exists on the
server. The page only stops hiding things the server allows and stops offering
things it refuses.

## Rules this work keeps (not negotiable)

- **`booking.Diary.errors_for` is the only judge of a bookable time.** Shading,
  who is free, the suggested slot and drag all ask the server (`/month/`,
  `/psychologists/`, `/next-slots/`, `PATCH`). The browser never works out
  "open" by itself.
- **Names are masked.** Every row goes through `scheduleName()`. For a SW,
  another worker's child is "C-0042 · Ref. E. Pascua" in the panel, the agenda
  and drag alike. `child_name` is never read raw.
- **Role lists come from `config/roles.js`.** Inline `role === 'Administrator'`
  comparisons in Schedule.jsx are replaced as they are touched.
  - Outcomes: `RECORDS_OWN_SESSION_OUTCOMES`, and the session must be the
    user's own unless they are the ISA.
  - Availability and leave writes: the ISA for anyone, a psychologist for
    themselves.
  - The Officer can book, move and cancel scheduled sessions, but never records
    outcomes or edits availability.
- **Every write is confirmed.** Writes ask first through `useConfirm()`.
  Destructive ones keep their ConfirmDialog. Drawers and cards use the shared
  `Drawer` and `Modal`. Busy buttons use `aria-disabled`. Times use `clock()`
  and `clockRange()`; dates use a written-out format.
- **Deep links keep working**: `?book=1&child=`, `?availability=1` and
  `?appointment=<id>`.
- **No second rule anywhere.** No new booking rule, and no new status move. The
  lifecycle table (`scheduling/lifecycle.py`) decides corrections.

## The layout (A1)

```
┌ Calendar & booking  [Psychologist ▾] [● sched ● done ● no-show ○ cancelled] [Only mine] [+ Book] ┐
├ Away this week: M. Bulan Dec 21-23 ────────────────────────────────────────────────────────────┤
│ ◀ Today ▶  December 2026      Month | Week | Day | Agenda │ [Today] [Needs booking] [Availability]│
│                                                           │                                     │
│   calendar fills the height of the window (no 620px cap)  │  panel ~360px, scrolls by itself    │
│                                                           │  booking form opens HERE            │
└───────────────────────────────────────────────────────────┴─────────────────────────────────────┘
```

- **From 1100px wide** the panel sits beside the calendar.
- **Below 1100px** the panel becomes tabs above the calendar: Calendar, Today,
  Needs booking, Availability. Booking stays a full-screen `Drawer`.
- **The open panel tab is in the address** (`?panel=today|needs|availability`),
  so Back and links work.
- **The panel's tabs depend on the role:**

  | Role         | Today | Needs booking | Availability                                        |
  |--------------|-------|---------------|-----------------------------------------------------|
  | Psychologist | yes   | no            | "My availability" and "My leave" (editable)          |
  | SW           | yes   | yes           | every psychologist, read only                        |
  | Officer      | yes   | yes           | every psychologist, read only                        |
  | ISA          | yes   | yes           | every psychologist, editable                         |

- **Clicking a day** (month cell or "N sessions") opens that day's full list in
  the Today tab, retitled to that date.
- **Booking happens inside the panel** on a wide screen (the same form, the
  same `BookingMonth`), so the calendar stays visible. On a narrow screen it is
  a Drawer, as today.
- **The "Back to Calendar" page swap is gone.** A psychologist's availability
  page opens inside the Availability tab (`?panel=availability&psy=<id>`).

## Work packages

Three phases, each finished, tested and shown before the next starts.

### Phase 1: toolbar, calendar and fixes (no new endpoint)

**WP1a. Split Schedule.jsx** (about 1,663 lines), with behaviour unchanged.

Into `pages/schedule/`:
- `useScheduleData.js` (the loads, `refresh`)
- `ScheduleToolbar.jsx`
- `ScheduleCalendar.jsx` (react-big-calendar, formats, event style)
- `BookingForm.jsx` (the drawer body, so it can sit in a panel or a Drawer)
- `AvailabilityForm.jsx`, `LeaveForm.jsx`
- `AppointmentCard.jsx`
- `AvailabilityPanel.jsx` (today's sub-page and cards)

`Schedule.jsx` keeps the composition. Done means: the existing scheduling
frontend paths render identically (screenshots before and after, all four
roles), and lint and build pass.

**WP1b. One toolbar row** (C9, B2, B3, B6).
- The psychologist filter is about 260px.
- The status legend becomes toggle chips (`aria-pressed`) that hide or show
  each status. Cancelled is hidden by default.
- "Only my children" for a SW, read through `works_record` data already on the
  row: `name_hidden` false means theirs.
- Book stays on the right. "Add availability" moves into the Availability tab.
- Each psychologist gets a stable colour (by id, from a fixed palette of 8 that
  clears AA). It shows as a left edge on each event whenever more than one
  psychologist is shown. The status colour stays the fill.
- The "Away this week" banner is built from the leave already loaded. Each name
  is a button that filters to that psychologist.
- The calendar toolbar gets icon arrows with labels ("Previous month") and
  stays one row on a phone.

**WP1c. Calendar readability** (C1, C2, C3, B4, B5).
- Height fills the window minus the header (CSS `calc`, at least 520px).
- Week and Day `scrollToTime` is 8:00 AM, and `min` stays midnight so evening
  sessions can still be reached.
- Add the Agenda view (`CAL_FORMATS.agenda*` already pinned).
- Month cells show "N sessions" plus up to 6 status dots instead of 2 chips and
  "+N more". The cell's accessible name starts with its visible text. Clicking
  opens the day list (in the panel, or in a Modal before phase 2).
- Week and Day event titles become two lines (time and name, then purpose),
  with the full text in `title`.

**WP1d. Fixes** (C4-C8, C10, C11).

- **C4, corrections.** The appointment card gets footers for completed, no-show
  and cancelled sessions, exactly by the lifecycle table:
  - completed to no-show and no-show to completed (Correct to No-show or
    Completed), and either to cancelled ("Cancel as a correction");
  - only for roles in `RECORDS_OWN_SESSION_OUTCOMES`, with a psychologist on
    their own session only;
  - a SW gets nothing on a recorded outcome, which matches the server's 403.

  These are new frontend paths onto existing actions
  (`POST /appointments/<id>/complete|no_show|cancel/`). Confirm through the
  existing OUTCOME_CONFIRM wording, plus correction wording. A 409 or 400 shows
  the server's sentence and reloads.
- **C5, leave.** The leave section and "Record leave" show even with no
  availability blocks. A psychologist with no blocks still gets a card for the
  ISA, from `/psychologists/` plus the blocks, not the blocks alone.
- **C6, dates.** Leave and one-off dates are written out ("Mon, Dec 21, 2026").
- **C7, one way to pick.** A psychologist card filters the calendar to them and
  opens their availability in the panel. One gesture, and the dropdown follows
  it.
- **C8, one view of availability.** The psychologist sees weekly patterns too
  (the ISA's grouped view, `patternsOf`). One-off dates and leave are listed
  under the patterns.
- **C10, accessibility.**
  - Icon buttons get `aria-label` ("Edit Monday 8 AM-5 PM window").
  - Cards become real buttons with `racco-btn`.
  - The three drawer submits and Completed/No-show move from `disabled` to
    `aria-disabled` (the press explains what is missing in a toast).
- **C11.** The Availability list marks an unverified psychologist "Not yet
  verified, cannot be booked", so it agrees with the booking picker. The
  `follow_up_overdue` and `no_upcoming_appointment` care gaps link to
  `/schedule?book=1&child=<id>` (`utils/careGaps.js`).

**Tests for phase 1:**
- The existing backend suite, unchanged; no backend change except possibly
  none.
- Frontend: lint and build.
- A Playwright pass of all four roles at 1440, 1100, 390 and 320, plus axe-core
  on /schedule. Only the two known react-big-calendar violations are allowed.
- The correction footers are clicked through as the ISA, a psychologist, an
  Officer (who sees none) and a SW (who sees none on an outcome).

### Phase 2: the side panel and Needs booking

**WP2a. The panel** (layout above).
- **Today:** today's sessions in time order with a "Next: 9:00 AM, in 20 min"
  line, the selected day's list when a day is clicked, and "Away today".
- **B7, quick outcomes on Today rows.** A psychologist's past, still-scheduled
  sessions get Completed and No-show buttons, the same as the card (same
  confirm, same server action).
- **Booking in the panel.** The panel is not a dialog, so focus management is
  done by hand. Opening the panel moves focus to its heading. Escape (or
  Cancel) closes it and returns focus to the opener, as `Drawer` does. Below
  1100px it is the `Drawer`, unchanged.

**WP2b. Needs booking** (B8). Uses data already loaded, with no new endpoint.
- **Which children:** the visible children (`useChildren`, already scoped)
  that are active, have `has_case_referral` and an `assigned_psychologist`, and
  have no scheduled appointment from now on.
- **The appointment check** reads one extra call:
  `GET /appointments/?from=<today>&to=<today + 12 months>`, filtered to
  scheduled in the browser. The endpoint already takes `from`/`to` and is
  scoped.
- **Order:** oldest last session first ("Never booked" at the top).
- **Who gets it:** `KEEPS_RECORDS` roles. A SW sees only their own children,
  because `/children/` is already theirs. The Officer and the ISA see all.
- **Each row:** child (`scheduleName` rules), psychologist, last session, and
  "Find a time". "Find a time" asks `GET /availability/next-slots/?child=` for
  that row only, when pressed, and offers up to 3 times. Picking one opens the
  booking form with child, psychologist, day and time filled. Booking still
  goes through the form's confirm and `POST /appointments/`.
- **Count badge:** the tab shows the count, matching the Records "Need
  something" wording.
- **Records agreement:** the count must equal what Records' care gap
  `no_upcoming_appointment` would say for the same child set. Check it in the
  browser test against `/reports/dashboard/`. If the two rules differ, follow
  `care_gaps.py` and write down why.

**Tests for phase 2:**
- A Playwright script books from a Needs booking row as a SW. The row
  disappears after the save and the count drops.
- A SW never sees another worker's child in the list.
- The Officer sees every child.
- Axe-core on the panel in every tab.

### Phase 3: shading, who is free, drag, live refresh

**WP3a. Open-slot shading** (B9).
- **When it shows:** when ONE psychologist is shown (theirs, or picked in the
  filter), each month day is shaded open, full, away or off, with "8 open".
- **Source:** `GET /availability/month/?psychologist=&month=` with no child,
  one call per month on screen.
- **Check the no-child case first.** Today the endpoint may require a child
  or treat the referral rule specially. If it cannot answer without one, add
  an explicit "no child" mode to `month_view`. Same `Diary`, referral rule
  skipped and said so in the answer. A test holds equivalence with `/slots/`
  for every day. Any backend change here updates the route table and the
  pinned query count (5).
- Shading is legend-explained and colour is never the only signal: the count
  is written.

**WP3b. Who is free** (B10). In the Availability tab for `KEEPS_RECORDS`,
`GET /availability/psychologists/` with no day. It already stops at each one's
first open day. Each psychologist shows the earliest opening ("Mon, Dec 21, 8:00
AM") or the server's label. The list is greyed and ordered as the picker does,
and it fails open on an error. Clicking a psychologist filters to them.

**WP3c. Drag to reschedule** (B11).
- **The addon:** react-big-calendar's `withDragAndDrop` and its CSS, in Week
  and Day only (month drag would change only the day and pick a time silently).
- **Which events drag** (`draggableAccessor`): scheduled, not `name_hidden`, in
  the future, and movable by this role (the card's Reschedule rule). Resize is
  off, because length is kept.
- **On drop:** confirm "Move C-0042 to Tue, Dec 22, 10:00 AM?", then
  `PATCH /appointments/<id>/` with the new start and the stored
  `duration_minutes`.
- **On refusal (400 or 409):** the event springs back and the server's sentence
  is shown in a toast and an inline alert in the panel. Nothing is moved
  optimistically before the answer.
- **Keyboard:** the card's Reschedule stays the keyboard path. Drag is a
  pointer shortcut, not the only way.

**WP3d. Live refresh** (B12).
- **When it re-reads:** appointments and leave every 60 s while the tab is
  visible, and on `visibilitychange` to visible. It joins a request already
  out, and drops a reply older than the newest request (sequence number).
- **When it waits:** never while a form, the card or a drag is open (it
  resumes after).
- **Feedback:** a quiet "Updated just now" in the toolbar, and nothing
  announced unless something changed. Polling only; no websockets.
- **Cost:** one appointments query set a minute per open tab. The appointments
  list query count is pinned already.

**Tests for phase 3:**
- Backend: tests for any `month_view` change (equivalence, access, query
  count), plus the route table if touched.
- Browser:
  - shading matches what booking offers on 3 sampled days;
  - a drag that should be refused (onto leave) springs back with the reason;
  - a legal drag moves the session and the custodian text and toasts follow as
    for Reschedule;
  - a second tab's booking appears within 60 s.
- Axe-core again.

## Execution

- Each phase is a workflow: Sonnet workers build, an Opus reviewer reads the
  diff against this note, then a browser verification pass with screenshots for
  the owner.
- Commits are as Reynold, on `claude/exciting-brown-vn5b3c`.
- `cloud-setup` is pushed only when the owner says so.
- CLAUDE.md "Booking and the calendar" is updated at the end of each phase.

## Risks and open points

- **The panel narrows the month view.** At 1366 the calendar is about 900px,
  so cells are about 125px. The month view is counts and dots precisely
  because names cannot fit. Agenda is the readable list.
- **The 12-month appointments read for Needs booking** is one unpaginated list.
  Fine at this agency's size (a few hundred future sessions). If it grows, a
  small `needs-booking` endpoint built on `care_gaps` replaces it.
- **The drag-and-drop addon brings its own CSS and markup.** It must not add
  axe violations beyond the two known ones. If it does, drag ships off and the
  card's Reschedule stays.

## Phase 2 decisions (18 Dec 2026, before building)

**Needs booking reads the server's care-gap rule, not a browser copy.**
The plan above had the browser work the list out from `/children/` and a
12-month appointments read. That would be a second statement of a rule that
already exists: `care_gaps._booking_gaps` (`no_upcoming_appointment`,
`follow_up_overdue`), which the Dashboard, Records' "Need something" and the
assistant's `list_care_gaps` all read through `alerts_for`. So:

- **New endpoint `GET /api/schedule/needs-booking/`.** It is explicitly
  routed, so a deploy probe can tell it from a 404.
  - **Who can call it:** `capabilities.KEEPS_RECORDS` only (a SW, the RACC
    Officer, the ISA). A psychologist gets 403 and nobody signed in gets 401.
  - **Which children:** the asker's `scope_to_visible` active children, put
    through `alerts_for(request, ...)` and kept to the two booking gap types.
  - **What each row carries:** `child_id`, `child_name`, `case_number`,
    `psychologist` (id and name, or null), `has_referral`, `last_completed`
    (date or null), `overdue` (bool), and `bookable`. A child is bookable when
    it has both a referral and a psychologist.
  - **Order:** bookable rows first, then overdue, then never seen, then the
    oldest last session.
  - **Pinned:** the query count, and the route table (every role decided).
  - **The equivalence test:** the endpoint's child ids equal the
    `care_gaps` booking gaps in `/reports/dashboard/` for the same user.
- **The tab** shows the bookable rows with "Find a time"
  (`/availability/next-slots/?child=`, asked for that row only, when pressed,
  offering up to 3 times; picking one opens the booking form filled in).
  Rows that cannot be booked yet are listed under "Can't book yet" with the
  reason (no case referral, no psychologist) and a link to the record. The
  tab's count is the bookable rows.
- **Names:** the list holds the asker's own visible children only, so names
  are shown. This is the same scope as Records.

**The panel, concretely.**
- **From 1100px wide** the page is a two-column grid: calendar on the left,
  the panel on the right at about 360px, with its own scroll.
- **Below 1100px** a tab strip (Calendar, Today, Needs booking, Availability)
  shows one at a time.
- **`?panel=`** holds the tab. The default is Today; on narrow screens the
  default is Calendar.
- **The Availability tab** hosts the existing availability cards and the
  psychologist page (`?psy=`). The page swap goes away at every width.
- **Clicking a day** shows that day's list in the Today tab, with
  "Back to today". The `DayList` modal is retired.
- **Booking (wide screens):**
  - The form replaces the panel's content, with a "Book" heading and Close.
    Focus moves to the heading on open.
  - Escape or Close returns focus to the button that opened it. A form with
    input asks before closing.
  - Every existing behaviour of the form (month, picker, refusal re-ask,
    confirm, single flight) is unchanged.
- **Booking (narrow screens):** the form stays the `Drawer`.
- **Availability and leave forms** stay drawers at every width.
- **Today** lists today's sessions, with a "Next: 9:00 AM, in 20 min" line
  and "Away today".
  - On a past, still-scheduled session, the session's own psychologist (and
    the ISA) see Completed / No-show buttons. They use the card's rule,
    extracted to one helper that both the card and the row import.
  - These buttons take the same confirm and the same server action as the
    card.

## Phase 3 decisions (18 Dec 2026, before building)

- **No backend change for shading.** `month` already answers without a child:
  `Diary.load` treats `child=None` as `referral_ok`, so no day is held back
  by the referral and `blocked` is false. Access is unchanged (a psychologist
  asks about themselves only, so their own calendar shades; anyone else is a
  404). The route table and the pinned five queries stay as they are. A test
  is still added: with no child, every day's `slots` equals `/slots/` for
  that day (the existing equivalence test covers a child; this one pins the
  case the Calendar now relies on).
- **Shading is the Month view only**, when exactly one psychologist is shown
  (the psychologist's own calendar, or one picked in the filter, or `?psy=`).
  Each cell gets a state class (open / full / away / off / past) and a
  written word: "8 open", "Full", "Away", "Day off". The word is part of the
  day button's accessible name, after the visible text. A legend line under
  the calendar says what the shades mean. The month answer is cached per
  (psychologist, month) for the page and dropped on every booking, move,
  cancel and live refresh. The panel's booking form keeps its own month
  request; the two are not shared, so neither can show the other's stale key.
- **Who is free** lives at the top of the Availability tab for
  `KEEPS_RECORDS`: one `/availability/psychologists/` call with no child and
  no day. The picker's `blocked` path cannot happen without a child. Rows are
  in the picker's order, open first. Each row reads "Next open: Mon, Dec 21,
  8:00 AM" (`next_open` with its first time from the month answer is NOT
  fetched; the day alone, written out, is enough) or the server's label. A row
  is a button that filters the calendar to that psychologist (`?psy=`). On an
  error the section says it could not load and offers Try again; nothing is
  greyed.
- **Drag** uses `react-big-calendar/lib/addons/dragAndDrop` (already in the
  installed package; no new dependency) in Week and Day only. Resize off.
  `draggableAccessor` is the card's own Reschedule rule extracted to one
  helper (`canReschedule`), plus status scheduled, start in the future and
  not `name_hidden`. A drop asks through `useConfirm`, then PATCHes `start`
  with the stored `duration_minutes`; nothing moves on screen until the 200.
  A refusal shows the server's sentence in a toast (an error toast is already
  `role="alert"`) and the event stays where it was. Live refresh pauses while
  a drag is in progress. If the addon adds an axe violation that cannot be
  fixed in our CSS, drag ships off and that is reported.
- **Live refresh** re-reads appointments, today's sessions, upcoming leave,
  the shading month and (when its tab is open) Needs booking, every 60 s while
  `document.visibilityState` is visible and once on becoming visible. It skips
  a tick while the booking form, an availability or leave drawer, the card,
  a confirm dialog or a drag is open, and runs on the next tick after. One
  request set at a time; a reply older than the newest is dropped. The
  toolbar shows "Updated 2 min ago" in small grey text (not a live region),
  and the calendar must not jump: the view, date and scroll stay put.
