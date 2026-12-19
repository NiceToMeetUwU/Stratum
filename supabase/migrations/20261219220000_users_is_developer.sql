-- Developer accounts (docs/ARCHITECTURE.md §4 "Developer accounts"): only they get the
-- development tools (location simulator, GET /presets, /dev/* pages). Everyone else,
-- including every new account, is a normal user.
alter table public.users add column if not exists is_developer boolean not null default false;

-- The five developer seed accounts (ARCHITECTURE §6). On a fresh database the seed sets
-- the flag itself (seed/users.py); this backfills databases that were seeded earlier.
update public.users set is_developer = true
 where id in ('u_an', 'u_mika', 'u_sora', 'u_megan', 'u_sam') and not is_developer;
