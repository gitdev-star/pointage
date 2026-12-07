-- Per-service roles for prod (generated from test 212)
-- Run as postgres: psql -d postgres -v ON_ERROR_STOP=1 -v hr_pw=... -f svc_grants.sql
-- Re-runnable: roles are created only if missing, GRANTs are idempotent.
\set ON_ERROR_STOP on

SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', r, p)
FROM (VALUES
  ('svc_hr',        :'hr_pw'),
  ('svc_auth',      :'auth_pw'),
  ('svc_collector', :'collector_pw'),
  ('svc_sync',      :'sync_pw'),
  ('svc_reports',   :'reports_pw'),
  ('svc_assistant', :'assistant_pw'),
  ('svc_analytics', :'analytics_pw')
) AS t(r, p)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = t.r)
\gexec

GRANT CONNECT ON DATABASE attendance
  TO svc_hr, svc_auth, svc_collector, svc_sync, svc_reports, svc_assistant, svc_analytics;
GRANT CONNECT ON DATABASE hr_db TO svc_hr;
-- REVOKE CONNECT ... FROM PUBLIC is left out on purpose (hardening step, later).

\c hr_db
GRANT USAGE ON SCHEMA public TO svc_hr;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO svc_hr;
GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO svc_hr;
ALTER DEFAULT PRIVILEGES FOR ROLE "user" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO svc_hr;
ALTER DEFAULT PRIVILEGES FOR ROLE "user" IN SCHEMA public
  GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO svc_hr;
-- salary column for the assistant (delete this line to keep prod narrower)
-- (disabled) prod foreign table has no salaire column
-- GRANT SELECT (salaire) ON public.classification TO hr_fdw_ro;

\c attendance
GRANT USAGE ON SCHEMA public
  TO svc_hr, svc_auth, svc_collector, svc_sync, svc_reports, svc_assistant, svc_analytics;
-- table grants, taken from 212
GRANT SELECT ON public.attendance TO svc_analytics;
GRANT SELECT ON public.classification_group TO svc_analytics;
GRANT SELECT ON public.device_sync_state TO svc_analytics;
GRANT SELECT ON public.devices_clocker TO svc_analytics;
GRANT SELECT ON public.devices_clocker_group TO svc_analytics;
GRANT SELECT, INSERT, UPDATE ON public.insights TO svc_analytics;
GRANT SELECT ON public.v_anomalies TO svc_analytics;
GRANT SELECT ON public.v_daily TO svc_analytics;
GRANT SELECT ON public.v_daily_class TO svc_analytics;
GRANT SELECT ON public.v_daily_employee TO svc_analytics;
GRANT SELECT ON public.v_daily_site TO svc_analytics;
GRANT SELECT ON public.v_daily_summary TO svc_analytics;
GRANT SELECT ON public.v_device_daily TO svc_analytics;
GRANT SELECT ON public.v_employees TO svc_analytics;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.ai_audit TO svc_assistant;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.ai_conversation TO svc_assistant;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.ai_message TO svc_assistant;
GRANT SELECT ON public.attendance TO svc_assistant;
GRANT SELECT ON public.classification_group TO svc_assistant;
GRANT SELECT ON public.device_sync_state TO svc_assistant;
GRANT SELECT ON public.devices_clocker TO svc_assistant;
GRANT SELECT ON public.devices_clocker_group TO svc_assistant;
GRANT SELECT ON public.insights TO svc_assistant;
GRANT SELECT ON public.v_anomalies TO svc_assistant;
GRANT SELECT ON public.v_daily TO svc_assistant;
GRANT SELECT ON public.v_daily_class TO svc_assistant;
GRANT SELECT ON public.v_daily_employee TO svc_assistant;
GRANT SELECT ON public.v_daily_site TO svc_assistant;
GRANT SELECT ON public.v_daily_summary TO svc_assistant;
GRANT SELECT ON public.v_device_daily TO svc_assistant;
GRANT SELECT ON public.v_employees TO svc_assistant;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.accounts_user TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.accounts_user_groups TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.accounts_user_user_permissions TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.auth_group TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.auth_group_permissions TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.auth_permission TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.devices_clocker TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.devices_clocker_group TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.django_admin_log TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.django_content_type TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.django_session TO svc_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.attendance TO svc_collector;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.device_sync_state TO svc_collector;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.devices_clocker TO svc_collector;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.devices_clocker_group TO svc_collector;
GRANT SELECT ON public.attendance TO svc_hr;
GRANT SELECT ON public.classification_group TO svc_hr;
GRANT SELECT ON public.device_sync_state TO svc_hr;
GRANT SELECT ON public.devices_clocker TO svc_hr;
GRANT SELECT ON public.devices_clocker_group TO svc_hr;
GRANT SELECT ON public.v_anomalies TO svc_hr;
GRANT SELECT ON public.v_daily TO svc_hr;
GRANT SELECT ON public.v_daily_class TO svc_hr;
GRANT SELECT ON public.v_daily_employee TO svc_hr;
GRANT SELECT ON public.v_daily_site TO svc_hr;
GRANT SELECT ON public.v_daily_summary TO svc_hr;
GRANT SELECT ON public.v_device_daily TO svc_hr;
GRANT SELECT ON public.v_employees TO svc_hr;
GRANT SELECT ON public.attendance TO svc_reports;
GRANT SELECT ON public.classification_group TO svc_reports;
GRANT SELECT ON public.device_sync_state TO svc_reports;
GRANT SELECT ON public.devices_clocker TO svc_reports;
GRANT SELECT ON public.devices_clocker_group TO svc_reports;
GRANT SELECT ON public.v_anomalies TO svc_reports;
GRANT SELECT ON public.v_daily TO svc_reports;
GRANT SELECT ON public.v_daily_class TO svc_reports;
GRANT SELECT ON public.v_daily_employee TO svc_reports;
GRANT SELECT ON public.v_daily_site TO svc_reports;
GRANT SELECT ON public.v_daily_summary TO svc_reports;
GRANT SELECT ON public.v_device_daily TO svc_reports;
GRANT SELECT ON public.v_employees TO svc_reports;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.attendance TO svc_sync;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.device_sync_state TO svc_sync;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.devices_clocker TO svc_sync;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.devices_clocker_group TO svc_sync;
-- sequence grants (only for tables the role can insert into)
GRANT USAGE ON SEQUENCE public.insights_id_seq TO svc_analytics;
GRANT USAGE ON SEQUENCE public.ai_audit_id_seq TO svc_assistant;
GRANT USAGE ON SEQUENCE public.ai_conversation_id_seq TO svc_assistant;
GRANT USAGE ON SEQUENCE public.ai_message_id_seq TO svc_assistant;
GRANT USAGE ON SEQUENCE public.accounts_user_groups_id_seq TO svc_auth;
GRANT USAGE ON SEQUENCE public.accounts_user_id_seq TO svc_auth;
GRANT USAGE ON SEQUENCE public.accounts_user_user_permissions_id_seq TO svc_auth;
GRANT USAGE ON SEQUENCE public.auth_group_id_seq TO svc_auth;
GRANT USAGE ON SEQUENCE public.auth_group_permissions_id_seq TO svc_auth;
GRANT USAGE ON SEQUENCE public.auth_permission_id_seq TO svc_auth;
GRANT USAGE ON SEQUENCE public.devices_clocker_group_id_seq TO svc_auth;
GRANT USAGE ON SEQUENCE public.devices_clocker_id_seq TO svc_auth;
GRANT USAGE ON SEQUENCE public.django_admin_log_id_seq TO svc_auth;
GRANT USAGE ON SEQUENCE public.django_content_type_id_seq TO svc_auth;
GRANT USAGE ON SEQUENCE public.attendance_id_seq TO svc_collector;
GRANT USAGE ON SEQUENCE public.devices_clocker_group_id_seq TO svc_collector;
GRANT USAGE ON SEQUENCE public.devices_clocker_id_seq TO svc_collector;
GRANT USAGE ON SEQUENCE public.attendance_id_seq TO svc_sync;
GRANT USAGE ON SEQUENCE public.devices_clocker_group_id_seq TO svc_sync;
GRANT USAGE ON SEQUENCE public.devices_clocker_id_seq TO svc_sync;

-- assistant: foreign-table schemas, and mappings copied from the existing "user" mapping
GRANT USAGE ON SCHEMA hr_all, hr_fdw, hr_perm TO svc_assistant;
GRANT SELECT ON ALL TABLES IN SCHEMA hr_all, hr_fdw, hr_perm TO svc_assistant;

SELECT format('CREATE USER MAPPING FOR svc_assistant SERVER %I OPTIONS (user %L, password %L)',
  s.srvname,
  (SELECT substr(o, 6)  FROM unnest(um.umoptions) o WHERE o LIKE 'user=%'),
  (SELECT substr(o, 10) FROM unnest(um.umoptions) o WHERE o LIKE 'password=%'))
FROM pg_user_mappings um JOIN pg_foreign_server s ON s.oid = um.srvid
WHERE um.usename = 'user'
  AND NOT EXISTS (SELECT 1 FROM pg_user_mappings x WHERE x.srvid = um.srvid AND x.usename = 'svc_assistant')
\gexec
