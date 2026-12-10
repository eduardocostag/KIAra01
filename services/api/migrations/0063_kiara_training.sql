BEGIN;
-- Kiara's training beyond the notes shipped with the API (kiara_api/training.py, training_admin.py). No workspace data here.
--   kiara_training_notes: training notes from the Obsidian folder "Ensinar a Kiara/Treinamento" (source vault, active) and
--     notes Kiara suggests from why deals are won and lost across companies (source learned: suggested until an
--     administrator approves). Active notes join the shipped ones when Kiara picks what to use in an answer.
--   kiara_training_exams: each run of the exam (a fictional scenario answered with and without training, graded 0-10).

CREATE TABLE IF NOT EXISTS kiara_training_notes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source text NOT NULL CHECK (source IN ('vault', 'learned')),
  path text NOT NULL UNIQUE CHECK (length(path) BETWEEN 1 AND 200 AND path !~ '\.\.'),
  body text NOT NULL CHECK (length(body) BETWEEN 1 AND 6000),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suggested', 'discarded')),
  reason text NOT NULL DEFAULT '' CHECK (length(reason) <= 500),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS kiara_training_exams (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  scenario text NOT NULL CHECK (length(scenario) BETWEEN 1 AND 120),
  with_grade numeric(4, 1),
  without_grade numeric(4, 1),
  with_reply text NOT NULL DEFAULT '' CHECK (length(with_reply) <= 2000),
  without_reply text NOT NULL DEFAULT '' CHECK (length(without_reply) <= 2000),
  missing text NOT NULL DEFAULT '' CHECK (length(missing) <= 500),
  notes integer NOT NULL DEFAULT 0 CHECK (notes >= 0),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS kiara_training_exams_recent_idx ON kiara_training_exams (scenario, created_at DESC);

DO $access$
DECLARE table_name text; role_name text;
BEGIN
  FOREACH table_name IN ARRAY ARRAY['kiara_training_notes', 'kiara_training_exams'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', table_name);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', table_name);
    EXECUTE format('REVOKE ALL ON %I FROM PUBLIC', table_name);
    FOREACH role_name IN ARRAY ARRAY['anon', 'authenticated'] LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
        EXECUTE format('REVOKE ALL ON %I FROM %I', table_name, role_name);
      END IF;
    END LOOP;
    FOREACH role_name IN ARRAY ARRAY['kiara_app', 'kiara_runtime'] LOOP
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO %I', table_name, role_name);
        IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = table_name AND policyname = table_name || '_' || role_name) THEN
          EXECUTE format('CREATE POLICY %I ON %I FOR ALL TO %I USING (true) WITH CHECK (true)', table_name || '_' || role_name, table_name, role_name);
        END IF;
      END IF;
    END LOOP;
  END LOOP;
END
$access$;

COMMIT;
