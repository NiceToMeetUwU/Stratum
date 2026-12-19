-- Area chat rooms (docs/API.md "chat"): each new message stores the room it was posted in
-- (`room_jp_<municipality code>` or `room_g5_<geohash>`). Rows from before this migration
-- keep room_id NULL; the server derives their room from their published position.
alter table public.chat_messages add column if not exists room_id text collate "C";
create index if not exists idx_chat_room_created on public.chat_messages(room_id, created_at);
