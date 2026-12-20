-- Photos in pop-up chats (docs/API.md "Pop-up chats"): a message may carry one photo,
-- stored in the private Supabase Storage bucket `chat-photos` at
-- "<popup_id>/<message_id>.jpg". The backend strips JPEG metadata (EXIF/GPS) before
-- uploading, deletes the objects when the pop-up ends, and hands out signed links.
alter table public.chat_popup_messages add column if not exists photo_path text collate "C";

-- The bucket. Skipped where Supabase Storage does not exist (e.g. a plain Postgres
-- used for tests): the app then only needs the column above.
do $$
begin
  if exists (select 1 from information_schema.tables
             where table_schema = 'storage' and table_name = 'buckets') then
    insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
    values ('chat-photos', 'chat-photos', false, 3145728, array['image/jpeg'])
    on conflict (id) do nothing;
  end if;
end
$$;
