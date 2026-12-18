-- Real accounts (docs/ARCHITECTURE.md "Authentication"): a profile in public.users is
-- linked to its Supabase Auth account by auth_user_id (the uuid of auth.users).
-- Seed / demo users keep auth_user_id = null; demo login only works for those.
-- No foreign key to auth.users, so the schema also builds on a plain Postgres (tests).
alter table public.users add column if not exists auth_user_id uuid;
create unique index if not exists users_auth_user_id_key on public.users (auth_user_id);
