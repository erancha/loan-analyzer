-- Removes what metrics/schema.sql creates: the views with their two schemas, and the dashboards'
-- two roles. The loan simulator's own tables are not touched.

BEGIN;

DROP SCHEMA IF EXISTS metrics_public CASCADE;
DROP SCHEMA IF EXISTS metrics CASCADE;

DO $$
DECLARE
  role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['metrics_reader', 'metrics_guest'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = role_name) THEN
      EXECUTE format('DROP OWNED BY %I', role_name);
      EXECUTE format('DROP ROLE %I', role_name);
    END IF;
  END LOOP;
END
$$;

COMMIT;
