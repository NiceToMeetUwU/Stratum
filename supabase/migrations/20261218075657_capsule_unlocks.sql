-- Permanent capsule unlocks (docs/ARCHITECTURE.md §1 "Unlock on site"): once a capsule
-- has been shown unlocked to an account (on site and past open_at), it stays open for
-- that account from anywhere. One row per (account, capsule); written by the capsule
-- endpoints. Same pattern as place_unlocks.
create table if not exists public.capsule_unlocks (
  user_id      text collate "C" not null references public.users(id) on delete cascade,
  capsule_id   text collate "C" not null references public.capsules(id) on delete cascade,
  unlocked_at  text collate "C" not null,
  primary key (user_id, capsule_id)
);
create index if not exists idx_capsule_unlocks_capsule on public.capsule_unlocks(capsule_id);

-- Same as every app table: RLS on, no policies, so the Data API exposes nothing.
alter table public.capsule_unlocks enable row level security;
