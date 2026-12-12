-- 001_init.sql — initial schema. Never edit after merge; add 002_*.sql instead.
-- Conventions: TEXT ids with prefix (u_, m_, plc_, rev_, msg_, imp_, cap_, cmt_),
-- timestamps are UTC ISO8601 strings ending in 'Z', booleans are 0/1.

CREATE TABLE IF NOT EXISTS users (
  id            TEXT PRIMARY KEY,
  account_type  TEXT NOT NULL CHECK (account_type IN ('member', 'merchant')),
  display_name  TEXT NOT NULL,
  avatar        TEXT NOT NULL DEFAULT '🙂',
  color         TEXT NOT NULL DEFAULT '#2563eb',
  bio           TEXT NOT NULL DEFAULT '',
  home_label    TEXT,
  home_lat      REAL,
  home_lng      REAL,
  created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
  token       TEXT PRIMARY KEY,
  user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at  TEXT NOT NULL
);

-- stored in both directions (a->b and b->a)
CREATE TABLE IF NOT EXISTS friendships (
  user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  friend_id   TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at  TEXT NOT NULL,
  PRIMARY KEY (user_id, friend_id)
);

-- ---------- discover ----------
CREATE TABLE IF NOT EXISTS merchants (
  id             TEXT PRIMARY KEY,
  owner_user_id  TEXT NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
  name           TEXT NOT NULL,
  category       TEXT NOT NULL,
  description    TEXT NOT NULL DEFAULT '',
  lat            REAL NOT NULL,
  lng            REAL NOT NULL,
  address        TEXT NOT NULL DEFAULT '',
  area_label     TEXT NOT NULL DEFAULT '',
  created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS places (
  id           TEXT PRIMARY KEY,
  merchant_id  TEXT NOT NULL REFERENCES merchants(id) ON DELETE CASCADE,
  name         TEXT NOT NULL,
  category     TEXT NOT NULL CHECK (category IN ('food','cafe','nature','culture','shop','nightlife','stay','other')),
  description  TEXT NOT NULL,
  lat          REAL NOT NULL,
  lng          REAL NOT NULL,
  area_label   TEXT NOT NULL DEFAULT '',
  hidden_gem   INTEGER NOT NULL DEFAULT 0,
  tags         TEXT NOT NULL DEFAULT '[]',
  photo_url    TEXT,
  created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_places_latlng ON places(lat, lng);

CREATE TABLE IF NOT EXISTS reviews (
  id           TEXT PRIMARY KEY,
  place_id     TEXT NOT NULL REFERENCES places(id) ON DELETE CASCADE,
  user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  rating       INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
  body         TEXT NOT NULL,
  author_role  TEXT NOT NULL CHECK (author_role IN ('local','traveler','merchant')),
  created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reviews_place ON reviews(place_id, created_at);

-- ---------- chat ----------
CREATE TABLE IF NOT EXISTS chat_messages (
  id           TEXT PRIMARY KEY,
  user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  body         TEXT NOT NULL,
  lat          REAL NOT NULL,
  lng          REAL NOT NULL,
  area_label   TEXT NOT NULL DEFAULT '',
  author_role  TEXT NOT NULL CHECK (author_role IN ('local','traveler','merchant')),
  created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_created ON chat_messages(created_at);
CREATE INDEX IF NOT EXISTS idx_chat_latlng ON chat_messages(lat, lng);

-- ---------- footprints ----------
CREATE TABLE IF NOT EXISTS footprint_imports (
  id           TEXT PRIMARY KEY,
  user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title        TEXT NOT NULL,
  source       TEXT NOT NULL CHECK (source IN ('google_semantic','google_records','google_device','google_ios','gpx','seed','manual')),
  started_at   TEXT,
  ended_at     TEXT,
  point_count  INTEGER NOT NULL DEFAULT 0,
  visit_count  INTEGER NOT NULL DEFAULT 0,
  visibility   TEXT NOT NULL DEFAULT 'friends' CHECK (visibility IN ('private','friends')),
  created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fpi_user ON footprint_imports(user_id);

CREATE TABLE IF NOT EXISTS footprint_points (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  import_id    TEXT NOT NULL REFERENCES footprint_imports(id) ON DELETE CASCADE,
  user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  lat          REAL NOT NULL,
  lng          REAL NOT NULL,
  recorded_at  TEXT NOT NULL,
  kind         TEXT NOT NULL CHECK (kind IN ('visit','path')),
  place_name   TEXT
);
CREATE INDEX IF NOT EXISTS idx_fpp_import ON footprint_points(import_id, recorded_at);
CREATE INDEX IF NOT EXISTS idx_fpp_user_latlng ON footprint_points(user_id, lat, lng);

-- ---------- capsules ----------
CREATE TABLE IF NOT EXISTS capsules (
  id               TEXT PRIMARY KEY,
  user_id          TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title            TEXT NOT NULL,
  body             TEXT NOT NULL,
  lat              REAL NOT NULL,
  lng              REAL NOT NULL,
  place_label      TEXT NOT NULL DEFAULT '',
  unlock_radius_m  REAL NOT NULL DEFAULT 150,
  visibility       TEXT NOT NULL DEFAULT 'friends' CHECK (visibility IN ('private','friends')),
  open_at          TEXT,
  created_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_capsules_latlng ON capsules(lat, lng);

CREATE TABLE IF NOT EXISTS capsule_comments (
  id          TEXT PRIMARY KEY,
  capsule_id  TEXT NOT NULL REFERENCES capsules(id) ON DELETE CASCADE,
  user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  body        TEXT NOT NULL,
  created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cmt_capsule ON capsule_comments(capsule_id, created_at);

CREATE TABLE IF NOT EXISTS capsule_reactions (
  capsule_id  TEXT NOT NULL REFERENCES capsules(id) ON DELETE CASCADE,
  user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  emoji       TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  PRIMARY KEY (capsule_id, user_id, emoji)
);
