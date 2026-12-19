# Demo script

A 5 to 8 minute walkthrough of the seeded story (ARCHITECTURE §6). Every step uses seeded data, so it works the same after each reset.

## Before you start

```powershell
.\.venv\Scripts\python -m backend.app.seed --reset   # wipe + reseed (local database only)
$env:STRATUM_DEMO_LOGIN = "1"                          # demo mode (or put it in .env)
.\.venv\Scripts\python run.py
```

- The story needs **demo mode** (the public site runs in it). On the sign-in screen, tap **Admin sign-in** (small, bottom right; only in demo mode) and pick **An**.

- Open http://127.0.0.1:8000 on a phone, or in a browser's mobile view (about 375 × 812).
- Reset right before the demo: chat messages are timed relative to when the seed ran.
- You are **An**, at home in Shimokitazawa, Tokyo. "Today" in the story is December 2026.
- Hidden gems are the day's stamps, ranked from the reviews at 00:00 Japan time (ARCHITECTURE §1 "Hidden gems & stamps"). After a reset they are the ones this script names; reviews written during a demo can change them from the next day on.
- The **Location simulator** dock (bottom left) moves you. Use presets to jump, and **Tap map to move** to walk. Following a walk is the point of the demo, so prefer tapping a few hundred metres at a time over jumping.
- Only the **developer accounts** (an, mika, sora, megan, sam; ARCHITECTURE §4 "Developer accounts") have the simulator. Every other account is a normal user: no dock, and the map follows the device's real location.

## 1. Home: a map that knows your friends (Tokyo · Shimokitazawa)

1. **Discover mode.** The role chip says **Local · Tokyo · Shimokitazawa**.
   - Pins are local picks from partner merchants.
   - Dashed circles with a **?** are hidden gems you haven't found yet. Tap one: no name, just "somewhere around here, get within 500 m to reveal it".
2. Tap a pin, e.g. **B-Side, a late-night record bar** (a hidden gem, but only about 100 m away, so it is revealed): illustration, the merchant's insider tip, and reviews split into locals vs travelers.
3. Switch to **Footprints**. Without searching for anything, Jay's (orange) and Mika's (pink) trails show around the neighbourhood: Jay's winter layover (Dec 2024) and Mika's cherry-blossom weekend (Apr 2025). Tap a dot for the place and date.
4. Tap the 💌 pin around the corner: **"Thank you for the weekend, An"** from Mika is already open, because it was left within reach. Read it, the comments (An's reply, Jay's), and add a reaction.

5. **Strangers' capsules.** The Footprints bar starts on **All**: you, your friends and strangers' public capsules nearby. Tap **Friends** or **Me** to narrow it, and **All** again: a toast says how many public capsules from strangers are nearby; they appear as ink-blue pins with a small globe, below your friends' ones. **👣 Trails** off leaves only the capsules.
   - **"New to Shimokita? Start here"** is An's own **public** capsule by the station. Open it: Noor (a traveler from Kuala Lumpur) and Sora (a local skater) replied, strangers talking to each other through a capsule.
   - Sora's "The skate lane to Daita" (~680 m), Noor's "Three weeks in a six-tatami room" (~530 m) and Sora's "Plum blossoms come first" (~1.1 km) show as approximate circles until you are on site: walk into a circle and that capsule opens.
   - Tap **Friends** to go back to friends only. The choice is remembered on the device; the bar starts on **All**.
   - Leave a capsule (✍️): the **Who can see it** control now has **🌐 Public**, with a note that strangers see your name and avatar.

## 2. Walk to a friend's secret (Yoyogi-Uehara)

1. Jay's **"Ramen at midnight"** is more than 1 km away, towards Yoyogi-Uehara. On the map it is only an approximate circle; tap it to see how far it is.
2. Turn on **Tap map to move** and walk north-east towards Yoyogi-Uehara, a few taps at a time.
   - As soon as you step into the circle, the capsule **opens** (a toast tells you) and shows its exact spot: Jay's late-night ramen counter, and Mika teasing that An walked right past it.
3. Tap **◎** (bottom right) whenever you dragged the map away and want to get back to yourself.

## 3. Far-away memories stay a mystery

1. In Footprints, open **Trips ▾** and tap **Zoom to all** (the list also turns single people or trips on and off; 📍 flies to one). Jay's 2023 Kyoto trip shows only as a bubble: **"Jay was around here · Kyoto"**. Tap it: his trail appears when you are within 5 km.
2. That is the hook for the trip.

## 4. Kyoto: Fushimi Inari, An's first time

The story: An visited Mika in Kyoto in October 2025, but they ran out of time for Fushimi. Today she finally goes.

1. Preset **Kyoto · Fushimi Inari**. The role chip turns into **Traveler**.
2. **Discover**: the gems near the station (Kissa Hakobune and the Kogane fox-mask atelier) are revealed; two more **?** circles wait to the south-west and the south. Walk south a few hundred metres at a time: each gem you get within 500 m of pops a **"You found a hidden gem"** toast.
3. **Area chat** (the speech-bubble button, the room of the ward you are in): ask a question ending in "?" (e.g. "Where should I eat after the climb?"). After a couple of seconds the local merchant, **Inari Lane Sake Kitchen**, answers with a Traveler/Local/Merchant badge on every message.
   - Everyone talks in one thread: every message shows its author's Local / Traveler / Shop badge. Jump more than 10 km away and the chat starts fresh for the new area.
   - The speech-bubble button glows while the room is lively: brightest when the newest message is at most 10 minutes old, softer up to 3 hours, faint up to a day.
4. **Footprints**: Jay's 2023 trail is drawn now (you are within 5 km).
5. Capsules: **"For whoever comes to Fushimi next"** (Jay, Nov 2023) opens here. Nobody from An's side has answered it yet: leave a comment as An.
6. Under **All**: Noor's **"Count the keys"** opens at the station, with a stranger-to-stranger thread (Leo found a fox holding a ball). Elena's **"Golden hour at Yotsutsuji"** is an approximate circle about 1 km up the mountain: climb east into the circle and it opens. Mika, An's friend, already left a comment there.

## 5. Optional extras

- Preset **Kyoto · Nishijin**: Mika's **"Listen for the looms"** opens; Mika is the local, An the traveler.
- **Reviews and roles**: preset **Kyoto · Demachiyanagi**, tap a place → **✍️ Write a review**. The form says An reviews it as a **traveler** (her home is in Tokyo). Sign out and pick **Mika** (Admin sign-in), who lives here, and the same form says **local**, wherever she stands. The review tabs split the ratings into locals and travelers.
- Back home: **"To me, one year from now"** is An's capsule to herself. It stays locked until 14 March 2027 even though she is standing on it (time lock).
- Merchant side: sign out, pick **Inari Lane Sake Kitchen (owner)** under Admin sign-in, then **🏪 Merchant console** in the avatar menu. The owner sees all of their places, hidden gems included, from anywhere; **+ Add a recommendation** puts a new one on the map.
- **Import footprints** (as An): avatar menu → ⬆ Import footprints, then pick a file from `samples/google-timeline/` (the format is detected automatically). The file is read on the device: **Find trips** lists the trips in it (`sample_year_device_timeline.json` holds a whole year), and only the trips you pick are uploaded. **Import a date range instead** uploads the file, or a date range of it, as one trip. 🗂 My footprints (avatar menu as well) renames imports, changes who can see them, or deletes them.
- Language: avatar menu → 繁體中文 or 日本語.

## 6. Second cast: Ookayama, Jiyugaoka, Funabashi

A second set of demo accounts lives east and south of An (ARCHITECTURE §6 "Second cast"). To switch, sign out (avatar menu) and sign in with another name, e.g. **tomas** or **yui**.

Tomás and Yui (like the shop owners) are normal accounts: they have no simulator and follow the device's real location, so their preset steps below only work on site. Sam and Megan are developer accounts and keep the simulator.

- As **Tomás** at preset **Tokyo · Ookayama**: you're a local (home). The chat is busy with Sam asking about Senzoku-ike and Haru answering. The hidden gem **Shimizukubo Benzaiten**, about 460 m north, is already revealed.
- Sign out and pick **Sam** (a stranger to Tomás) at the same preset, keep the bar on **All** and walk north to the shrine: Tomás's public capsule "If you found the waterfall" opens on the spot, with comments from Kenji and Megan.
- Preset **Funabashi · station** as Tomás: now he's a traveler. His friend Megan answers the clam-digging question in the chat. In Footprints, his "Clam digging in Funabashi with Megan" trail and Megan's own walks (as friends) show up.
- As **Yui** at **Tokyo · Jiyugaoka**: the greenway, Kumano Shrine and Okusawa Shrine's straw serpent. Her friend Kenji's private capsule "To me, a year from now" stays invisible to her.
- As **An**, under **All** at home: Tomás's and Yui's public capsules are listed about 6 km away. That's where the two casts meet.

## Reset

Run `python -m backend.app.seed --reset` (then restart the server or reload the page) to undo comments, reactions and reviews made during a demo. On the shared hosted database this also needs `--allow-remote-reset` and wipes everyone's data, so agree on it with the team first.
