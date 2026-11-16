-- SafeDig Agent: clear processed data so a demo starts empty.
--
-- Stop the worker first. This cannot be undone.
-- Do not move this file into backend/db: migrate.py runs every .sql file in that folder.
--
-- Cleared: Dashboard, Order Summary, Live Monitor, and the Intake, Upload and Audit logs.
-- Kept: users, roles, mailboxes, folders, integration, AI settings, questions, asset owners
--       and the list of mail already read.
--
-- This only clears the database. reset_demo.py also clears the stored PDFs and the
-- Client Receiver, which keeps its data in files, not tables.

BEGIN;

-- The Intake log is how the system knows a message was already read, so keep that
-- list first. Without it, every message from the last 7 days is processed again.
INSERT INTO intake_read_mail (source_id, message_ref)
SELECT DISTINCT source_id, message_ref FROM intake_events
WHERE source_type = 'EMAIL' AND source_id IS NOT NULL AND message_ref IS NOT NULL
ON CONFLICT DO NOTHING;

TRUNCATE TABLE job_lsbud_asset_owner, document_questions, validation_issues, agent_runs,
               upload_logs, email_messages, audit_log, intake_events RESTART IDENTITY;

-- DELETE, not TRUNCATE, because agent_feedback references documents and is kept.
DELETE FROM documents;
DELETE FROM orders;

-- To also forget which mail was read and clear the reviewer corrections, remove the two dashes below.
-- TRUNCATE TABLE intake_read_mail, agent_feedback RESTART IDENTITY;

COMMIT;
