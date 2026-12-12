BEGIN;
-- Tráfego pago pelo Chrome, part 2 (kiara_api/ads_browser.py): without the Meta API, each Meta ad of an approved campaign
-- is filled in the Meta Ads Manager by the same agents (Criativo uploads the art), and Kiara learns "Próxima" too.
ALTER TABLE ads_browser_runs ADD COLUMN IF NOT EXISTS meta_ad_id uuid;
ALTER TABLE ads_browser_runs DROP CONSTRAINT IF EXISTS ads_browser_runs_platform_check;
ALTER TABLE ads_browser_runs ADD CONSTRAINT ads_browser_runs_platform_check CHECK (platform IN ('google', 'meta'));
ALTER TABLE ads_browser_recipes DROP CONSTRAINT IF EXISTS ads_browser_recipes_platform_check;
ALTER TABLE ads_browser_recipes ADD CONSTRAINT ads_browser_recipes_platform_check CHECK (platform IN ('google', 'meta'));
ALTER TABLE ads_browser_recipes DROP CONSTRAINT IF EXISTS ads_browser_recipes_action_check;
ALTER TABLE ads_browser_recipes ADD CONSTRAINT ads_browser_recipes_action_check
  CHECK (action IN ('click', 'type', 'select', 'press', 'upload'));
COMMIT;
