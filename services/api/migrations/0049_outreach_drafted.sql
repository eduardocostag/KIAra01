-- What Kiara drafted for a first message, kept only when the salesperson changed it before sending:
-- the next drafts of the same workspace learn the owner's style from these corrections.
BEGIN;

ALTER TABLE outreach_activities
  ADD COLUMN IF NOT EXISTS drafted text NOT NULL DEFAULT '' CHECK (length(drafted) <= 20000);

COMMIT;
