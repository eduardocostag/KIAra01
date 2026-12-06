-- KIARA Marketing: assisted publishing (no Meta API needed).
-- When the agency has not connected the Meta API (or the client's accounts are not linked), a scheduled post
-- becomes 'ready' at its time: someone posts it from the phone in one tap and marks it as published.

ALTER TABLE marketing_deliverables DROP CONSTRAINT IF EXISTS marketing_deliverables_publish_status_check;
ALTER TABLE marketing_deliverables ADD CONSTRAINT marketing_deliverables_publish_status_check
  CHECK (publish_status IN ('none', 'scheduled', 'waiting_approval', 'publishing', 'ready', 'published', 'failed'));
