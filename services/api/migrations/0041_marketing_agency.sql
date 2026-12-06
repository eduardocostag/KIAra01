BEGIN;
-- KIARA Marketing: the module for marketing agencies. The agency's client portfolio (fee, status, renewal, what it
-- manages for each client) and the deliveries it owes each client (posts, campaigns, reports) with due date and
-- approval status. kiara_api/marketing.py. Tenant data: RLS forced, no browser access.

CREATE TABLE IF NOT EXISTS marketing_clients (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
  segment text NOT NULL DEFAULT '' CHECK (length(segment) <= 80),
  contact_name text NOT NULL DEFAULT '' CHECK (length(contact_name) <= 120),
  contact_phone text NOT NULL DEFAULT '' CHECK (length(contact_phone) <= 40),
  contact_email text NOT NULL DEFAULT '' CHECK (length(contact_email) <= 200),
  monthly_fee_cents bigint NOT NULL DEFAULT 0 CHECK (monthly_fee_cents BETWEEN 0 AND 100000000000),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('onboarding', 'active', 'at_risk', 'paused', 'churned')),
  services text[] NOT NULL DEFAULT '{}' CHECK (cardinality(services) <= 20),
  renewal_date date,
  goals text NOT NULL DEFAULT '' CHECK (length(goals) <= 2000),
  notes text NOT NULL DEFAULT '' CHECK (length(notes) <= 4000),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id)
);
CREATE INDEX IF NOT EXISTS marketing_clients_name_idx ON marketing_clients (organization_id, lower(name));

CREATE TABLE IF NOT EXISTS marketing_deliverables (
  organization_id uuid NOT NULL,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  client_id uuid NOT NULL,
  title text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 200),
  kind text NOT NULL DEFAULT 'post' CHECK (kind IN ('post', 'reels', 'stories', 'campaign', 'ads', 'blog', 'email', 'report', 'other')),
  channel text NOT NULL DEFAULT '' CHECK (length(channel) <= 40),
  due_date date,
  status text NOT NULL DEFAULT 'todo' CHECK (status IN ('todo', 'production', 'review', 'approved', 'published')),
  owner text NOT NULL DEFAULT '' CHECK (length(owner) <= 80),
  notes text NOT NULL DEFAULT '' CHECK (length(notes) <= 4000),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id),
  FOREIGN KEY (organization_id, client_id) REFERENCES marketing_clients (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS marketing_deliverables_due_idx ON marketing_deliverables (organization_id, due_date);
CREATE INDEX IF NOT EXISTS marketing_deliverables_client_idx ON marketing_deliverables (organization_id, client_id);

DO $rls$
DECLARE table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['marketing_clients', 'marketing_deliverables'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = table_name AND policyname = table_name || '_tenant_policy') THEN
      EXECUTE format('CREATE POLICY %I ON %I FOR ALL USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id())', table_name || '_tenant_policy', table_name);
    END IF;
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', table_name);
  END LOOP;
END
$rls$;

DO $access$
DECLARE table_name text; role_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['marketing_clients', 'marketing_deliverables'] LOOP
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
