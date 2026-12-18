-- Capsule photos (docs/API.md "capsules"): one optional photo per capsule, stored in
-- the private Supabase Storage bucket `capsule-photos` at "<capsule_id>/<photo_id>.<ext>".
-- Only the backend reads and writes it (service key); viewers get short-lived signed links.
alter table public.capsules add column if not exists photo_path text collate "C";

-- The bucket. Skipped where Supabase Storage does not exist (e.g. a plain Postgres
-- used for tests): the app then only needs the column above.
do $$
begin
  if exists (select 1 from information_schema.tables
             where table_schema = 'storage' and table_name = 'buckets') then
    insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
    values ('capsule-photos', 'capsule-photos', false, 5242880,
            array['image/jpeg', 'image/png', 'image/webp'])
    on conflict (id) do nothing;
  end if;
end
$$;
