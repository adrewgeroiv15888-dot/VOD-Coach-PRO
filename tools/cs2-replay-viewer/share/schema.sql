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
