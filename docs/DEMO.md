# Demo script

A short walkthrough of the app on the curated data (ARCHITECTURE §6): the places our first user group recommended, all added by the admin account. There are no invented people: friends, trips, capsules and chat come from real accounts, so for those steps sign up a second account (or use a teammate's).

## Before you start

```powershell
.\.venv\Scripts\python -m backend.app.seed --reset   # wipe + reseed (local database only)
$env:STRATUM_DEMO_LOGIN = "1"                          # demo mode (or put it in .env)
.\.venv\Scripts\python run.py
```

- Open http://127.0.0.1:8000 on a phone, or in a browser's mobile view (about 375 × 812).
- On the sign-in screen, tap **Admin sign-in** (small, bottom right; only in demo mode) and pick **Stratum**, the admin. Every account has the **Walk & teleport** dock (bottom left): **Teleport to** jumps to Ookayama, Jiyugaoka or Funabashi, **Tap map to move** and the arrow pad walk. The admin is a developer account, so it starts where it left off; normal accounts start on the device's real location.
- The admin is a **curator**: a local everywhere (the role chip says **Local**), and its reviews count as local ones wherever the place is.
- Hidden gems are the day's stamps: 6 per stamp area, ranked from the reviews at 00:00 Japan time (ARCHITECTURE §1 "Hidden gems & stamps"). They can change from one day to the next, so this script does not name them.

## 1. Discover: the group's places (Tokyo · Ookayama)

1. You start at Ookayama, where most of the places are. Pins are the recommended places; each has the admin's one-line review and a 4 or 5 star rating.
2. Dashed circles with a **?** are hidden gems you haven't found yet. Tap one: no name, just "somewhere around here".
3. Zoom out: the area bubbles count the places per area (Jiyugaoka, Central Tokyo, Funabashi, and a few further away).

## 2. Collect stamps

1. Open the stamps page: three areas (Ookayama & Jiyugaoka, Central Tokyo, Funabashi), 6 stamps each.
2. Turn on **Tap map to move** and walk to a hidden gem. Within reach it is revealed (a toast), and within 150 m its stamp is collected.
3. When the gems change on a later day, a place that drops out leaves its area one stamp short; a place that returns must be collected again.

## 3. Real accounts

Sign up a second account on the sign-in screen (any username and password; it is a real account). As that account:

- **Reviews and roles**: tap a place → **✍️ Write a review**. The form says whether you review it as a local (within 20 km of your home, or a place you visit often) or a traveler.
- **Friends, footprints and capsules**: add the other account as a friend, import a trip (avatar menu → ⬆ Import footprints, sample files in `samples/google-timeline/`), and leave a capsule (✍️). In Footprints, **Trips ▾** lists only trips in the current map view.
- **Area chat** (the speech-bubble button): one room per ward; every message shows its author's Local / Traveler / Shop badge.
- Language: avatar menu → 繁體中文 or 日本語.

## Reset

`python -m backend.app.seed --reset` wipes everything and reseeds. To keep real accounts, name them: `--reset --keep-user NAME` (repeatable) keeps those accounts and what is theirs, and deletes every other account and every place before reseeding. On the shared hosted database this also needs `--allow-remote-reset` and deletes everyone else's data, so agree on it with the team first.
