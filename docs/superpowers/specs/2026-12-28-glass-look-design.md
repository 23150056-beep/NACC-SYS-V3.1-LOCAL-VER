# The glass look and the page improvements

Owner, 28 Dec 2026, after reviewing a clickable mock: "use Embrace and start
building it into the system", then "I give you full access what to change on
the layouts or what can still be possibly add to improve usability of each
page". Built in stages on one branch; local only.

## Decisions

- **Background: Embrace.** A blue and a red ribbon closing into a heart around
  a golden light, from the seal. Two static SVG files (`src/assets/embrace.svg`,
  `embrace-phone.svg` framed for a tall screen), drawn once behind the shell and
  the sign-in page. The child survey and paper stay plain.
- **Glass by tokens, scoped.** `.racco-shell` redefines the surface tokens
  (`--surface`, `--ink-25/50/75/100`, `--divider`, `--border`, the text greys) as
  translucent values. Everything portalled to `<body>` (Drawer, Modal, toasts,
  dialogs) is outside the scope and stays opaque without being touched. Anything
  in the shell that floats over content (header popovers, search results, sticky
  bars, select-like lists) takes `.racco-solid`, which puts the opaque values
  back.
- **Three strengths**: Clear, Regular (default), Solid, on
  `<html data-glass>`, kept in `localStorage` `nacc-glass`, applied before first
  paint, changed from the account menu. With no saved choice, a computer that
  asks for reduced transparency or more contrast starts on Solid; the menu shows
  Solid as the current choice, so nothing is overridden silently.
- **Only outer panels blur** (`.racco-glass`). A blur makes its element the
  containing block for `position: fixed` children and a stacking context, so a
  hand-built overlay inside a blurred panel has to be portalled.
- **Text is measured on the pixels behind it**, 4.5:1 at least, in all three
  strengths. The greys are darker inside the shell for that reason.
- **Printing is unchanged**: no wallpaper, white surfaces, no blur.
- **No dark theme yet.** The mock shows one; the app has hundreds of light tints
  written into its screens. A stage of its own.

## What does not change

No server rule, permission, scope or wording of a refusal. The assistant still
only looks things up; a child's name still never reaches the model (a picked
name sends the id). Figures stay first on the Dashboard.

## Page improvements

The review found 18 faults and about 40 layout points. Faults and layouts are
all taken. Left for later, because each needs new server work or its own
decision: activity bars in Monitoring, self-saving pre-assessment notes, a
Records preview pane and report reading pane, tapping a Summary figure through
to Records, dark mode.
