# Less scrolling: Records and the ISA's Dashboard

Owner, 1 Jan 2027: fit each page "without scrolling too much", still readable,
with "the current logics of the system". Asked to start with these two pages;
the others wait for the owner's OK after seeing them.

Presentation only. No endpoint, permission, rule, wording of a refusal or saved
value changes. Measured at 1440 x 900 on the demo data, height of `<main>`'s
content: Records 1,756 px for a social worker, 2,998 for the ISA; the ISA's
Dashboard 2,200; Records on a 390 px phone 3,111. About 812 px are on screen.

## Rules

- Text never gets smaller. Space comes from padding, from two lines that fit on
  one, and from empty space.
- What is urgent is never behind a click. What is folded says what is in it.
- Nothing is removed.

## Records

- Ten rows a page, with 25 and All; the choice is kept in this browser
  (`nacc-records-rows`). Search, tiles, filters, sort, Export CSV and
  Previous/Next child work on the WHOLE list, never on the page shown.
- A change of search, tab, tile, filter or sort goes back to page 1. A list that
  shrinks under the page clamps to its last page.
- A row is about 52 px: day and time of the next session on one line, less padding.
- Summary tiles: number beside its label.
- The toolbar and the column titles stay in view while the list scrolls.
- "All set" is quiet; a row that needs something keeps its colour.
- Phone cards: psychologist and next session as one plain line; chips only for
  something to act on.
- Psychologist caseloads start folded to one line.
- Placeholders while the first list loads, never an empty list.

## The ISA's Dashboard

- A queue at zero is a word in one "Nothing waiting" line under its group; only
  queues with something in them are tiles (`foldClear`).
- System health, People & access, Workload and Security log are four tabs of one
  card. Each tab shows what would make somebody open it (rows to check, warnings).
  All four stay mounted, so a test's result survives a change of tab.
  `/?section=health` opens the health tab. The recovery-key warning stands above
  the tabs, always in sight.
- The pre-assessment figures and the clinical team sit side by side.

## The RACC Officer's Dashboard (2 Jan 2027)

Owner, after seeing every role's screens: shorten it the same way, and do not
leave one child alone on a second page of Records.

- The casework desk's queues at zero fold into the same "Nothing waiting" line.
- Workload and Clinical team are two tabs of one card, Workload first. The tab
  part is the console's, shared, not a second copy.
- The pre-assessment card is one line when nothing is open. It says so only once
  the figures have loaded. With something open the three figures stay, flatter.
- If the desk cannot be loaded the clinical team is still shown on its own.

## Records: a small last page (2 Jan 2027)

A last page of five rows or fewer joins the page before it, so 11 to 15 children
are one page and 16 are two. "Rows" is offered from 16 children: below that every
choice shows the same list.
