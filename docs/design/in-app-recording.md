# Design: record footprints in the app (draft)

Status: **proposal, nothing built.** The open product questions (marked **Owner decides**) need the project owner before any code. Builds on `docs/design/trip-import.md`: the trip finder, the import dialog and the points mode of `POST /footprints/import`.

## Problem

Today a trail reaches Stratum only one way: the user exports their Google Maps Timeline and uploads it. That is slow (an export can take days on some phones), it only works for people who have Timeline turned on, and it always lags behind: friends see a trip weeks later, if ever.

Games such as Pokémon GO and Pikmin Bloom ask once whether they may record where you walk, then do it for you. The idea: Stratum offers the same, so a trip can be shared with friends **while it is still fresh**, without any export.

## What the platform allows (the main constraint)

Stratum is a web app (zero-build, runs in the browser). That decides most of this design.

| Platform | Location while the page is open and visible | Location in the background / screen locked |
|---|---|---|
| Web on Android (Chrome) | Yes, `navigator.geolocation.watchPosition` | **No.** Updates stop or slow to a crawl soon after the tab is hidden. |
| Web on iPhone (Safari, also as a home-screen app) | Yes | **No.** Stops when the page is hidden or the screen locks. |
| Native app (iOS / Android, e.g. a Capacitor shell) | Yes | Yes, with the "Always" / background location permission and a store review of why it is needed |

- Pikmin Bloom and Pokémon GO are native apps. Their background recording (and Pokémon GO's Adventure Sync, which reads step counts from Apple Health / Google Fit) is not available to a web page.
- A web page can keep the **screen on** while it records (Screen Wake Lock API, Chrome and Safari 16.4+), which keeps it in the foreground. That costs battery.
- No web API gives background location: Service Workers, Background Sync and Periodic Background Sync all run without geolocation.

So a web build can record **a walk the user is actively doing with the app open**, not a whole day in their pocket.

## Options

| | A. Record while the app is open (web) | B. Native shell with background location | C. Keep Google import only |
|---|---|---|---|
| What the user does | Taps "Start recording", keeps Stratum open (screen on), taps "Stop" | Says yes once; the phone records all day | Exports Timeline, uploads it |
| Works for | Walks, a day exploring a town, hikes | Everything, including a whole trip | Past trips |
| Cost to build | Small: one recorder in `footprints`, reuses the points mode | Large: app store accounts and review, a native build, a privacy policy for background location, battery work | Built |
| Fits zero-build rules | Yes | No (a native project next to the web app) | Yes |

**Proposal: build A now, keep C, and decide on B only after A shows whether people record at all.** A reuses almost everything from the trip-import work, and changes nothing for people who never press the button.

## Product rules to decide

| Question | Proposal | Why |
|---|---|---|
| **Live or after the fact?** (Owner decides) | **After the fact.** A recording is uploaded only when the user stops it and confirms, like an import. No live position is ever shared with friends. | Live location sharing is a stalking and "nobody is home" risk, and it is a different feature (needs its own rules, timeouts, who can see). The friend's-trail gating already gives the "you had to be there" feeling. |
| **Who starts it?** | The user, every time ("Start recording"). Never automatic, never in the background. | Opt-in per walk is the clearest consent a web app can give. |
| **Default visibility** (Owner decides) | `friends`, the same as imports today, chosen again on the review screen before anything is sent. Option: default `private` for the first recording. | Consistent with imports; the review step is the consent. |
| **Trimming near home** (Owner decides) | Drop points within **500 m** of the profile home (not the 5 km used for trips). | The trip finder's 5 km trim would delete a whole neighbourhood walk. 500 m still hides the front door. A user without a profile home gets a hint to set one. |
| **Role rule** | Recorded points count like imported footprints for the local / traveler role (they become an import). No change to `role_service`. | Same data, same rule. Anything more (e.g. using recordings as routine data) belongs to the routine-summary PR. |

What friends see does not change. A recording becomes a normal import, so ARCHITECTURE §1 "Unlock on site" applies: from afar a friend sees the title and the coarse `hint` (about 11 km); the trail points appear only within `FRIEND_TRAIL_REVEAL_RADIUS_M` (5 km) of them.

## User flow (option A)

1. **Footprints → "Record a walk"**. The first time, a short sheet explains:
   - Stratum records only while this screen stays open; the screen stays on.
   - Points stay on this phone until you stop and choose to share them.
   - Then the browser's own location prompt.
2. **Recording bar**, shown over the map in every mode: a red dot, the time recorded, the distance, and **Stop**. The trail so far is drawn for the user only. Pause / Resume is optional (see open questions).
3. If the page is hidden (another app, screen locked), recording pauses by itself. Back on the page: "Recording paused while Stratum was in the background. Continue?" The gap is kept as a gap: no line is drawn across it, the same as a gap in an import.
4. **Stop → review**, reusing the import dialog's trip card:
   - map preview, place-local dates, duration, distance, number of points;
   - name (prefilled "Walk · Dec 18, 2026") and visibility;
   - "Points within 500 m of home are not shared" when anything was trimmed.
   - **Share** uploads it; **Keep on this phone** leaves it in the local list; **Discard** deletes it.
5. After Share, the import appears in "My footprints" like any other.

If the browser has no geolocation, or the user said no: the button explains how to allow location and offers "Import a Google Timeline file" instead.

## Recording (browser)

- `navigator.geolocation.watchPosition` with `enableHighAccuracy: true`, `maximumAge: 0`, `timeout: 30000`.
- Screen Wake Lock while recording; re-acquired on `visibilitychange` when the page is visible again. Without Wake Lock support, the bar says "Keep your screen on".
- **Keep a fix** only if:
  - its accuracy is better than 50 m (`coords.accuracy`);
  - it is at least 15 m from the last kept point, **or** at least 2 min after it (so a long stop still leaves a trace);
  - it is not a spike: the speed from the last kept point is under 250 km/h (the trip finder's spike rule).
- Points are `{lat, lng, t, kind: 'path'}`, with `t` as UTC ISO ending in `Z`, the same shape the points mode takes. A stop of 10 min or more within 200 m can become a `visit` point when recording ends (the trip finder's stay rule), so the trail has stops like an import.
- Stored in **IndexedDB** (`stratum-recordings`) after every kept fix, so a reload, a crash or a closed tab loses nothing. On the next app start, an unfinished recording offers "Continue" or "Stop and review".
- Limits: at most 12 h per recording and the API's 200,000-point cap (a 12 h walk at one point per 15 m is far below it).
- The position simulator (`session/simulator.js`) does not feed the recorder: only real GPS does. For demos, a developer flag can let simulated positions record.
- Coordinates are rounded to 6 decimals, like imports.

## API changes (API-first: API.md is updated before code)

| Method | Path | Change |
|---|---|---|
| POST 🔒 | `/footprints/import` | Points mode: `source` also accepts **`"recorded"`** (points recorded in the app). Everything else is unchanged: validation, cap, rounding, dedupe, response. |

`source` is stored in `footprint_imports.source`, whose check constraint allows `google_*`, `gpx`, `seed` and `manual`. Two ways to go (**Owner decides**):
- add `recorded`: a small migration that changes the check constraint (`supabase/`, shared), plus the `Source` and `FileFormat` literals; or
- reuse `manual` without a migration. That is cheaper, but `manual` then means two things.

The proposal is `recorded`: "My footprints" can then show a "Recorded in Stratum" badge, and later rules (e.g. trusting recorded points more than imported ones) can tell them apart.

No new endpoint. Nothing is sent while recording.

## Privacy notes

- Nothing leaves the phone until the user presses Share on the review screen.
- Only the shared walk is uploaded, without the points within 500 m of home.
- No live position is stored or shown to anyone.
- The existing `position:changed` reports (role badge, nearby chat, unlocks) are not changed by recording, and recording adds no new report.
- Discard deletes the recording from IndexedDB. Sign-out asks whether to keep or delete unshared recordings, because IndexedDB belongs to the browser, not the account. Recordings are stored per account id, so another account on the same browser never sees them.
- No telemetry about recordings.

## Ownership and PR plan

1. **This doc.** Owner decisions on the questions above.
2. **API.md**: `source: "recorded"`, plus the migration if chosen (`supabase/`, shared; backend review).
3. **Backend** (`footprints`): accept the new source; tests for points mode with `recorded`.
4. **Frontend** (`web/js/features/footprints/`):
   - `recorder.js`: watch, filter, Wake Lock, IndexedDB;
   - the recording bar;
   - the review step, reusing the trip card from `importer.js`;
   - i18n in en, zh-TW and ja;
   - CSS in `web/css/features/footprints.css`.

   The bar is shown in every mode, so it may need a slot in the shell (`web/index.html` / `web/css/shell.css`, shared). If so, call it out in the PR.
5. **Later, if A is used:** decide on option B (native shell).

## Open questions

- Should a recording that turns out to be far from home (≥ 30 km, ≥ 4 h) be treated as a **trip** by the trip finder, with the 5 km trim and the trip badges? Or is a recording always a "walk"?
- Pause / Resume in the bar, or only Stop? Pausing helps on a train ride between two walks; it also adds a state to explain.
- Battery: one fix every few seconds with the screen on drains about as fast as a navigation app. Is a 12 h limit right, or should it be lower?
- Several walks in one day: one import each, or offer to join them into one when they are on the same local date?
- Do we want a small "recording" indicator for friends ("Mika is out exploring")? It would leak timing (not home right now), so the proposal is no.
- Native shell (option B): who would own it, and is a store release realistic for the project?
