BEGIN;

ALTER TABLE audit_log ADD COLUMN action TEXT;
ALTER TABLE audit_log ADD COLUMN actor_user TEXT;
ALTER TABLE audit_log ADD COLUMN actor_host TEXT;
ALTER TABLE audit_log ADD COLUMN actor_pid INTEGER;
ALTER TABLE audit_log ADD COLUMN argv_json TEXT;
ALTER TABLE audit_log ADD COLUMN diff_summary TEXT;
ALTER TABLE audit_log ADD COLUMN metadata_json TEXT;

COMMIT;
