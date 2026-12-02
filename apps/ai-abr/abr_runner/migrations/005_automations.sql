-- robots, release_robots: driver script ids. rtp: {robot: {protocol name: {variableName: value}}}.
-- last_fired: the local minute (YYYY-MM-DDTHH:MM) it last started drivers, so a cron fires once a minute.
-- release_tag: the newest GitHub release seen; NULL until the first poll after release_robots is set.
CREATE TABLE automations (
  automation_id  TEXT PRIMARY KEY,
  name           TEXT NOT NULL,
  robots         TEXT NOT NULL DEFAULT '[]',
  mode           TEXT NOT NULL DEFAULT '24/7',
  start          TEXT NOT NULL DEFAULT 'forward',
  rtp            TEXT NOT NULL DEFAULT '{}',
  cron           TEXT,
  release_robots TEXT NOT NULL DEFAULT '[]',
  release_tag    TEXT,
  enabled        INTEGER NOT NULL DEFAULT 1,
  last_fired     TEXT,
  created_by     TEXT NOT NULL,
  created_at     TEXT NOT NULL
);
INSERT INTO schema_version (version) VALUES (5);
