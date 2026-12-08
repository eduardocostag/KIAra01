BEGIN;
-- Kiara learns from every lead search which search tools pay off and which words find good profiles
-- (kiara_api/search_learning.py). Numbers and market words only: no names, phones, links or workspace ids
-- (workspaces holds one-way hashes, only to count how many different workspaces saw a word).

CREATE TABLE IF NOT EXISTS kiara_tool_stats (
  source text NOT NULL CHECK (length(source) BETWEEN 1 AND 40),
  niche text NOT NULL CHECK (length(niche) BETWEEN 1 AND 80),   -- '*' = every niche together
  tool text NOT NULL CHECK (length(tool) BETWEEN 1 AND 60),
  runs integer NOT NULL DEFAULT 0 CHECK (runs >= 0),
  candidates integer NOT NULL DEFAULT 0 CHECK (candidates >= 0),
  kept integer NOT NULL DEFAULT 0 CHECK (kept >= 0),
  kept_only integer NOT NULL DEFAULT 0 CHECK (kept_only >= 0),
  skipped integer NOT NULL DEFAULT 0 CHECK (skipped >= 0),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (source, niche, tool)
);

CREATE TABLE IF NOT EXISTS kiara_search_terms (
  source text NOT NULL CHECK (source IN ('instagram', 'facebook')),
  niche text NOT NULL CHECK (length(niche) BETWEEN 1 AND 80),
  term text NOT NULL CHECK (term ~ '^[a-z]{5,24}$'),
  profiles integer NOT NULL DEFAULT 0 CHECK (profiles >= 0),
  workspaces text[] NOT NULL DEFAULT '{}' CHECK (cardinality(workspaces) <= 20),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (source, niche, term)
);

ALTER TABLE kiara_tool_stats ENABLE ROW LEVEL SECURITY;
ALTER TABLE kiara_tool_stats FORCE ROW LEVEL SECURITY;
ALTER TABLE kiara_search_terms ENABLE ROW LEVEL SECURITY;
ALTER TABLE kiara_search_terms FORCE ROW LEVEL SECURITY;
REVOKE ALL ON kiara_tool_stats, kiara_search_terms FROM PUBLIC;

DO $browser_access$
DECLARE browser_role text;
BEGIN
  FOREACH browser_role IN ARRAY ARRAY['anon', 'authenticated'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = browser_role) THEN
      EXECUTE format('REVOKE ALL ON kiara_tool_stats, kiara_search_terms FROM %I', browser_role);
    END IF;
  END LOOP;
END
$browser_access$;

DO $server_access$
DECLARE server_role text;
BEGIN
  FOREACH server_role IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = server_role) THEN
      EXECUTE format('GRANT SELECT, INSERT, UPDATE ON kiara_tool_stats, kiara_search_terms TO %I', server_role);
      EXECUTE format('DROP POLICY IF EXISTS %I ON kiara_tool_stats', 'kiara_tool_stats_' || server_role);
      EXECUTE format('CREATE POLICY %I ON kiara_tool_stats FOR ALL TO %I USING (true) WITH CHECK (true)', 'kiara_tool_stats_' || server_role, server_role);
      EXECUTE format('DROP POLICY IF EXISTS %I ON kiara_search_terms', 'kiara_search_terms_' || server_role);
      EXECUTE format('CREATE POLICY %I ON kiara_search_terms FOR ALL TO %I USING (true) WITH CHECK (true)', 'kiara_search_terms_' || server_role, server_role);
    END IF;
  END LOOP;
END
$server_access$;
COMMIT;
