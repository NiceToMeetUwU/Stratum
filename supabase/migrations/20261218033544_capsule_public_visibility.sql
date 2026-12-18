-- Public time capsules (docs/API.md "capsules"): allow visibility = 'public'.
-- The init migration declared the check inline on the column, so Postgres named it
-- capsules_visibility_check (<table>_<column>_check).
alter table public.capsules drop constraint if exists capsules_visibility_check;
alter table public.capsules
  add constraint capsules_visibility_check check (visibility in ('private','friends','public'));

-- Strangers' public capsules are listed by a bbox query filtered on visibility.
create index if not exists idx_capsules_visibility on public.capsules(visibility);
