# Pop-up chats (time-limited chat bubbles)

Status: built for the demo on branch
`feature/chat-popups` (on top of `feature/chat-area-rooms`).

## The idea

A signed-in user opens a **pop-up chat** where they stand. A 💬 bubble appears on the map at that
spot, and other users can tap it to join the small chat inside. When its time is up, the chat
closes and the bubble and every message disappear.

Area rooms are a ward's lobby that is always there. A pop-up chat is a table someone sets up for
half an hour.

## Decisions (agreed with the product owner, 2026-12-19)

| # | Topic | Decision |
|---|---|---|
| 1 | Duration | The creator picks 15, 30 or 60 minutes, 2 hours or 12 hours (default 30 minutes) and can close it early. |
| 1 | After it ends | The bubble and **all messages are deleted** (demo; keeping history is for later). |
| 2 | Position | The bubble sits at the creator's position **snapped to the ~150 m chat grid** (`chat.service.coarse_position`). It stays where it was opened; it never follows the creator. |
| 3 | Who sees it | **Signed-in users only** (bubbles reveal where someone is right now). Signed-out users see no bubbles. |
| 3 | Who can post | Anyone signed in can open a bubble and read it. **Posting needs you within 1 km** of the bubble (option B); farther away, the chat is read-only. |
| 4 | Bubble card | A topic is required (1-40 chars). Before joining you see: topic, creator and role badge (local / traveler / merchant), people in it now, time left. |
| 5 | Limits | One active pop-up chat per user. No member cap. No kicking; the creator can only close it early. |
| 6 | Merchants | Merchants may open them. A merchant's pop-up chat is an **event** and is drawn differently on the map (its own icon and colour, an "Event" label). |
| 7 | Discovery | Only the map; no notifications yet. |

## Model

Two new tables (migration `chat_popups`):

```
chat_popups
  id            text primary key        -- core.ids.new_id("pop")
  creator_id    text not null → users(id) on delete cascade
  topic         text not null           -- 1..40 chars, trimmed
  lat, lng      double precision        -- coarse_position() of the creator: never the exact spot
  creator_role  text not null           -- role_service snapshot at the creator's exact position
  is_event      boolean not null        -- creator is a merchant account
  created_at    text not null           -- UTC ISO "…Z", like every other table
  expires_at    text not null
  index (expires_at), index (lat, lng)

chat_popup_messages
  id          text primary key           -- new_id("pmsg")
  popup_id    text not null → chat_popups(id) on delete cascade
  user_id     text not null → users(id) on delete cascade
  body        text not null              -- 1..500 chars, like area chat
  author_role text not null              -- role snapshot at the sender's exact position
  created_at  text not null
  seq         bigint generated always as identity   -- tie-break, like chat_messages
  index (popup_id, created_at)
```

- Messages carry **no position** at all. Only the 1 km check uses the sender's position, and it is not stored.
- "Ended" means `expires_at <= now`. Closing early sets `expires_at = now`.
- An ended pop-up is deleted together with its messages (`on delete cascade`). This happens:
  - lazily, at the start of every pop-up request (`DELETE … WHERE expires_at <= now`);
  - by a per-pop-up `asyncio` timer scheduled when it is created, which also tells the open sockets.
- A server restart loses the timers; the lazy delete still removes ended rows, and the clients' own countdown hides them.
- No seed data: a seeded pop-up would already have ended. For the demo, open one live.

## Where the code lives

Inside the **chat** feature, because pop-ups reuse its WebSocket. Features never import each other.

- `backend/app/features/chat/popups.py`: SQL and rules (service layer: no commits).
- `chat/router.py`: the `/chat/popups` routes.
- `chat/ws.py`: joining, fan-out and the member count.
- `web/js/features/chat/popups.js`: the map layer `chat-popups` (discover mode only) and the bubble card.
- A pop-up mode of the chat panel (`view.js`, or a new `popup-view.js`).
- i18n keys `chat.popup.*`; CSS in `web/css/features/chat.css`.

## API

The contract is in docs/API.md, section "Pop-up chats": ChatPopup and ChatPopupMessage,
`/chat/popups` (list, create), `/chat/popups/{id}` (read, delete), `/chat/popups/{id}/messages`,
and the WebSocket frames `popup_join` / `popup_leave` / `popup_joined` / `popup_members` /
`popup_message` / `popup_ended` / `popups_changed`.

## Frontend

- **Bubbles**:
  - Layer `chat-popups` in discover mode, signed-in only.
  - Fetched on enter, on `position:changed` (debounced), on `popups_changed`, and every 60 s (with a sequence-number guard, ARCHITECTURE §5).
  - Each bubble is an `L.divIcon` 💬 badge showing the member count. Events get a distinct icon and colour and an "Event" label.
  - Each bubble disappears on its own when its `expires_at` passes (client countdown).
- **Card** (tap a bubble): topic, creator and role badge, people in it now, time left, distance, and a **Join** button. User text goes through `dom.h()` / `textContent`, also in Leaflet popups.
- **Panel**: the existing chat panel in "pop-up" mode:
  - header: topic and a live countdown;
  - composer: disabled with "Get within 1 km to post" when `can_post` is false, re-checked when the position moves;
  - the creator gets a "Close chat" button;
  - on `popup_ended`: a toast "This chat has ended", then the panel closes.
- **Starting one**:
  - A "Start a pop-up chat" button in the area chat panel opens a small form: topic, duration 15 / 30 / 60 min, 2 h or 12 h, default 30 min. The chat's composer has a 📷 button: a photo (shrunk to a JPEG on the device, with or without text) is sent with the message and deleted when the pop-up ends.
  - While yours is active, the button turns into "Open my pop-up chat".

## Privacy checklist

- Bubble positions are snapped like chat messages, and messages store no position.
- Signed-out users cannot list, read or post.
- Everything is deleted when the chat ends.
- Showing the creator's name on a bubble tells people "this person is near here now".
  - This is the point of the feature and is fine for the demo.
  - Production needs reporting and blocking (ROADMAP §7) before launch.

## Resolved questions (2026-12-19)

1. The "start" button lives inside the area chat panel (no new map button).
2. The map shows bubbles within 5 km of you.
3. `member_count` = people connected to the chat right now.
4. No extending: when time is up it ends; open a new one to continue.
