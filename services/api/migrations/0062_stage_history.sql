BEGIN;
-- Every stage change of a lead is recorded (by a person, the SDR, the Closer or the inbox), so the results panel,
-- the Closer's forecast and the win/loss report count real sales. Until now only tests wrote these events.
ALTER TABLE pipeline_stage_events ALTER COLUMN actor_user_id DROP NOT NULL;

CREATE OR REPLACE FUNCTION kiara.log_pipeline_stage() RETURNS trigger LANGUAGE plpgsql AS $fn$
DECLARE actor uuid;
BEGIN
  IF TG_OP = 'UPDATE' AND NEW.stage IS NOT DISTINCT FROM OLD.stage THEN
    RETURN NEW;
  END IF;
  BEGIN
    actor := (SELECT u.id FROM users u WHERE u.id = nullif(current_setting('app.user_id', true), '')::uuid);
  EXCEPTION WHEN others THEN
    actor := NULL;
  END;
  INSERT INTO pipeline_stage_events(organization_id, pipeline_entry_id, from_stage, to_stage, actor_user_id)
  VALUES (NEW.organization_id, NEW.id, CASE WHEN TG_OP = 'UPDATE' THEN OLD.stage END, NEW.stage, actor);
  RETURN NEW;
END
$fn$;

DROP TRIGGER IF EXISTS pipeline_stage_history ON pipeline_entries;
CREATE TRIGGER pipeline_stage_history AFTER INSERT OR UPDATE OF stage ON pipeline_entries
  FOR EACH ROW EXECUTE FUNCTION kiara.log_pipeline_stage();

-- History so far: one event per lead at its current stage, dated when it last changed.
INSERT INTO pipeline_stage_events(organization_id, pipeline_entry_id, from_stage, to_stage, actor_user_id, created_at)
SELECT p.organization_id, p.id, NULL, p.stage, NULL, p.updated_at FROM pipeline_entries p
WHERE NOT EXISTS (SELECT 1 FROM pipeline_stage_events e WHERE e.organization_id = p.organization_id AND e.pipeline_entry_id = p.id);
COMMIT;
