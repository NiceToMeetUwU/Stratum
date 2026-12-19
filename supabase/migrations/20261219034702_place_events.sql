-- Events (docs/ARCHITECTURE.md §1 "Events"): a temporary kind of local recommendation.
-- A place with category 'event' has expires_at set (UTC ISO 8601 text, like every other
-- time column); after that moment it no longer shows anywhere. Other places never expire.
alter table public.places drop constraint if exists places_category_check;
alter table public.places
  add constraint places_category_check
  check (category in ('food','cafe','nature','culture','shop','nightlife','stay','other','event'));
alter table public.places add column if not exists expires_at text collate "C";
alter table public.places
  add constraint places_event_expiry check ((category = 'event') = (expires_at is not null));
create index if not exists idx_places_expires_at on public.places(expires_at) where expires_at is not null;
