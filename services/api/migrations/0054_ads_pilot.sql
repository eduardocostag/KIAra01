BEGIN;
-- Traffic pilot (kiara_api/marketing_meta_ads.py run_pilot, ads_playbook.pilot_moves): with a monthly budget approved by the
-- owner, Kiara moves money between ads, raises a clearly cheap ad within the budget and swaps tired creatives.
--   marketing_meta_ads.pilot_changed_at: last time the pilot touched the ad (one move per ad every 2 days).
--   marketing_ads_events.kind: + budget (money moved) and replaced (tired ad swapped for a fresh post).
ALTER TABLE marketing_meta_ads ADD COLUMN IF NOT EXISTS pilot_changed_at timestamptz;

ALTER TABLE marketing_ads_events DROP CONSTRAINT IF EXISTS marketing_ads_events_kind_check;
ALTER TABLE marketing_ads_events ADD CONSTRAINT marketing_ads_events_kind_check
  CHECK (kind IN ('created', 'live', 'paused', 'resumed', 'failed', 'leads', 'suggested', 'finished', 'budget', 'replaced'));
COMMIT;
