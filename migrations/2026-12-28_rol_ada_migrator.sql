DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ada_migrator') THEN
    CREATE ROLE ada_migrator LOGIN PASSWORD 'CAMBIAR_POR_UNA_CLAVE_LARGA'
      NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
  END IF;
END
$$;

ALTER ROLE ada_migrator SET statement_timeout = '120s';
GRANT CONNECT ON DATABASE postgres TO ada_migrator;
GRANT USAGE, CREATE ON SCHEMA public TO ada_migrator;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO ada_migrator;
GRANT ada_migrator TO postgres;
ALTER DEFAULT PRIVILEGES FOR ROLE ada_migrator IN SCHEMA public
  GRANT SELECT ON TABLES TO anon, authenticated, service_role;

SELECT rolname, rolcanlogin, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'ada_migrator';
