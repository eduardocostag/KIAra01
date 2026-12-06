BEGIN;
-- KIARA Marketing: monthly report per client. Kiara assembles the month from the deliveries and the client's answers
-- (metrics, a snapshot taken when generated), the agency types the results it measures elsewhere (reach, leads, ad
-- spend) and the AI writes the summary, highlights and next steps, which the agency can edit. A published report
-- shows on the client's approval link. kiara_api/marketing_reports.py. Tenant data: RLS forced, no browser access.

CREATE TABLE IF NOT EXISTS marketing_reports (
  organization_id uuid NOT NULL,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL,
  month date NOT NULL CHECK (extract(day FROM month) = 1),
  status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published')),
  metrics jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(metrics) = 'object' AND pg_column_size(metrics) <= 131072),
  results jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(results) = 'object' AND pg_column_size(results) <= 16384),
  summary text NOT NULL DEFAULT '' CHECK (length(summary) <= 6000),
  highlights text NOT NULL DEFAULT '' CHECK (length(highlights) <= 4000),
  next_steps text NOT NULL DEFAULT '' CHECK (length(next_steps) <= 4000),
  published_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  UNIQUE (organization_id, client_id, month),
  FOREIGN KEY (organization_id, client_id) REFERENCES marketing_clients (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS marketing_reports_month_idx ON marketing_reports (organization_id, month DESC);

ALTER TABLE marketing_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE marketing_reports FORCE ROW LEVEL SECURITY;
DO $rls$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'marketing_reports' AND policyname = 'marketing_reports_tenant_policy') THEN
    CREATE POLICY marketing_reports_tenant_policy ON marketing_reports FOR ALL
      USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id());
  END IF;
END
$rls$;

REVOKE ALL ON marketing_reports FROM PUBLIC;
DO $access$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('REVOKE ALL ON marketing_reports FROM %I', role_name);
    END IF;
  END LOOP;
  FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON marketing_reports TO %I', role_name);
    END IF;
  END LOOP;
END
$access$;

COMMIT;
