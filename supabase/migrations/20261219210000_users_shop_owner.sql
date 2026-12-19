-- "I'm a shop owner" (docs/API.md "users"): set at sign-up or later in the account panel.
-- Only decides whether the client offers shop sign-up (POST /merchant/join); merchants
-- always count as shop owners (core/schemas.user_me), whatever this column says.
-- Booleans are 0/1 integers (init schema).
alter table public.users add column if not exists is_shop_owner integer not null default 0
  check (is_shop_owner in (0, 1));
