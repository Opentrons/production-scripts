-- source: 'driver' when a driver recorded the outcome, else 'detected' by the robot poller.
-- Memory columns come from robot_memory_samples taken while the run was live, so start/end are
-- the first and last samples seen, not the exact start and end of the run.
ALTER TABLE protocol_outcomes ADD COLUMN source TEXT;
ALTER TABLE protocol_outcomes ADD COLUMN robot_name TEXT;
ALTER TABLE protocol_outcomes ADD COLUMN protocol_id TEXT;
ALTER TABLE protocol_outcomes ADD COLUMN created_at TEXT;
ALTER TABLE protocol_outcomes ADD COLUMN setup_s REAL;
ALTER TABLE protocol_outcomes ADD COLUMN duration_s REAL;
ALTER TABLE protocol_outcomes ADD COLUMN command_count INTEGER;
ALTER TABLE protocol_outcomes ADD COLUMN error_count INTEGER;
ALTER TABLE protocol_outcomes ADD COLUMN error_recovery INTEGER;
ALTER TABLE protocol_outcomes ADD COLUMN mem_samples INTEGER;
ALTER TABLE protocol_outcomes ADD COLUMN mem_total_mb REAL;
ALTER TABLE protocol_outcomes ADD COLUMN mem_used_start_mb REAL;
ALTER TABLE protocol_outcomes ADD COLUMN mem_used_peak_mb REAL;
ALTER TABLE protocol_outcomes ADD COLUMN mem_used_end_mb REAL;
ALTER TABLE protocol_outcomes ADD COLUMN server_rss_start_mb REAL;
ALTER TABLE protocol_outcomes ADD COLUMN server_rss_peak_mb REAL;
ALTER TABLE protocol_outcomes ADD COLUMN server_rss_end_mb REAL;

CREATE TABLE robot_memory_samples (
  id               INTEGER PRIMARY KEY AUTOINCREMENT,
  robot_ip         TEXT NOT NULL,
  robot_run_id     TEXT NOT NULL,
  ts               TEXT NOT NULL,
  mem_total_kb     INTEGER,
  mem_available_kb INTEGER,
  server_rss_kb    INTEGER
);
CREATE INDEX robot_memory_samples_run_idx ON robot_memory_samples(robot_ip, robot_run_id, ts);
CREATE INDEX robot_memory_samples_ts_idx ON robot_memory_samples(ts);
INSERT INTO schema_version (version) VALUES (4);
