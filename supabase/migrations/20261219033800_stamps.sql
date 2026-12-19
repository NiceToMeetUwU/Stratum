-- Stamp collections (docs/ARCHITECTURE.md §1 "Stamps"): the stamps an account has
-- collected, one row per (account, place). Which places are stamps is computed from
-- places and reviews on every request and never stored; area_id records the stamp
-- area the place was collected in (features/stamps/areas.py).
create table if not exists public.stamp_collections (
  user_id       text collate "C" not null references public.users(id) on delete cascade,
  place_id      text collate "C" not null references public.places(id) on delete cascade,
  area_id       text collate "C" not null,
  collected_at  text collate "C" not null,
  primary key (user_id, place_id)
);
create index if not exists idx_stamp_collections_place on public.stamp_collections(place_id);

-- Same as every app table: RLS on, no policies, so the Data API exposes nothing.
alter table public.stamp_collections enable row level security;
