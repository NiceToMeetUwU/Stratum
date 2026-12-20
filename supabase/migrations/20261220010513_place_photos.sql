-- Local spot photos (docs/API.md POST /places): one optional still image per spot, stored in
-- the PUBLIC Supabase Storage bucket `place-photos` at "<place_id>/<photo_id>.<ext>".
-- Only the backend writes it (service key); places.photo_url holds the object's public link,
-- which the API hides while the place is a locked hidden gem. No table change.

-- The bucket. Skipped where Supabase Storage does not exist (e.g. a plain Postgres used for
-- tests).
do $$
begin
  if exists (select 1 from information_schema.tables
             where table_schema = 'storage' and table_name = 'buckets') then
    insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
    values ('place-photos', 'place-photos', true, 5242880,
            array['image/jpeg', 'image/png', 'image/webp'])
    on conflict (id) do nothing;
  end if;
end
$$;
