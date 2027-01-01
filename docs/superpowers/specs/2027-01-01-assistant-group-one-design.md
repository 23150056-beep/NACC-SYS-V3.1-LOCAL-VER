# The assistant, group one: a to-do list for every role, how-to help, and "Did you mean"

1 Jan 2027. **A plan; nothing here is built.** The owner asked for suggestions
(30 Dec 2026) and said to go ahead with a detailed plan for the first group.
Mock-ups: a private Design canvas, "NACC SYS assistant: help for every role".

## What it is for

Four gaps, by who meets them:

| Role | Today | After |
|---|---|---|
| ISA | A greeting and nothing else (`greetingOnly`) | What is broken and who is waiting on them |
| RACC Officer | Every child with a gap, so the badge can reach the whole caseload | The records stuck on a decision, then one line for the follow-ups |
| Social worker, psychologist | "How do I...?" is answered with the list of questions it takes | The steps, and a button to the screen |
| Everybody | An unclear question gets the same list | Up to three likely questions to press |

All four work by fixed rules. No model text is added, so nothing can be
invented. The to-do lists and the how-to list (browsing it, not typing) also
work while the assistant is switched off.

Written from a reading of the code, then attacked by two reviewers; their 18
findings are folded in below.

## What must not change

- `prompts.CHAT_SYSTEM`, the ten tools, their descriptions, schemas and the
  tools payload. Both counts of ten are asserted in tests.
- The assistant never changes a record. Every button opens a screen.
- What a role may see. The Officer's desk carries nothing of IT's
  (`test_casework_overview.py`), and reads its own endpoint.
- No child's name reaches the model. Wording rules cover English and Tagalog.

## 0. A simpler look, first

Owner, 1 Jan 2027: "the current have too much details when I open it". Measured
on a local copy at 1440 as all four roles, with the notice the demo shows: 98 to
119 words and 10 to 12 controls on opening. For the social worker it also gave
two numbers at once, "18 things need you" beside "Go through 2 children". The
design below is 24 words and 8 controls. Mock-ups: the canvas page "Simpler look".

- **Opening**: the orb, "Good evening, <name>", ONE button ("18 children need
  you"), two questions (one for the role, and "How do I...?"), the box. Nothing
  waiting: the button becomes one quiet line, "Nothing is waiting on you".
- **One number.** It counts what this person can act on, and is the same in the
  button, the list behind it, the one-by-one walk and the badge.
- **The list is behind the button**: plain rows with one action each, then
  "Show N more". "Go one by one" sits at its top. The ISA's "Good to know" and
  the Officer's workload are in there, folded. On a child's record the opening
  offers that child instead.
- **Header**: the word "Assistant", a More button and Close. More holds New
  conversation, Keep beside the page, Full screen and What can I ask?. The
  status line appears only when something is wrong.
- **The notice about the outside service stays in sight**, as one line under the
  box with Details. Details says what is masked and that buttons send nothing.
  It is never folded away completely: staff are typing about children. Where the
  model runs on this machine the line says "English or Tagalog" instead.
- **Answers**: no orb or frame on each one. The heading and the filter beside it
  say what was understood, which is what the "Looking up..." line was for; an
  answer with no filter keeps that line. One follow-up, no strip of starters
  under it, and "Did this help?" as two small icons.
- Colour for meaning only: amber stays for a row somebody is waiting on.

Everything in the sections below is drawn in this look. Nothing is removed that
cannot be reached in one press more.

## 1. One copy of the desk figures (groundwork)

`useOverview` keeps its answer inside the Dashboard's console or casework desk,
so nothing outside `/` can read it. A second copy in the panel would mean two
requests and two answers that can disagree.

- A `DeskProvider` beside `CensusProvider` holds the one answer:
  `/admin/overview/` for the Administrator, `/casework/overview/` for the
  Officer, nothing for anybody else. `AdminConsole` and `CaseworkDesk` read it.
- **When it asks**: after sign-in; every time the Dashboard opens, as today;
  when the panel opens or the tab comes back with a copy over five minutes old;
  every five minutes; 1.5 s after a save. Not every minute: the console costs up
  to 31 queries, the desk 10. Never while hidden, idle, or under an open dialog
  (the census's own rule).
- **One read per action.** Verified and Transfer already re-read at once and
  also raise `nacc:write`; the timed read is skipped when a fresh one started
  after that write. The assistant switch in Settings raises no `nacc:write`, so
  it asks by name.
- Cleared when the account changes; a late reply for the old account is dropped.
- **Health is judged in one helper** (`utils/deskHealth.js`), used by the card
  and the list. A failed Test lives in the card's own state today and is lost on
  leaving the page; it moves to the provider and is passed in.
- **Links that do not exist yet**, each used up on opening like `/users?new=1`
  and ignored for a role without the thing: `/?do=transfer` and `/?do=caseload`
  (`&from=<id>`) for the two drawers, `/?queue=<key>` to open a tile's rows,
  `/?section=health`.
- **Two small additions to the overview answer**: for "held by an unavailable
  account", how many are a social worker's and how many a psychologist's, with
  the holder's id when there is only one; for duplicates, how many groups hold a
  record that can really be removed (`what_keeps_it`). Both inside the pinned
  query ceilings, or the pin is raised knowingly.

## 2. The ISA's to-do list

**"Needs you" holds only what the ISA can finish**, one row per kind, in this
order; the badge counts the rows:

1. A health row that is Broken by its set-up
2. The server reset key is still set (it is in no queue today)
3. Psychologists to verify -> `/users?tile=verify`
4. Requests with no answer, or declined with nobody asked since -> `?queue=`
5. Records held by an unavailable account: a social worker's ->
   `?do=transfer`, a psychologist's -> `?do=caseload`; two buttons when both
6. Children with no social worker -> `?queue=`
7. Names to fix -> `?queue=`
8. Duplicates that can be removed -> `?queue=`

**"Good to know" is not counted**: new accounts, lockouts, temporary passwords
not changed, duplicates that must stay, and health rows only time clears (email
that used the backup sender, the daily text limit, two halves mid-deploy). A
count that cannot reach zero stops being read.

This reverses "the ISA has no board" (24 Dec 2026), on the owner's word.

## 3. The RACC Officer's list

- The four casework queues first, with the links above.
- Then **one** row, "N children need follow-up". N is the run's own number
  (`queueOf`), so the row and "Go through N children" agree; with one child the
  button goes straight to it. Children waiting only on their psychologist are
  named apart and not counted. A child already under "requests with no answer"
  is not counted again for having no psychologist.
- Then sessions later today, as now.
- "Active records per social worker" from `workload`, with the two drawers.

**For both roles**: the list is ready when every source it needs has loaded; if
any failed there is no badge and the panel says so, and Try again asks the
source that failed. All rows show (the cap of four is for the other two roles).
"Good to know" and the workload stay visible when nothing is waiting.

Social workers and psychologists keep the lists they have.

## 4. "How do I...?"

A table in `backend/assistant/howto.py`: id, title, the roles that can do it,
steps (different per role where the screens differ), link, and the action words
that ask for it in English and Tagalog.

- **24 topics**: add a child; add a case referral; ask a psychologist; answer a
  request; book; move or cancel; mark held or missed; post availability; record
  leave; do a pre-assessment; upload a report; write a remark; start a QR
  survey; close a case; reopen a case; transfer records; move a psychologist's
  children; remove a duplicate; verify a psychologist; invite someone; issue a
  temporary password; deactivate an account; make or change your password;
  print a record. By role: ISA 20, Officer 13, psychologist 13, social worker 9.
- **Roles follow the screens**, not the API: the API lets the ISA write a
  remark, no screen offers it.
- **Answered before the model**, at once, sending nothing outside. So the match
  is strict, because a wrong one takes away an answer that works today:
  - an opening ("how do I", "how can I", "how to", "paano", "pano", a hello or
    "I forgot" in front) followed by the topic's OWN action ("book",
    "mag-book"), not merely its subject;
  - never with a looking word (find, see, know, check, list, count), "paano
    kung / na / ang", a period, or a child's name.
  - "How do I find open slots next week?", "Paano ang schedule ko bukas?" and
    "Paano nagsara ang case ni Ana?" stay questions for the model.
- **Somebody else's job** answers with who does it: "The ISA does this."
- **A request to change something** (already caught as `action_request`) gets "I
  can't change a record, but here is how" and the topic, where one matches.
- **On a child's page** the button carries that child where the screen takes one.
- **The list to browse**: a "How do I...?" chip opens the role's topics in
  groups, sent inside `/assistant/capabilities/`. Drawn outside the panel's
  "switched off" conditions. Typing stays closed while it is off.
- Steps are in English, because the buttons are. Tagalog replies are group three.
- **The steps cannot go stale unnoticed**: each label is stored with the file
  that draws it, and a test looks in that file only, comments removed and
  `&amp;` / `\u2019` decoded. Labels worked out at run time ("Book 9:00 AM") are
  described, never quoted. Every link must be a route that role can open.

One function recognises a how-to, called by the view AND by `ai_eval`, which has
its own copy of the steps and would otherwise score an answer nobody gets.

Logging: an ordinary chat job marked as a how-to in `model_used`, one result, so
it counts as answered and needs no migration. Left out of the average answer
time. Marked "did not help", it does join the ISA's list, which is useful. The
answer says no model was used, so the panel does not turn its dot green or print
"Read from your records".

## 5. "Did you mean...?"

Where: a declined question and an invalid tool call, the two answers that mean
"I did not get it". Not after "What can you do?", nor the weather and the like
(`_ASKS_ELSEWHERE`), which are right as they are.

- `assistant/suggest.py` scores the typed words against a fixed list of ready
  questions per role, English and Tagalog, shorthand spelled out (`_plain`).
- At least one word of the agency's own work must match. "Today", "this week",
  "who" and "how many" alone never count, or "Will it rain today?" would be
  offered today's sessions.
- At most three, best first; none when nothing matches.
- Sent as its own `suggestions` list on both answers (the invalid one carries no
  follow-ups, and the panel hides them there). Each is a ready question, run by
  `/assistant/followup/` with no model, or a how-to topic, opened on the spot.
- Labels come from the list. The typed words, and so any name, never appear in a
  button.
- The turn is still logged as not understood, so the ISA's list keeps showing
  what people ask that has no answer.

Not done here: offering other answers after "did not help". Worth doing once the
list has been used.

## 6. Order of work

| Step | What | Size |
|---|---|---|
| 0 | The simpler look: opening, More menu, answers | medium |
| 1 | Desk provider, health helper, the new links, the two overview additions | medium |
| 2 | ISA and Officer lists, badge | medium |
| 3 | How-to table, recognition, tests | medium |
| 4 | "Did you mean", and how-to for change requests | small |
| 5 | How-to card, browse list, suggestion buttons | medium |
| 6 | Checks below, `CLAUDE.md` | |

Step 0 goes first, so the rest is drawn once. Steps 1-2 and 3-5 do not wait for each other, so the lists can ship first. No
migration, no new endpoint, no setting: nothing for the deploy but the push.

## 7. How it will be checked

- **Nothing right becomes wrong**: the existing questions contain no "how do I"
  at all, so replaying them alone would prove nothing. A new committed list of
  questions that open like a how-to but want data, in both languages, must all
  reach the model; it starts with every how / paano question already in
  `test_corrections.py`. `CHAT_CASES` is replayed too, and only the change
  requests may answer differently.
- **New rules are attacked before they are kept**: a separate reviewer writes
  questions nobody tuned to, in both languages.
- Each topic as each role: right steps, or the right "who does this".
- Board rules tested on fixed data: order, what is counted, all clear, failed
  load (no badge, never "nothing waiting").
- The console and the desk beside the panel: same numbers, one request.
- In a browser as all four roles, 1440 and 390, light and dark, all three glass
  strengths; axe-core; keyboard only.
- The full suite, lint and build; the query-count pins unchanged.

## 8. Choices made here, for the owner to overrule

1. The ISA's badge counts only what the ISA can finish.
2. The Officer's follow-ups are one line, so the badge becomes small.
3. A how-to is answered by rule, before the model.
