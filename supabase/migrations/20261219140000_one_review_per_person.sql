-- One review per person and place (docs/ARCHITECTURE.md §1 "Reviews"): a second review
-- is refused (409); the author edits theirs instead (PATCH), which sets edited_at.
alter table public.reviews add column if not exists edited_at text collate "C";
create unique index if not exists uq_reviews_place_user on public.reviews(place_id, user_id);
