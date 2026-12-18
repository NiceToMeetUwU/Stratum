# Area research for synthetic seed data

Desk research (2026-12-18) gathering real local knowledge, so that new demo accounts, places, reviews, chat and capsules read as authentic. The research is not seed code. Each area file follows the same eight sections: overview, real public spots with coordinates, business landscape, chat Q&A, seasonal events, personas, voice snippets, sources.

| Area | File | Spots | Notes |
|---|---|---|---|
| Ookayama (大岡山) + Senzoku-ike | [areas/ookayama.md](areas/ookayama.md) | 20 | Science Tokyo campus town, bakeries, Senzoku-ike pond |
| Jiyugaoka (自由が丘) + Kuhonbutsu, Okusawa, Todoroki | [areas/jiyugaoka.md](areas/jiyugaoka.md) | 18 | 2 stops from Ookayama on the Oimachi line; walkable via Midorigaoka |
| Funabashi (船橋), Chiba | [areas/funabashi.md](areas/funabashi.md) | 22 | Commuter town, fishing port, Sanbanze clams, racecourses |

## Where the content came from
- **Reddit was unusable.** The research tools could not fetch reddit.com or old.reddit.com, and searches found no real threads on these neighbourhoods. TripAdvisor, Japan-guide, GaijinPot and Savvy Tokyo had no useful threads or were blocked.
- The most authentic "local voice" came from **Japanese sources**:
  - resident surveys (CHINTAI for Funabashi, goo住宅 for Jiyugaoka)
  - Yahoo!知恵袋 threads
  - Jorudan autumn-leaf reviews
  - city features: Ota City 学生のまち大岡山さんぽ, Meguro+, Funabashi Style
- English framing: Metropolis "Heartlands", Tokyo Weekender, Tokyo Cheapo, Wikivoyage.
- To add real forum voice later, the user can browse Reddit manually (r/tokyo, r/japanlife, r/chiba). Paste paraphrases into the area files; keep the no-usernames rule.

## Rules for turning this into seed data
1. **Real public spots, fictional shops.** This is the existing convention (see `backend/app/features/discover/seed.py`). Everything marked **REAL** in the business sections is a real business. Do not attach reviews or merchant accounts to it; use it as inspiration for invented shops.
2. **Paraphrase only.** The Q&A and voice lines are already paraphrased. Don't paste anything verbatim from a source, and never use real posters' names.
3. **Check coordinates marked *est.*, *moderate* or *conflicting*** before seeding, for example:
   - the Fujimizaka footbridge
   - the Sakura Promenade start
   - the Jiyugaoka greenway
   - the Ebikawa footbridge
   - Nagatsugawa park
   - Funabashi Sports Park
   - Funassyi Park
4. **Time-sensitive facts (as of Dec 2026):**
   - Todoroki Valley reopened Mar 2026.
   - Muse Square opened Sept 2026.
   - Sweets Forest has been Korean-themed since 2022.
   - Funabashi port fireworks are suspended.
   - Kuhonbutsu Omen-kaburi is now every 4 years, next in 2028.
   - Hokekyo-ji's winter austerity runs Nov 1–Feb 10.
   - The Arima Kinen is in late December.
5. **Role math:** "local" means within 5 km of home (README). Ookayama and Jiyugaoka are about 1.6 km apart, so one home there makes a user local in both. Funabashi is about 29 km away, which makes a clean traveler/local contrast.

## Suggested wiring (not done yet)
- Add to `KNOWN_AREAS` and `PRESETS` in `backend/app/core/areas.py`:
  - `Tokyo · Ookayama` (35.6074, 139.6857)
  - `Tokyo · Jiyugaoka` (35.6077, 139.6684)
  - `Funabashi` (35.7013, 139.9854)
  - optionally `Tokyo · Senzoku-ike` (35.6016, 139.6902)
- Pick 2–3 persona archetypes per area as new `u_*` users. Example mixes:
  - a Science Tokyo exchange student (Ookayama)
  - an Okusawa parent (Jiyugaoka)
  - a Nishi-Funabashi Tozai commuter
  - a Funabashi nori-farming family member
- Add one fictional merchant per area, for example:
  - a sourdough micro-bakery in Ookayama
  - a chestnut patisserie off Sunset Alley
  - a hon-binos chowder stand in Funabashi
- Chat seeds: adapt the Q&A lists (traveler asks, local answers).
- Capsule seeds: use the hidden gems, for example:
  - Shimizukubo Benzaiten
  - the Tōmyōdai lighthouse
  - Gyoda's circle
  - Nekojarashi Park
