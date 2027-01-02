-- Only a trusted operator may add grants. The Worker can consume or reject a grant.
CREATE TABLE IF NOT EXISTS grants (
  digest TEXT PRIMARY KEY CHECK(length(digest)=64),
  replay TEXT NOT NULL CHECK(length(replay)=64),
  scene TEXT NOT NULL CHECK(length(scene)=64),
  expires INTEGER NOT NULL,
  remaining INTEGER NOT NULL CHECK(remaining BETWEEN 0 AND 24),
  revoked INTEGER NOT NULL DEFAULT 0 CHECK(revoked IN (0,1))
) STRICT;
CREATE TABLE IF NOT EXISTS reads (
  month TEXT PRIMARY KEY,
  used INTEGER NOT NULL CHECK(used BETWEEN 1 AND 10000)
) STRICT;

CREATE TABLE IF NOT EXISTS owners (
 uid TEXT PRIMARY KEY, login TEXT UNIQUE NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
) STRICT;
CREATE TABLE IF NOT EXISTS sessions (
 digest TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES owners(uid), expires INTEGER NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS scenes (
 map TEXT PRIMARY KEY, hash TEXT NOT NULL, bytes INTEGER NOT NULL CHECK(bytes BETWEEN 1 AND 134217728),
 enabled INTEGER NOT NULL DEFAULT 1
) STRICT;
CREATE TABLE IF NOT EXISTS uploads (
 id TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES owners(uid), map TEXT NOT NULL, scene TEXT NOT NULL,
 sha TEXT NOT NULL, size INTEGER NOT NULL CHECK(size BETWEEN 1 AND 268435456),
 chunks TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0,
 state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','ready','discarding')),
 created INTEGER NOT NULL DEFAULT(unixepoch()), busy TEXT, until INTEGER DEFAULT 0,
 UNIQUE(uid,sha)
) STRICT;
CREATE TABLE IF NOT EXISTS links (
 digest TEXT PRIMARY KEY, upload TEXT NOT NULL REFERENCES uploads(id), expires INTEGER NOT NULL,
 remaining INTEGER NOT NULL DEFAULT 24, revoked INTEGER NOT NULL DEFAULT 0
) STRICT;
CREATE INDEX IF NOT EXISTS links_upload ON links(upload);
CREATE TABLE IF NOT EXISTS meters (kind TEXT PRIMARY KEY, used INTEGER NOT NULL) STRICT;

-- No grandfathering of ready rows from before full wire validation.
CREATE TABLE IF NOT EXISTS verified_v1 (
 upload TEXT PRIMARY KEY REFERENCES uploads(id), sha TEXT NOT NULL, map TEXT NOT NULL
) STRICT;
CREATE TRIGGER IF NOT EXISTS publish_verified_v1 AFTER INSERT ON verified_v1
BEGIN
 UPDATE uploads SET state='ready' WHERE id=NEW.upload AND sha=NEW.sha AND map=NEW.map;
END;

-- Separate namespace: v2 never obtains a v1 verification receipt.
CREATE TABLE IF NOT EXISTS verified_windows (
 upload TEXT PRIMARY KEY REFERENCES uploads(id), sha TEXT NOT NULL, map TEXT NOT NULL
) STRICT;
CREATE TRIGGER IF NOT EXISTS publish_windows AFTER INSERT ON verified_windows
BEGIN
 UPDATE uploads SET state='ready' WHERE id=NEW.upload AND sha=NEW.sha AND map=NEW.map;
END;
CREATE TABLE IF NOT EXISTS window_reads (
 grant_hash TEXT PRIMARY KEY REFERENCES links(digest), left_count INTEGER NOT NULL
) STRICT;
CREATE TRIGGER IF NOT EXISTS issue_windows AFTER INSERT ON links
WHEN EXISTS(SELECT 1 FROM verified_windows WHERE upload=NEW.upload)
BEGIN
 INSERT INTO window_reads VALUES(NEW.digest,1024);
END;
CREATE VIEW IF NOT EXISTS approved_replays AS
 SELECT * FROM verified_v1 UNION ALL SELECT * FROM verified_windows;
