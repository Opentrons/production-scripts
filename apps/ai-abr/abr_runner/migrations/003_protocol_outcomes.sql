CREATE TABLE protocol_outcomes (
  id              INTEGER PRIMARY KEY AUTOINCREMENT,
  driver_run_id   TEXT REFERENCES runs(run_id),
  robot_ip        TEXT NOT NULL,
  robot_run_id    TEXT,
  protocol_name   TEXT,
  leg             TEXT,
  outcome         TEXT NOT NULL,
  robot_status    TEXT,
  api_version     TEXT,
  system_version  TEXT,
  robot_serial    TEXT,
  started_at      TEXT,
  completed_at    TEXT,
  recorded_at     TEXT NOT NULL,
  UNIQUE (robot_ip, robot_run_id)
);
CREATE INDEX protocol_outcomes_ip_idx ON protocol_outcomes(robot_ip, recorded_at);
CREATE INDEX protocol_outcomes_version_idx ON protocol_outcomes(api_version, recorded_at);
INSERT INTO schema_version (version) VALUES (3);
