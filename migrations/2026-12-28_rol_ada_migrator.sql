-- =============================================================================
-- Rol «ada_migrator»: usuario propio para que el agente aplique migraciones y
-- haga respaldos de lectura, sin usar la contraseña principal (postgres).
--
-- Cómo usarlo
--   1. Cambiá CAMBIAR_POR_UNA_CLAVE_LARGA por una clave larga (20+ caracteres,
--      sin comillas simples). NO la guardes en este archivo ni la pegues en el chat.
--   2. Pegá todo en Supabase > SQL Editor y ejecutalo (corre como postgres).
--   3. Guardá la cadena de conexión en %APPDATA%\ADA_Nova\migrator.env (ver abajo).
--
-- Qué permite
--   * Conectarse y CREAR tablas nuevas en el esquema public (quedan a su nombre).
--   * LEER todas las tablas de public (para respaldos antes de cada cambio).
--   * Las tablas que cree quedan legibles para la app (anon / authenticated /
--     service_role) por los privilegios por defecto de abajo.
-- Qué NO permite
--   * Modificar ni borrar tablas existentes (no es dueño de ellas).
--   * Escribir en tablas existentes, crear roles, ni tocar auth/storage.
--
-- Revocar cuando quieras:
--   REASSIGN OWNED BY ada_migrator TO postgres; DROP OWNED BY ada_migrator; DROP ROLE ada_migrator;
-- Cambiar la clave:
--   ALTER ROLE ada_migrator PASSWORD 'otra_clave_larga';
-- =============================================================================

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

-- Respaldos: solo lectura de lo existente.
GRANT SELECT ON ALL TABLES IN SCHEMA public TO ada_migrator;

-- Lo que cree ada_migrator debe poder leerlo la app por la API REST (PostgREST).
ALTER DEFAULT PRIVILEGES FOR ROLE ada_migrator IN SCHEMA public
  GRANT SELECT ON TABLES TO anon, authenticated, service_role;

-- Verificación (debe devolver una fila con rolcanlogin = true, rolsuper = false):
SELECT rolname, rolcanlogin, rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'ada_migrator';

-- =============================================================================
-- Cadena de conexión (NO va en el repositorio)
--   Supabase > Connect > «Session pooler» (puerto 5432). Copiá la URI y cambiá:
--     usuario  postgres.<ref>        ->  ada_migrator.<ref>
--     clave    [YOUR-PASSWORD]       ->  la clave que pusiste arriba
--   Creá el archivo %APPDATA%\ADA_Nova\migrator.env con UNA línea:
--     ADA_MIGRATOR_URL=postgresql://ada_migrator.<ref>:<clave>@<host-pooler>:5432/postgres?sslmode=require
-- =============================================================================
