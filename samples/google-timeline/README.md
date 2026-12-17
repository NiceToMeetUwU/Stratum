# Google Maps Timeline sample files

Every file in this folder can be used to try "👣 Footprints → ⬆ Import footprints" right away. All coordinates and times are made-up demo data (the routes roughly follow real streets); the shops and the inn are fictional.

The backend parsers live in `backend/app/features/footprints/parsers.py` and **detect the format automatically**, so you never have to pick a file type.

## Files

| File | Format (`detected_format`) | Contents |
|---|---|---|
| `jay_kyoto_2023_semantic.json` | `google_semantic` | **The main demo data**: Jay's three days in Kyoto, Nov 18–20, 2023. Kyoto Station → Higashi Hongan-ji → Kamo River → Kyoto Tower; Hanamikoji Street → Yasaka Shrine → Ninenzaka → Kiyomizu-dera → Tofuku-ji → Fushimi Inari Taisha (Senbon Torii, Yotsutsuji, the Ichinomine summit trail) → Kamo riverbank → Pontocho; Shimogamo Shrine → Kamo River delta → Nishiki Market → Tenryu-ji → Arashiyama Bamboo Grove → Togetsukyo Bridge. 26 stops (`placeVisit`) plus walking / bus / train legs (`activitySegment` with `waypointPath`; the Mt. Inari trail and the bamboo grove also carry a timed `simplifiedRawPath`). The seed imports it through the real parser as `u_jay`'s "Kyoto in autumn, 2023". |
| `sample_records.json` | `google_records` | An old Takeout `Records.json`: raw GPS points of a cherry-blossom walk in 2019 from Ginkaku-ji along the Philosopher's Path to Nanzen-ji. The first half uses the old `timestampMs` (milliseconds as a string), the second half ISO `timestamp`. |
| `sample_device_timeline.json` | `google_device` | An Android on-device `Timeline.json`: Oct 12, 2024, Nishijin → Kitano Tenmangu → Funaoka Onsen → Imamiya Shrine. Coordinates are strings like `"35.0306000°, 135.7506000°"` and times carry a `+09:00` offset. Contains `semanticSegments` (visit / activity / timelinePath) and `rawSignals`. |
| `sample_ios_timeline.json` | `google_ios` | An iOS export: a top-level array with coordinates like `geo:35.011000,135.794300`. Apr 3, 2024, Nanzen-ji → Keage Incline → Heian Shrine, including a `timelinePath` (`durationMinutesOffsetFromStartTime`) and a `timelineMemory` entry that is skipped. |
| `sample_route.gpx` | `gpx` | An Onomichi hillside walk (Aug 12, 2025): Onomichi Station → Hondori Shopping Arcade → Senkoji Park → Senkoji → Cat Alley → Onomichi Slope Books. `<trkpt>` points become the path and `<wpt>` points become stops. The seed also uses it for `u_an`'s Onomichi trip. |

> Phone exports (Android / iOS) only store coordinates and a Google placeId for each stop, **not the place name**, so those stops show up as "Stop" on the map (home / work are labelled "Home" / "Work"). Takeout's Semantic Location History and GPX `<wpt><name>` do carry names.
>
> When an Android segment or iOS entry has both an `activity` summary and a `timelinePath`, both are imported and exact duplicates are removed.

## How to export your own Google Maps Timeline

In 2024 Google moved Timeline to "stored on your phone only", so new data has to be exported from the phone. Older Takeout downloads (from before 2024) still work too.

### Android

1. Open your phone's **Settings › Location › Location services › Timeline**
2. Tap **Export Timeline data** and choose where to save it
3. You get `Timeline.json` (format `google_device`)

### iOS

1. Open the **Google Maps app**, tap your profile picture (top right) › **Your Timeline**
2. Tap **⋯ (top right) › Settings and privacy › Personal content** (or "Location and privacy settings")
3. Tap **Export Timeline data** and save it to Files or AirDrop it to your computer
4. You get a JSON array file (format `google_ios`)

### Older Google Takeout backups (downloaded before 2024)

1. Go to <https://takeout.google.com> and select only "Location History (Timeline)"
2. After unzipping:
   - monthly files such as `Semantic Location History/2023/2023_NOVEMBER.json` → `google_semantic` (includes place names; recommended)
   - `Records.json` → `google_records` (raw GPS points; can be very large)

### GPX

Any `.gpx` exported by a fitness or hiking app (Strava, Garmin, YAMAP, ...) works.

## Limits

- The web app sends the file's raw text; files up to **60 MB** can be chosen in the browser, and the server rejects request bodies over **100 MB** (413).
- At most **200,000** points per import. For a huge `Records.json`, pick a date range in the import dialog (or trim the export) to import a single trip.
- GPX files must not contain `DOCTYPE` / `ENTITY` declarations (anywhere in the file).
- Points without coordinates or a time, or with out-of-range coordinates, are skipped and counted in the returned `stats.skipped`.
- Duplicate points are removed: consecutive repeats, and exact duplicates (same time, coordinates, kind and name) anywhere in the file.
- Dates (default titles, the date range filter, dates shown in the app) use the approximate local time at the place: UTC + round(longitude / 15) hours, with halves rounded up. The date range filter uses each point's own longitude; trip titles and date ranges use one offset per import (`utc_offset_hours`, from the mean longitude).
- Without a title, an import gets an English default such as "Footprints · Nov 18–20, 2023".
