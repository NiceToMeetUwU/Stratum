-- Permanent unlocks (docs/ARCHITECTURE.md §1 "Unlock on site"): once an account has
-- revealed a hidden gem on site, it stays revealed for that account from anywhere.
-- One row per (account, place); written by the discover read endpoints the first
-- time a signed-in viewer's position reveals the gem.
create table if not exists public.place_unlocks (
  user_id      text collate "C" not null references public.users(id) on delete cascade,
  place_id     text collate "C" not null references public.places(id) on delete cascade,
  unlocked_at  text collate "C" not null,
  primary key (user_id, place_id)
);
create index if not exists idx_place_unlocks_place on public.place_unlocks(place_id);

-- Same as every app table: RLS on, no policies, so the Data API exposes nothing.
alter table public.place_unlocks enable row level security;
