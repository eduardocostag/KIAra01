BEGIN;
-- Kiara Closer (kiara_api/closer.py): after the SDR qualifies, Kiara takes the deal to the decision.
--   deal_sheets: what Kiara knows about each negotiation (need, budget, who decides, deadline, objections, next step).
--   proposals: the proposal sent through a secret link (/proposta/<token>); views tell the seller and the Closer
--   when the lead opened it. proposal_links: cross-tenant index from the token's SHA-256 to the workspace.
CREATE TABLE IF NOT EXISTS deal_sheets (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  pipeline_entry_id uuid NOT NULL,
  sheet jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(sheet) = 'object' AND pg_column_size(sheet) <= 16384),
  analyzed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, pipeline_entry_id),
  FOREIGN KEY (organization_id, pipeline_entry_id) REFERENCES pipeline_entries (organization_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS proposals (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  pipeline_entry_id uuid NOT NULL,
  token text NOT NULL CHECK (token ~ '^[A-Za-z0-9_-]{32,64}$'),
  content jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(content) = 'object' AND pg_column_size(content) <= 32768),
  views integer NOT NULL DEFAULT 0 CHECK (views >= 0),
  first_viewed_at timestamptz,
  last_viewed_at timestamptz,
  sent_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  UNIQUE (organization_id, pipeline_entry_id),
  FOREIGN KEY (organization_id, pipeline_entry_id) REFERENCES pipeline_entries (organization_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS proposal_links (
  token_hash text PRIMARY KEY CHECK (token_hash ~ '^[0-9a-f]{64}$'),
  organization_id uuid NOT NULL,
  proposal_id uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (organization_id, proposal_id) REFERENCES proposals (organization_id, id) ON DELETE CASCADE
);

DO $rls$
DECLARE table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['deal_sheets', 'proposals', 'proposal_links'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = table_name AND policyname = table_name || '_tenant_policy') THEN
      EXECUTE format('CREATE POLICY %I ON %I FOR ALL USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id())', table_name || '_tenant_policy', table_name);
    END IF;
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', table_name);
  END LOOP;
END
$rls$;

-- The API finds the workspace of a token before entering it: read-only, and only for the server roles.
DO $lookup$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name)
       AND NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'proposal_links' AND policyname = 'proposal_links_lookup_' || role_name) THEN
      EXECUTE format('CREATE POLICY %I ON proposal_links FOR SELECT TO %I USING (true)', 'proposal_links_lookup_' || role_name, role_name);
    END IF;
  END LOOP;
END
$lookup$;

DO $access$
DECLARE table_name text; role_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['deal_sheets', 'proposals', 'proposal_links'] LOOP
    FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
        EXECUTE format('REVOKE ALL ON %I FROM %I', table_name, role_name);
      END IF;
    END LOOP;
    FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO %I', table_name, role_name);
      END IF;
    END LOOP;
  END LOOP;
END
$access$;

COMMIT;
