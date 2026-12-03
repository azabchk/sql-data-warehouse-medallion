-- Least-privilege roles for the real-data database (local demo of the
-- production pattern): loader writes bronze, transformer owns
-- silver/gold/quarantine/audit, analyst reads gold only.
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'loader') THEN
        CREATE ROLE loader NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'transformer') THEN
        CREATE ROLE transformer NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'analyst') THEN
        CREATE ROLE analyst NOLOGIN;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA bronze TO loader, transformer;
GRANT INSERT, SELECT ON bronze.invoice_lines TO loader;
GRANT SELECT ON bronze.invoice_lines TO transformer;
GRANT USAGE ON SCHEMA silver, gold, quarantine, audit TO transformer;
GRANT ALL ON ALL TABLES IN SCHEMA silver, quarantine, audit TO transformer;
GRANT SELECT ON ALL TABLES IN SCHEMA gold TO transformer;
GRANT USAGE ON SCHEMA gold TO analyst;
GRANT SELECT ON ALL TABLES IN SCHEMA gold TO analyst;
