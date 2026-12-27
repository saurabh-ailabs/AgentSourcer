-- Runs once when the local database is first created (ARCHITECTURE §5.1, DATA_MODEL §2.4).
-- `owner` (the container superuser) runs migrations; the app connects as `app`, which is subject to RLS.
CREATE ROLE app LOGIN PASSWORD 'app' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
CREATE ROLE shared_writer LOGIN PASSWORD 'shared_writer' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE app_test OWNER owner;

\connect app
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS citext;

\connect app_test
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS citext;
