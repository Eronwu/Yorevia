PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS sources(
 id TEXT PRIMARY KEY, root TEXT NOT NULL UNIQUE, name TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assets(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, title TEXT NOT NULL,
 captured_at TEXT, date_source TEXT NOT NULL DEFAULT 'unknown', date_manual INTEGER NOT NULL DEFAULT 0,
 width INTEGER, height INTEGER, latitude REAL, longitude REAL,
 thumb TEXT, note_text TEXT NOT NULL DEFAULT '', face_status TEXT NOT NULL DEFAULT 'pending',
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS locations(
 source_id TEXT NOT NULL REFERENCES sources(id), relative_path TEXT NOT NULL,
 asset_id TEXT NOT NULL REFERENCES assets(id), size INTEGER NOT NULL, mtime_ns INTEGER NOT NULL,
 available INTEGER NOT NULL DEFAULT 1, scan_id TEXT NOT NULL,
 PRIMARY KEY(source_id,relative_path)
);
CREATE TABLE IF NOT EXISTS baidu_photos(
 asset_id TEXT PRIMARY KEY REFERENCES assets(id), account TEXT NOT NULL, fsid TEXT NOT NULL,
 path TEXT NOT NULL, size INTEGER NOT NULL, mtime INTEGER NOT NULL, UNIQUE(account,fsid)
);
CREATE TABLE IF NOT EXISTS people(
 id TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS faces(
 id TEXT PRIMARY KEY, asset_id TEXT NOT NULL REFERENCES assets(id),
 person_id TEXT NOT NULL REFERENCES people(id), box TEXT NOT NULL,
 embedding BLOB NOT NULL, thumb TEXT NOT NULL, confidence REAL NOT NULL,
 locked INTEGER NOT NULL DEFAULT 0, ignored INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS relationships(
 id TEXT PRIMARY KEY, a TEXT NOT NULL REFERENCES people(id), b TEXT NOT NULL REFERENCES people(id),
 label TEXT NOT NULL, start_date TEXT, end_date TEXT, CHECK(a<>b)
);
CREATE TABLE IF NOT EXISTS stories(
 id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL,
 happened_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS story_assets(
 story_id TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
 asset_id TEXT NOT NULL REFERENCES assets(id), PRIMARY KEY(story_id,asset_id)
);
CREATE TABLE IF NOT EXISTS story_people(
 story_id TEXT NOT NULL REFERENCES stories(id) ON DELETE CASCADE,
 person_id TEXT NOT NULL REFERENCES people(id), PRIMARY KEY(story_id,person_id)
);
-- Additive to v1. Unfinished work never participates in timeline queries or exports.
CREATE TABLE IF NOT EXISTS story_drafts(
 draft_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, story_id TEXT REFERENCES stories(id),
 base_updated_at TEXT, title TEXT NOT NULL, body TEXT NOT NULL, happened_at TEXT, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS draft_assets(
 draft_id TEXT NOT NULL REFERENCES story_drafts(draft_id) ON DELETE CASCADE,
 asset_id TEXT NOT NULL REFERENCES assets(id), PRIMARY KEY(draft_id,asset_id)
);
CREATE TABLE IF NOT EXISTS draft_people(
 draft_id TEXT NOT NULL REFERENCES story_drafts(draft_id) ON DELETE CASCADE,
 person_id TEXT NOT NULL REFERENCES people(id), PRIMARY KEY(draft_id,person_id)
);
-- Human edits survive re-indexing. Undo stores links and flags, never embeddings.
CREATE TABLE IF NOT EXISTS correction_history(
 seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, action TEXT NOT NULL,
 owner_id TEXT NOT NULL, owner_name TEXT NOT NULL, other_name TEXT NOT NULL,
 quantity INTEGER NOT NULL, created_at TEXT NOT NULL, payload TEXT NOT NULL, expected TEXT NOT NULL
);
-- A backup cannot implicitly authorize access to the old machine's directories.
CREATE TABLE IF NOT EXISTS detached_sources(
 source_id TEXT PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE
);
-- Keep the last durable scan checkpoint per source, never a path queue.
CREATE TABLE IF NOT EXISTS scan_reports(
 source_id TEXT PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
 status TEXT NOT NULL, updated_at TEXT NOT NULL, report TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_assets_date ON assets(captured_at);
CREATE INDEX IF NOT EXISTS ix_locations_asset ON locations(asset_id);
CREATE INDEX IF NOT EXISTS ix_faces_person ON faces(person_id,ignored);
CREATE INDEX IF NOT EXISTS ix_faces_asset ON faces(asset_id,ignored);
CREATE INDEX IF NOT EXISTS ix_story_assets_asset ON story_assets(asset_id);
-- Cover the graph's asset-to-person join without reading full notes or embeddings.
CREATE INDEX IF NOT EXISTS ix_assets_id_date ON assets(id,captured_at);
CREATE INDEX IF NOT EXISTS ix_faces_active_asset ON faces(asset_id,person_id) WHERE ignored=0;
CREATE INDEX IF NOT EXISTS ix_faces_active_person ON faces(person_id,confidence DESC,id) WHERE ignored=0;
-- Date ranges and the all-time companion list do not need full assets or embeddings.
CREATE INDEX IF NOT EXISTS ix_assets_period ON assets(captured_at,id);
CREATE INDEX IF NOT EXISTS ix_faces_companions ON faces(person_id,asset_id,id) WHERE ignored=0;
PRAGMA user_version=1;
