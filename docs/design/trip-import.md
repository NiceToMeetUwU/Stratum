# Design: find trips in a whole Google Timeline (draft)

Status: **trip picking is built** (import dialog + the API's points mode). The routine summary (switch, `routine-areas` endpoints, migration, role rule) is **not built yet**: it comes in its own PR. Product decisions were made by the project owner; thresholds are tuned on the sample data only, not on real exports yet.

## Problem

Google Maps Timeline records everything: years of commutes, the supermarket, home every night. Today the import dialog uploads the whole file and keeps one date range the user types in (`date_from` / `date_to`, API.md "footprints"). Users must already know their trip dates, and the full history (including home) is sent to the server.

Goal: the user drops in their whole Timeline export, and Stratum **finds the trips**, filters out commutes and everyday noise, and lets them pick which trips to import. One trip becomes one import, as today.

## Decisions

| Question | Decision |
|---|---|
| Where is the history analysed? | **In the browser.** Parsing and trip detection run on the user's device. Only the trips they confirm (plus an optional coarse routine summary, below) are uploaded. Home, commutes and everyday places never leave the device. |
| What is a trip? | **Away from routine, day trips included.** Outside the everyday area (home, work and places visited most weeks) **and** at least `TRIP_MIN_DISTANCE_KM` (30 km) from home, for at least `TRIP_MIN_HOURS` (4 h) **or** overnight. |
| What happens to routine data? | **Kept as private areas.** The routes are not stored, but a coarse summary (cells of about 1.5 km with a count of distinct days) is uploaded and used **only** by the "frequent place" role rule. It is never drawn on the map, never shown to friends and never returned to anyone else. |
| Recurring destinations (e.g. a weekly business trip) | **Shown, unchecked.** Flagged "recurring" in the list and left unticked. The user can still import them. |
| Road trips (if rides are drawn as arcs) | **Arcs only.** A car is a ride like a train or a bus: drawn as a dotted arc between stops, also on a road trip. The drive route itself is not drawn. |

## User flow

1. **Import footprints → choose file** (Timeline.json / iOS export / Takeout / Records.json / GPX).
2. **"Looking for trips on your device…"**: progress while parsing and detecting. No network.
3. **Review list**: one card per candidate trip, newest first.
   - Each card shows the dates (place-local), duration, a destination hint and the distance from home.
   - Destination hint: visit names when the export has them; otherwise a known area label or "about 450 km from home".
   - It also shows the number of stops and a small static preview.
   - Badges: `overnight`, `day trip`, `recurring` (unticked), `already imported` (unticked). A trip counts as already imported when one of my imports covers at least half of the shorter of the two time spans and is at most 2 days longer than the trip; a long "everyday" import spanning months does not count.
   - Per-card title (prefilled) and visibility (default `friends`, as today).
   - A switch, **on by default with clear text**: "Use my everyday places to decide where I'm a local (kept private, never shown)". It uploads the routine summary. *(Not built yet, see Status.)*
   - A link, "Import a date range instead", opens the current manual mode as a fallback. It is also offered when no trip is found ("Import the whole file") and when the browser cannot run a module worker.
   - Not built yet: the destination label from a known area and the small static preview. The card shows visit names when the export has them, otherwise "About N km from home".
4. **Import N trips**: uploads the selected trips one by one, then a summary ("3 trips imported, 214 stops").

## Detection pipeline (browser)

All steps are pure functions over normalized points `{lat, lng, t, kind, place_name, hints}`, where `hints` keeps what the export tells us (`semanticType` HOME/WORK, activity type such as `FLYING`, Android `userLocationProfile.frequentPlaces`). Times use the app-wide place-local rule: UTC + round(lng / 15) h.

1. **Parse**: a JS port of `footprints/parsers.py` (5 formats, same output, same dedupe). See "Parser parity".
2. **Clean noise**:
   - Drop **spikes**: a path point reached and left faster than 250 km/h, whose two neighbours are close to each other (less than 0.3 × the jump), is a GPS glitch. The speed in counts from the last moment we know they were at the previous spot, a visit's end: the departure sample itself is often removed as a duplicate of the arrival.
   - **Flights**: path points strictly inside a segment marked `FLYING` are dropped; the take-off and landing points stay. The trail renderer already breaks lines at gaps over 5 km, so no line is drawn across the sea. Exports without activity types (Records.json) rarely record in the air; their single jump is simply a line break.
   - Collapse **jitter**: a path point within 25 m and 5 min of the previous point adds nothing.
3. **Find stays**: consecutive points within 200 m for at least 10 min (visits already are stays).
4. **Anchors** (the everyday area). Each anchor is a cell of about 1.5 km (`FREQUENT_RADIUS_M`).
   - **Home**, from the first source that has it:
     1. the Stratum profile (`home_lat`/`home_lng`);
     2. a HOME label in the export;
     3. cells where the night (03:00 local) is spent in at least 5 of any 8 consecutive weeks; if none, the cell with the most nights.
   - **Routine cells**: cells with stays in at least 5 of any 8 consecutive weeks (work, gym, a partner's flat). WORK labels count as routine. The first idea, "6 days over 3 weeks within 12 weeks", turned a monthly business trip into an everyday place, which hid it completely.
5. **Away test**: a point is *away* when it is ≥ 30 km from home **and** ≥ 5 km from every routine cell.
6. **Episodes**: maximal time runs of away points.
   - Up to 48 h of missing data while away does not split an episode. Phones often record nothing on a long trip day.
   - Coming back within the everyday area for at least 6 h ends the episode.
7. **Keep** an episode if it lasts at least 4 h **or** covers a local night (03:00 at the place). Shorter ones are dropped as noise (a motorway detour, a train passing through).
8. **Trim**: a trip runs from the last moment near home or a routine cell before the episode to the first one after it. Every point within `HOME_RADIUS_M` (5 km) of home or a routine cell is dropped, so a trip never starts at the front door. The outbound and return legs beyond that are kept.
9. **Recurring**: a trip's destination is where most visit time was spent while away (about 8 km cells). Trips whose destinations are within 15 km of each other, at least 3 of them in some 365-day window, are flagged `recurring`.
10. **Routine summary** (only when the switch is on): for every routine cell and every non-trip cell with stays on at least `FREQUENT_MIN_DAYS` (4) days, send `{lat, lng, days}`.
    - `lat` / `lng` is the **cell centre**; `days` is the count of distinct local dates.
    - No dates, no times, no routes.
11. **Legs** (for drawing; being tried as option C). Each step between two kept points gets a travel mode:
    - the export's activity type at the middle of the step (`WALKING`, `IN_TRAIN`, `IN_SUBWAY`, `IN_BUS`, `IN_PASSENGER_VEHICLE`, `CYCLING`, `FLYING`, ...), grouped as *walk*, *cycle*, *ride* or *flight*;
    - without one (Records.json, GPX, gaps in the activity list): *walk* up to 7 km/h, *ride* above; no data for 6 h is a *gap*.
    - A step leaves at the end of the stop it starts from, not at the arrival there.
    - Runs of the same mode become legs; a stop always ends a leg. A walk of at most 500 m and 30 min between two rides is a change of trains and joins them into one ride.
    - Drawing: legs on foot and by bike as the route; a ride or flight only as a faint dotted arc from where it started to where it ended, cars included (see Decisions). Stops are always drawn. A ride that ends where it started (a boat tour back to its pier) has no arc.

Heavy work runs in a **Web Worker**, so the page stays responsive on a 60 MB file. A module worker is still zero-build: no bundler, ES2018 syntax.

## API changes (API-first: API.md is updated before code)

| Method | Path | Change |
|---|---|---|
| POST 🔒 | `/footprints/import` | **Built.** Also accepts **already-normalized points**: `{"points": [Point], "source": "google_device", "title"?, "visibility"}`. Exactly one of `data` / `points` is allowed. The server re-validates the points (ranges, times with an offset, the 200,000 cap), sorts, dedupes, stores, and returns the same response as today. The raw `data` mode stays for GPX, the seed, older clients and the dialog's fallback. |
| PUT 🔒 | `/footprints/routine-areas` | `{"cells": [{"lat", "lng", "days"}]}` **replaces** my routine summary. At most 2,000 cells; `days` 1..3660; centres snapped to the cell grid on the server. Response: `{"count": n}`. |
| GET 🔒 | `/footprints/routine-areas` | My own summary only (for a "what we keep" screen). Never other users'. |
| DELETE 🔒 | `/footprints/routine-areas` | Forget it. |

Role rule (`users.role_service`, owned by `users`): `frequent_days = max(footprint days near (lat, lng), the largest days of my routine cells within FREQUENT_RADIUS_M)`. The max avoids double counting; the result is never worse than today.

## Data

New migration (`supabase/`, shared): table `footprint_routine_cells(user_id, lat, lng, days, updated_at)`, primary key `(user_id, lat, lng)`, RLS enabled, `on delete cascade` from `users`. The cell grid is the 0.0135° lat × (0.0135° / cos(lat)) lng grid, about 1.5 km.

## Privacy notes

- The full history never leaves the device. The upload is limited to the chosen trips, trimmed 5 km around home and routine places, plus the optional coarse cells.
- Routine cells near home do reveal the home area within about 1.5 km. Home is already stored in the profile, so this adds no exposure, but the switch text should say it.
- Friends' gating does not change: trips are imports, so the 5 km unlock-on-site rule (ARCHITECTURE §1) applies.
- Nothing about the analysis is logged or sent as telemetry.

## Parser parity (risk)

The browser parsers must produce the same points as `parsers.py`. Python stays the reference (it is used by the seed and the `data` mode).

- Checked by hand for the prototype: every file in `samples/google-timeline/` gives the same points in both (same count and the same SHA-256 over `lat|lng|t|kind|place_name` with 6 decimals).
- Known difference: the JS GPX reader is a tag scanner (a Web Worker has no `DOMParser`), so malformed XML that Python rejects may still be read.
- To do: `scripts/gen_parser_fixtures.py` writing the Python output, and a page that diffs it automatically. There is no Node.js on Windows dev machines and no CI yet, so a page is the zero-build way to test.

## Prototype

| File | What |
|---|---|
| `web/js/features/footprints/timeline-parse.js` | JS port of `parsers.py`. Also returns what the finder needs and the server never gets: visit end times, `semanticType`, activity types, Android `frequentPlaces` labels. |
| `web/js/features/footprints/trip-finder.js` | The pipeline above. All thresholds are in `TRIP_RULES`. |
| `web/js/features/footprints/trip-worker.js` | Module Web Worker: reads the File, parses, finds trips. |
| `web/dev/trips.html` | Developer page at `/dev/trips.html` (English only, not linked from the app). Pick a file and see the trips on a map. Add `sample_year_expected_trips.json` to compare with the known answer. "Details" lists each trip day by day in local time (stops, how long, distance from home, gaps in the data); "Copy as table" copies all trips as tab-separated text. "Show every point" draws each point of the selected trip (hover: local time, distance and speed from the previous point); "Also points left out" adds what the finder removed (near home, GPS spikes, in flight, jitter). "Route" switches between option C (on foot and by bike as routes, rides and flights as dotted arcs; hover an arc for mode, times and changes) and every point joined as recorded. "Explain a day" (a date, or a click on a date in "Expected", a dropped outing or a trip's day) shows every point of that date as plain dots on the map, coloured by time of day (or by verdict), with points per hour, and a timeline of every point from morning to night (time, stop or GPS point, Google's mode, distance and speed from the previous point, distance from home, and rows for gaps in the data); a Raw data tab that lists the file's own records that touch that date exactly as written (JSON, or XML for GPX) with Copy raw; a HOME pin for the home in use plus a dot for every source home could have come from (profile, the export's HOME label, nights, the cell with the most nights) and their distances apart; what the finder made of each point is folded away (in a trip, trimmed, dropped as too short, near an everyday place, within 30 km, removed as noise) and a one-line reason why the day is or is not part of a trip, to look for missed trips; "Copy as table" copies it. Runs entirely in the browser. |
| `scripts/gen_sample_year.py`, `scripts/gen_sample_2026.py` | Generate the sample years below. |

### Prototype results (sample year, Chrome on a laptop)

- All 14 expected trips are found with the right local dates, kind (overnight / day trip) and recurring flag. The only short trip dropped is the 35-minute drive to Ebina.
- That holds with the profile home, with the export's HOME label only, and with every HOME/WORK label removed (home then comes from where the nights are spent).
- All 52 GPS spikes are removed, and the 39 in-flight points of the two Taipei flights.
- Speed: the sample year (3 MB, 9,321 points) takes about 0.1–0.4 s. Ten years of the same life (23 MB, 90,890 points) parse in 0.5 s and the trips are found in another 0.4 s.
- A file holding only one trip works when the profile home is far away (Jay's Kyoto export with his Taipei home). A file holding less than 4 hours of a trip finds nothing: the import dialog must keep "import the whole file as one trip" as a fallback.

## Sample data

The current samples each hold a single trip. Detection needs **a year of someone's life**.

`samples/google-timeline/sample_year_device_timeline.json` is generated by `scripts/gen_sample_year.py` (deterministic, with a fixed random seed). An's 2025:
- Weekday commute Shimokitazawa → office in Shibuya; a gym twice a week; weekend errands. Expected: routine, no trips.
- A Kamakura day trip on a Saturday. Expected: a `day trip`.
- The Onomichi summer trip (Aug 2025), Kyoto with Mika (Oct 25–27, 2025, matching `imp_an_kyoto2025`), and a flight to Taipei to see Jay. Expected: `overnight` trips, flight line removed.
- Monthly Osaka business trips (8). Expected: `recurring`, unticked.
- A Hakone weekend (overnight) and an evening concert at Makuhari Messe, about 33 km away for 4.5 hours (a borderline day trip).
- Not trips: Saturdays in Kichijoji and Sundays in Shinjuku (within 30 km), and a 35-minute drive to Ebina service area just beyond 30 km.
- Noise: GPS spikes, a day with no data in the middle of the Kyoto trip, jitter at home at night.

The generator also writes `sample_year_expected_trips.json`, so the detector can be checked against a known answer.

`sample_2026_device_timeline.json` (`scripts/gen_sample_2026.py`, same routine, different trips) is there to see how trips look on the map. Walks follow a made-up street grid instead of straight lines. Six trips, each with a `look_for` note in `sample_2026_expected_trips.json`:
- Kanazawa: a Shinkansen weekend of dense city walking.
- A Mt Takao hike: switchbacks on foot and a cable car.
- Seoul for five days: subway changes, a bike along the Han river, a taxi.
- A Hokkaido road trip by rental car.
- Okinawa and Ishigaki: monorail, three flights, ferries, a bike loop on Taketomi, and a glass-bottom boat that returns to its pier (no arc).
- Nikko, with travel modes Google gets wrong: the mountain bus recorded as walking, a short walk as a car, a station change as train, and a walk with no type.

## Ownership and PR plan

1. **Prototype** (this branch): this doc, the sample year and its generator, the JS parser, detector and worker, and the developer page. No API, schema or UI change. Next: try it on real exports.
2. **API.md** changes above. Review by the backend team.
3. **Backend**:
   - `POST /footprints/import` points mode and the routine-areas endpoints (`footprints`);
   - the migration (`supabase/`, shared);
   - the role rule (`users`, shared via role_service).
4. **Frontend**: the review step in the import dialog (`web/js/features/footprints/importer.js`, i18n), plus the automatic parity page.

Done so far: 1, and the points mode of 2–4 (branch `feature/footprints-trip-import`). Left: the routine summary (switch, endpoints, migration, role rule) and the parity page.

## Open questions

- Drawing rides as arcs (option C): does it read well on real data? Google's mode is sometimes wrong (a slow bus as walking, a station change as train), and Records.json / GPX have no mode, so the speed guess decides there.
- If option C stays: store the mode of each point on import (`points` mode in the API), or keep only the legs on foot plus each ride's two ends?

- Destination names for phone exports, which only carry a placeId: keep "about 450 km from home", or add a server endpoint that maps a coordinate to a known area label? Never an external geocoder from the browser.
- Should a trip's outbound and return legs be kept at all, or only the part at the destination?
- Mobile memory: are 60 MB files realistic on phones, or should the phone flow ask for a year at a time?
