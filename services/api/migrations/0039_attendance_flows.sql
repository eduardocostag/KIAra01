BEGIN;
-- Kiara Atendimento: visual WhatsApp service flows (menus, data collection, AI answers, transfer to a queue).
-- kiara_api/attendance.py and attendance_engine.py. Flows, per-conversation state and settings are tenant data (RLS);
-- attendance_watch is the worker's cross-tenant index of workspaces with an active flow (like automation_triggers).

CREATE TABLE IF NOT EXISTS attendance_flows (
  organization_id uuid NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  name text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
  definition jsonb NOT NULL CHECK (jsonb_typeof(definition) = 'object' AND pg_column_size(definition) <= 262144),
  enabled boolean NOT NULL DEFAULT false,
  enabled_at timestamptz,
  version integer NOT NULL DEFAULT 1 CHECK (version > 0),
  created_by uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, id)
);
CREATE INDEX IF NOT EXISTS attendance_flows_updated_idx ON attendance_flows (organization_id, updated_at DESC);

-- Where each WhatsApp conversation is inside a flow. lease_until keeps the webhook and the worker from
-- answering the same message twice; handled_at is the newest customer message already answered.
CREATE TABLE IF NOT EXISTS attendance_sessions (
  organization_id uuid NOT NULL,
  thread_id uuid NOT NULL,
  flow_id uuid,
  status text NOT NULL DEFAULT 'idle' CHECK (status IN ('idle', 'waiting', 'done', 'handoff')),
  state jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(state) = 'object' AND pg_column_size(state) <= 65536),
  queue text CHECK (queue IS NULL OR length(queue) <= 80),
  timeout_at timestamptz,
  handled_at timestamptz,
  lease_until timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (organization_id, thread_id),
  FOREIGN KEY (organization_id, thread_id) REFERENCES conversation_threads (organization_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS attendance_sessions_timeout_idx ON attendance_sessions (organization_id, timeout_at)
  WHERE status = 'waiting' AND timeout_at IS NOT NULL;
CREATE INDEX IF NOT EXISTS attendance_sessions_recent_idx ON attendance_sessions (organization_id, updated_at DESC);

-- Queues (N1, N2, Financeiro...), service hours and the out-of-hours message, one object per workspace.
CREATE TABLE IF NOT EXISTS attendance_settings (
  organization_id uuid NOT NULL PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  config jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(config) = 'object' AND pg_column_size(config) <= 65536),
  updated_at timestamptz NOT NULL DEFAULT now()
);

DO $rls$
DECLARE table_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['attendance_flows', 'attendance_sessions', 'attendance_settings'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = table_name AND policyname = table_name || '_tenant_policy') THEN
      EXECUTE format('CREATE POLICY %I ON %I FOR ALL USING (organization_id = kiara.current_organization_id()) WITH CHECK (organization_id = kiara.current_organization_id())', table_name || '_tenant_policy', table_name);
    END IF;
  END LOOP;
END
$rls$;

CREATE TABLE IF NOT EXISTS attendance_watch (
  organization_id uuid NOT NULL PRIMARY KEY REFERENCES organizations(id) ON DELETE CASCADE,
  enabled boolean NOT NULL DEFAULT false,
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE attendance_watch ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON attendance_flows, attendance_sessions, attendance_settings, attendance_watch FROM PUBLIC;
DO $browser$
DECLARE browser_role text;
BEGIN
  FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = browser_role) THEN
      EXECUTE format('REVOKE ALL ON attendance_flows, attendance_sessions, attendance_settings, attendance_watch FROM %I', browser_role);
    END IF;
  END LOOP;
END
$browser$;

DO $worker_access$
DECLARE worker_role text;
BEGIN
  FOREACH worker_role IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = worker_role) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON attendance_flows, attendance_sessions, attendance_settings, attendance_watch TO %I', worker_role);
      IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'attendance_watch' AND policyname = 'attendance_watch_' || worker_role) THEN
        EXECUTE format('CREATE POLICY %I ON attendance_watch FOR ALL TO %I USING (true) WITH CHECK (true)', 'attendance_watch_' || worker_role, worker_role);
      END IF;
    END IF;
  END LOOP;
END
$worker_access$;

COMMIT;
