-- Local spots (docs/ARCHITECTURE.md §1 "Local spots"): places added by locals instead of
-- merchants. Such a place has merchant_id NULL and added_by_user_id set.
alter table public.places alter column merchant_id drop not null;
alter table public.places
  add column if not exists added_by_user_id text collate "C" references public.users(id) on delete cascade;
alter table public.places
  add constraint places_has_source check (merchant_id is not null or added_by_user_id is not null);
create index if not exists idx_places_added_by on public.places(added_by_user_id);
