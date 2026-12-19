-- Capsule photos may also be GIFs (docs/API.md "capsules"): an animated GIF is stored as
-- uploaded (metadata blocks stripped by the backend), with content type image/gif.
-- Skipped where Supabase Storage does not exist (e.g. a plain Postgres used for tests).
do $$
begin
  if exists (select 1 from information_schema.tables
             where table_schema = 'storage' and table_name = 'buckets') then
    update storage.buckets
       set allowed_mime_types = array['image/jpeg', 'image/png', 'image/webp', 'image/gif']
     where id = 'capsule-photos';
  end if;
end
$$;
