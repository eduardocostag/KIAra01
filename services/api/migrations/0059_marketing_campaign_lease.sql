-- One step of a campaign at a time: a retry or a second tab waits instead of doing the same step twice.
ALTER TABLE marketing_campaigns ADD COLUMN IF NOT EXISTS working_until timestamptz;
