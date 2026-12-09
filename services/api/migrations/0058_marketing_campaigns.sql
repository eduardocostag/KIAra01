BEGIN;
-- Campanha completa (kiara_api/marketing_campaign.py): the company asks for a campaign in one sentence and Kiara's
-- "team" (strategist, copywriter, designer, traffic manager, reviewer) delivers it, one step per call, for one approval.
-- Tenant data (RLS). The pieces are ordinary marketing_deliverables tagged with the campaign.
CREATE TABLE IF NOT EXISTS marketing_campaigns (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL,
  brief text NOT NULL CHECK (length(btrim(brief)) BETWEEN 3 AND 1500),
  status text NOT NULL DEFAULT 'working' CHECK (status IN ('working', 'ready', 'approved', 'failed')),
  plan jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(plan) = 'object' AND pg_column_size(plan) <= 65536),
  log jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(log) = 'array' AND pg_column_size(log) <= 16384),
  error text NOT NULL DEFAULT '' CHECK (length(error) <= 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  FOREIGN KEY (organization_id, client_id) REFERENCES marketing_clients (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS marketing_campaigns_client_idx ON marketing_campaigns (organization_id, client_id, created_at DESC);

ALTER TABLE marketing_deliverables ADD COLUMN IF NOT EXISTS campaign_id uuid;
CREATE INDEX IF NOT EXISTS marketing_deliverables_campaign_idx ON marketing_deliverables (organization_id, campaign_id)
  WHERE campaign_id IS NOT NULL;

DO $rls$
BEGIN
  ALTER TABLE marketing_campaigns ENABLE ROW LEVEL SECURITY;
  ALTER TABLE marketing_campaigns FORCE ROW LEVEL SECURITY;
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'marketing_campaigns' AND policyname = 'marketing_campaigns_tenant_policy') THEN
    CREATE POLICY marketing_campaigns_tenant_policy ON marketing_campaigns FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
  REVOKE ALL ON marketing_campaigns FROM PUBLIC;
END
$rls$;

DO $access$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('REVOKE ALL ON marketing_campaigns FROM %I', role_name);
    END IF;
  END LOOP;
  FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_campaigns TO %I', role_name);
    END IF;
  END LOOP;
END
$access$;

COMMIT;
