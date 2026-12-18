-- Friend requests (docs/API.md "users"): friendship needs both sides, because friends
-- see each other's `friends` capsules and footprint trails. A pending request is one
-- row; accepting it deletes the row and inserts the two friendships rows.
create table if not exists public.friend_requests (
  from_user_id  text collate "C" not null references public.users(id) on delete cascade,
  to_user_id    text collate "C" not null references public.users(id) on delete cascade,
  created_at    text collate "C" not null,
  primary key (from_user_id, to_user_id),
  check (from_user_id <> to_user_id)
);
create index if not exists idx_friend_requests_to on public.friend_requests(to_user_id);

-- Same as every app table: RLS on, no policies, so the Data API exposes nothing.
alter table public.friend_requests enable row level security;
