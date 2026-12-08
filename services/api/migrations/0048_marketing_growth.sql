BEGIN;
-- KIARA Marketing that learns and turns traffic into conversations (kiara_api/marketing_insights.py, marketing_meta_ads.py).
--   marketing_post_metrics: real numbers of each published post (reach, likes, saves...) read from Meta.
--   marketing_account_metrics: one snapshot a day of the company's followers, to measure growth.
--   marketing_clients: the Meta ad account and the ads choices (where the customers are, the most a conversation may cost).
--   marketing_meta_ads: "send a WhatsApp message" ads that boost a published post. Kiara suggests, the owner approves,
--     Kiara creates them in the owner's own ad account, follows the numbers and pauses an ad that got too expensive.
--   marketing_meta_lead_seen: Meta lead-form answers already turned into CRM contacts (never twice).
--   marketing_jobs: new kinds insights (metrics, every 6 hours) and meta_ads (ads numbers and leads, every hour).

DO $kinds$
DECLARE constraint_name text;
BEGIN
  FOR constraint_name IN
    SELECT conname FROM pg_constraint
    WHERE conrelid = 'marketing_jobs'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%kind%'
  LOOP
    EXECUTE format('ALTER TABLE marketing_jobs DROP CONSTRAINT %I', constraint_name);
  END LOOP;
END
$kinds$;
ALTER TABLE marketing_jobs ADD CONSTRAINT marketing_jobs_kind_check
  CHECK (kind IN ('publish', 'autopilot', 'ads_sync', 'insights', 'meta_ads'));

ALTER TABLE marketing_clients
  ADD COLUMN IF NOT EXISTS meta_ad_account_id text NOT NULL DEFAULT '' CHECK (meta_ad_account_id ~ '^[0-9]{0,30}$'),
  ADD COLUMN IF NOT EXISTS meta_ad_account_name text NOT NULL DEFAULT '' CHECK (length(meta_ad_account_name) <= 200),
  ADD COLUMN IF NOT EXISTS ads_settings jsonb NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(ads_settings) = 'object' AND pg_column_size(ads_settings) <= 4096);

CREATE TABLE IF NOT EXISTS marketing_post_metrics (
  organization_id uuid NOT NULL,
  deliverable_id uuid NOT NULL,
  channel text NOT NULL CHECK (channel IN ('instagram', 'facebook')),
  media_id text NOT NULL DEFAULT '' CHECK (length(media_id) <= 100),
  reach bigint NOT NULL DEFAULT 0 CHECK (reach >= 0),
  views bigint NOT NULL DEFAULT 0 CHECK (views >= 0),
  likes bigint NOT NULL DEFAULT 0 CHECK (likes >= 0),
  comments bigint NOT NULL DEFAULT 0 CHECK (comments >= 0),
  saves bigint NOT NULL DEFAULT 0 CHECK (saves >= 0),
  shares bigint NOT NULL DEFAULT 0 CHECK (shares >= 0),
  interactions bigint NOT NULL DEFAULT 0 CHECK (interactions >= 0),
  measured_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, deliverable_id, channel),
  FOREIGN KEY (organization_id, deliverable_id) REFERENCES marketing_deliverables (organization_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS marketing_account_metrics (
  organization_id uuid NOT NULL,
  client_id uuid NOT NULL,
  day date NOT NULL,
  followers bigint NOT NULL DEFAULT 0 CHECK (followers >= 0),
  PRIMARY KEY (organization_id, client_id, day),
  FOREIGN KEY (organization_id, client_id) REFERENCES marketing_clients (organization_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS marketing_meta_ads (
  organization_id uuid NOT NULL,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL,
  deliverable_id uuid,
  status text NOT NULL DEFAULT 'suggested'
    CHECK (status IN ('suggested', 'creating', 'review', 'active', 'paused', 'finished', 'failed', 'dismissed')),
  title text NOT NULL DEFAULT '' CHECK (length(title) <= 300),
  reason text NOT NULL DEFAULT '' CHECK (length(reason) <= 1000),
  ig_media_id text NOT NULL DEFAULT '' CHECK (ig_media_id ~ '^[0-9]{0,40}$'),
  daily_budget_cents integer NOT NULL CHECK (daily_budget_cents BETWEEN 100 AND 1000000),
  days integer NOT NULL CHECK (days BETWEEN 1 AND 60),
  radius_km numeric(5, 1) NOT NULL CHECK (radius_km BETWEEN 1 AND 80),
  campaign_id text NOT NULL DEFAULT '' CHECK (campaign_id ~ '^[0-9]{0,40}$'),
  adset_id text NOT NULL DEFAULT '' CHECK (adset_id ~ '^[0-9]{0,40}$'),
  creative_id text NOT NULL DEFAULT '' CHECK (creative_id ~ '^[0-9]{0,40}$'),
  ad_id text NOT NULL DEFAULT '' CHECK (ad_id ~ '^[0-9]{0,40}$'),
  starts_at timestamptz,
  ends_at timestamptz,
  spend_cents bigint NOT NULL DEFAULT 0 CHECK (spend_cents >= 0),
  impressions bigint NOT NULL DEFAULT 0 CHECK (impressions >= 0),
  reach bigint NOT NULL DEFAULT 0 CHECK (reach >= 0),
  clicks bigint NOT NULL DEFAULT 0 CHECK (clicks >= 0),
  conversations bigint NOT NULL DEFAULT 0 CHECK (conversations >= 0),
  paused_reason text NOT NULL DEFAULT '' CHECK (length(paused_reason) <= 500),
  error text NOT NULL DEFAULT '' CHECK (length(error) <= 1000),
  approved_by uuid,
  approved_at timestamptz,
  synced_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  FOREIGN KEY (organization_id, client_id) REFERENCES marketing_clients (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS marketing_meta_ads_ad_idx ON marketing_meta_ads (organization_id, ad_id) WHERE ad_id <> '';

CREATE TABLE IF NOT EXISTS marketing_meta_lead_seen (
  organization_id uuid NOT NULL,
  lead_id text NOT NULL CHECK (lead_id ~ '^[0-9]{1,40}$'),
  seen_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, lead_id)
);

DO $rls$
DECLARE table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['marketing_post_metrics', 'marketing_account_metrics', 'marketing_meta_ads', 'marketing_meta_lead_seen'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = table_name AND policyname = table_name || '_tenant_policy') THEN
      EXECUTE format('CREATE POLICY %I ON %I FOR ALL USING (organization_id = kiara.current_organization_id()) '
                     'WITH CHECK (organization_id = kiara.current_organization_id())', table_name || '_tenant_policy', table_name);
    END IF;
  END LOOP;
END
$rls$;

REVOKE ALL ON marketing_post_metrics, marketing_account_metrics, marketing_meta_ads, marketing_meta_lead_seen FROM PUBLIC;
DO $access$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('REVOKE ALL ON marketing_post_metrics, marketing_account_metrics, marketing_meta_ads, marketing_meta_lead_seen FROM %I', role_name);
    END IF;
  END LOOP;
  FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_post_metrics, marketing_account_metrics, marketing_meta_ads, '
                     'marketing_meta_lead_seen TO %I', role_name);
    END IF;
  END LOOP;
END
$access$;

-- Clients already linked to Instagram/Facebook start being measured (and checked for ads) right away.
INSERT INTO marketing_jobs(organization_id,kind,ref_id,due_at)
SELECT organization_id,'insights',id,now() FROM marketing_clients WHERE ig_user_id<>'' OR fb_page_id<>''
ON CONFLICT (organization_id,kind,ref_id) DO NOTHING;

COMMIT;
