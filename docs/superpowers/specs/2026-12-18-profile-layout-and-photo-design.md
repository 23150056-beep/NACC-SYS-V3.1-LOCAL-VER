# My Profile: a settings layout, and a profile picture

> Note, 18 Dec 2026 (merge into cloud-setup): that branch had already removed
> the PRC license (accounts 0019_remove_license_and_head_of_office) and the
> Access Requests and Credential handoffs pages, so mentions of a license card
> or field below, and of avatars on those two pages, no longer apply. The RACC
> Officer gets no Overview tab, and does not see non-active accounts' photos.

Owner's request, 18 Dec 2026: "fix the layout of each user's profile settings,
and improve it, like you can add the profile pictures; make sure it's
optimised for everything you're planning to add."

## What is wrong with the page today (`pages/MyProfile.jsx`)

- One long left column holds five unrelated cards (Intro, Mobile number,
  Email notifications, PRC license, Links) and is `position: sticky`. When the
  right column is taller, the bottom of the left one cannot be reached until the
  page ends; when the left is taller, sticky does nothing. Either way the
  settings a person came to change are below the fold, under a cover banner
  132px tall that says nothing.
- Settings (things you change) and the overview (things you read: stats,
  recent activity) are interleaved, so neither reads well.
- The avatar is initials only, everywhere.

## The layout

1. **A compact header**: cover 88px (64px under 640), a 96px avatar (72px under
   640) crossing it, with a camera button on the avatar ("Change photo").
   Name, email, role badge, sign-in method. Nothing else.
2. **Tabs under the header**, kept in the address as `?tab=`:
   - Staff and Psychologists: **Overview** (the three stat tiles, Recent
     activity, and the Intro facts), **Profile** (photo, PRC license, links),
     **Notifications** (mobile number, email notifications). Default Overview.
   - ISA: **Profile** (photo, links) and **Notifications**. No Overview: its
     data would be the whole agency's (the existing reason). Default Profile.
   - An unknown or not-allowed `tab` falls back to the default and is cleared.
   - Real tabs: `role="tablist"`, `role="tab"` with `aria-selected` and
     `aria-controls`, `role="tabpanel"`, Left/Right/Home/End move between tabs
     (roving tabindex). Built for this page; the shared `Tabs` is not changed.
3. **Inside Profile and Notifications, the settings pattern**: each section is
   a row, a description column on the left (title and one or two sentences)
   and the card with its fields on the right (`260px minmax(0,1fr)`), stacking
   to one column under 900px. No sticky anything.
4. Every existing behaviour is kept exactly: the confirm before each save, the
   phone code exchange, email switches, license and links validation messages
   from the server, the ISA not being offered the license.
5. The 800-line page is split under `pages/profile/` (one file per tab plus
   the photo editor), `MyProfile.jsx` keeping only the header, tabs and data.
6. Checked at 1440, 1100, 768, 390 and 320: no horizontal scroll, axe-core
   clean.

## The profile picture

### Server (`accounts`)

- `UserProfile` gains `photo` and `photo_small` (`FileField`, null/blank) -
  migration accounts 0029, additive. Files go through the default storage
  (`profile-photos/<uuid>.webp`, `profile-photos/<uuid>-128.webp`), so S3/R2
  works unchanged. `photo_version` is the uuid's first 12 hex characters, read
  from the file name; null when there is no photo.
- `accounts/photos.py` does the processing, never trusting the extension or
  the content type: Pillow identifies the format, and only JPEG, PNG and WebP
  are taken (HEIC and GIF refused with "Save it as a JPEG or PNG and try
  again"). Over 8 MB is refused (`PROFILE_PHOTO_MAX_MB`). The pixel count is
  checked from the header BEFORE decoding (over 40 megapixels refused), so a
  decompression bomb is never decoded. Then: `ImageOps.exif_transpose`, alpha
  flattened onto white, centre-cropped square, resized with LANCZOS to 512 and
  to 128, saved as WebP (quality 82, method 6). Re-encoding drops every
  metadata block, GPS included: a phone photo carries where it was taken.
- Endpoints, all with no id for one's own, the `auth/me/` rule:
  - `GET /api/auth/me/photo/?size=512|128&v=<version>`: the bytes,
    `image/webp`, 404 with none. `Cache-Control: private, max-age=31536000,
    immutable` when `v` matches the current version, else `private, no-cache`;
    `ETag` is the version.
  - `PUT /api/auth/me/photo/` multipart field `photo`: replaces it, answers
    `{photo_version}`. Old files are deleted only after the transaction
    commits. Throttled, scope `profile_photo`, 30/hour (off under test).
  - `DELETE /api/auth/me/photo/`: removes both files, answers
    `{photo_version: null}`.
  - `GET /api/users/<id>/photo/`: the same bytes and headers, for an
    administrator (the directory is theirs) or the user themselves; anyone
    else 404, as is an account with no photo.
- `UserSerializer` carries `photo_version` (read-only, `select_related` so the
  directory is not N+1). It is a version, not personal data, and it reaches
  `/auth/me/`, the login answer and the ISA's directory through one field.
- Deleting a `UserProfile` (an account deleted) deletes its files.

### Screen

- `api/photo.js`: fetches a photo as a blob with the session's token (an
  `<img src>` cannot carry it), keyed `who:version:size`, held as an object URL
  in a module cache; `clearPhotoCache()` revokes them all and is called on
  sign-out (office computers are shared).
- `components/UserAvatar.jsx`: `<UserAvatar user size>` - the user's photo at
  the right rendition (128 for anything up to 64px, else 512), initials until it
  loads or when there is none. Used in the header's account button and menu,
  the rail's account card, the profile header, and the ISA's Users directory
  rows and drawer.
- `pages/profile/PhotoEditor.jsx`, a `Modal` (owner, 18 Dec 2026: "like
  Facebook - any size of image, but they edit first to crop in a box, then the
  compression starts when they upload"): choose a file or drop one. **Any size
  is accepted in the browser** - only the type is checked there (JPEG, PNG,
  WebP); there is no browser-side size or megapixel limit, because the browser
  shrinks the picture before anything is sent. The picture is shown in a
  **square** crop box, 280px (240 on a phone), with square corners (a small
  radius at most) - not a circle - dragged to place (pointer events, arrow keys
  too) and zoomed (slider 1-3x, + and -). Nothing is compressed or sent until
  Save: Save draws the square crop to a 512px canvas and sends WebP (JPEG where
  the browser cannot make WebP), so a 12 MP or 50 MP phone photo goes up as
  ~40 KB. The server's 8 MB and 40-megapixel limits therefore only ever meet
  what the browser made; they stay as the guard for a request that did not come
  through the editor. A file the browser cannot decode says so inline. Asks
  first (`useConfirm`), ends with a toast; Remove photo asks with a warning
  tone. After either, `updateUser({photo_version})` so every avatar changes at
  once. Avatars elsewhere stay round (the crop is square, the display is a
  circle inside it, as on Facebook).

## Not done, on purpose

- Colleagues do not see each other's photos (only the owner and the ISA).
  Showing them on the team list, assignment cards and calendar is the obvious
  next step; it needs the owner to say staff photos are fine to show staff.
- No Google profile picture import: it would send a request to Google per user.

## Round two: colleagues see each other's photos (owner, 18 Dec 2026)

The owner chose "Show to colleagues". What that means, and no more:

- **Who**: any signed-in account sees the photo of any ACTIVE account. A
  pending, archived or declined account's photo stays with its owner and the
  ISA (a stranger's sign-up must not put a picture in front of staff). Anonymous
  is still 401. `GET /api/users/<id>/photo/` follows this rule; anything else
  is still 404, never 403.
- **One map, not a field threaded through every payload**:
  `GET /api/people/photos/` (any signed-in account) answers
  `{"<user id>": "<photo_version>", ...}` for active accounts that HAVE a photo,
  in one query. Nothing else: no names, no roles - a screen already knows who it
  is showing; this only says which picture. `UserAvatar` takes an id (or a user
  object) and reads the version from that map, so any screen that knows a staff
  member's id gets their photo without its own endpoint changing.
- **Freshness**: the map is fetched once per tab after sign-in and again when
  the window regains focus, at most every 5 minutes; your own change updates it
  at once (`updateUser` plus the map entry). A colleague's new photo therefore
  shows within about 5 minutes, which is enough for a face beside a name.
  Cleared on sign-out with the photo cache.
- **Where colleagues' faces appear** (each already has the person's id; no
  child's photo or name is involved anywhere):
  - Calendar: the per-psychologist availability cards and the open
    psychologist's header (`Schedule.jsx`).
  - The record form's psychologist week grid (`PsychologistPicker.jsx`), a
    small avatar before each name.
  - The record drawer's People group: the assigned psychologist and the social
    worker (`ChildDrawer.jsx`), if the child serializer already carries their
    ids; if it does not, add `psychologist_id`/`social_worker_id` only if they
    are not there under another name.
  - The ISA's console people rows and reset picker, Access Requests and
    Credential handoffs (the ISA already could; now through the same map).
- The rendition rule is unchanged (128 up to 64px). A version not in the map
  shows initials; a 404 is remembered as "no photo".
- Tests: an active colleague's photo 200 for Staff and Psychologist; a pending
  or archived account's 404 for them and 200 for the ISA and the owner; the map
  lists only active accounts with photos, is one query whatever the number of
  users, and 401 anonymous.
