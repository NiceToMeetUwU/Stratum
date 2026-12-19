-- Daily picks (docs/ARCHITECTURE.md §1 "Hidden gems & stamps: daily ranking rule"): once a
-- day, at 00:00 Japan time, the stamps feature ranks every stamp area's places and stores
-- the day's picks here. They are that day's stamps and its hidden gems (places.hidden_gem
-- is set to 1 for exactly these places). Old days are kept, so the team can audit every
-- day's ranking.

-- One row per ranked day, written in the same transaction as its picks: it says the day
-- was ranked even when an area had no candidates. Inserting it first (ON CONFLICT DO
-- NOTHING) is what keeps two servers from ranking the same day twice.
create table if not exists public.daily_pick_runs (
  day          text collate "C" primary key,   -- 'YYYY-MM-DD', the date in Japan (UTC+9)
  computed_at  text collate "C" not null
);

-- The picks of each day and stamp area (areas.py ids), with what the score was made of.
-- An audit record: place_id has no foreign key, and the place's name and category are
-- copied at ranking time, so past days stay readable after a place is deleted.
create table if not exists public.daily_picks (
  day             text collate "C" not null references public.daily_pick_runs(day) on delete cascade,
  area_id         text collate "C" not null,
  place_id        text collate "C" not null,   -- places.id when ranked; the place may be gone since
  place_name      text collate "C" not null,   -- the place's name and category when ranked
  category        text collate "C" not null,
  rank            integer not null,            -- pick order in the area, 1 = picked first
  score           double precision not null,   -- stamps.scoring.place_score (picks always have reviews)
  local_count     integer not null,
  traveler_count  integer not null,
  computed_at     text collate "C" not null,
  primary key (day, area_id, place_id)
);
create index if not exists idx_daily_picks_place on public.daily_picks(place_id);

-- Same as every app table: RLS on, no policies, so the Data API exposes nothing.
alter table public.daily_pick_runs enable row level security;
alter table public.daily_picks enable row level security;
