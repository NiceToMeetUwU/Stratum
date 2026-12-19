-- Username accounts (docs/ARCHITECTURE.md §4 "Authentication"): real accounts sign in with a
-- username and a password checked by our backend, no longer through Supabase Auth.
--
-- users.username       already normalized by the backend (NFKC, casefolded, trimmed), so a
--                      plain unique index makes usernames case-insensitively unique.
-- users.password_hash  "scrypt$n$r$p$salt_b64$hash_b64" (users/passwords.py). NULL marks a
--                      seeded demo account: those never sign in with a password and are the
--                      only ones demo login accepts.
-- users.auth_user_id stays (unused) so no data is dropped.
--
-- Re-runnable: columns and index use "if not exists", the backfill only fills NULLs.
alter table public.users add column if not exists username text collate "C";
alter table public.users add column if not exists password_hash text collate "C";

-- Backfill: the id without its "u_" / "u_m_" prefix (u_an -> an, u_m_kamo -> kamo), the same
-- name the demo sign-in form uses (web/js/features/session/signin.js), so nobody can sign up
-- under a demo account's name. Characters outside [a-z0-9_.-] are dropped; a clash gets a
-- numeric suffix (oldest row keeps the plain name). Seed ids are ASCII, so lower() is
-- enough here. backend/app/seed/users.py writes the same names for newly seeded users.
with base as (
  select id, seq,
         coalesce(nullif(left(regexp_replace(lower(regexp_replace(id, '^u_(m_)?', '')),
                                             '[^a-z0-9_.-]', '', 'g'), 26), ''), 'user') as name
  from public.users
  where username is null
), ranked as (
  select id, name, row_number() over (partition by name order by seq) as n from base
)
update public.users u
   set username = case when r.n = 1 then r.name else r.name || r.n::text end
  from ranked r
 where u.id = r.id;

create unique index if not exists users_username_key on public.users (username);

-- An account made through the old Supabase Auth sign-in (auth_user_id set) is a real person:
-- it must not turn into a "demo account" that anyone can sign in to. "!" is no valid hash,
-- so it stays real but locked (no password sign-in, no demo login).
update public.users set password_hash = '!' where auth_user_id is not null and password_hash is null;
