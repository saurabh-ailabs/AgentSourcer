"""people: readable member numbers, location and timezone; taxonomy.places

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- Cities from GeoNames (CC BY 4.0). Global reference data: no tenant_id, no RLS;
    -- only migrations and the loader (app.modules.taxonomy.load_places) write it.
    CREATE SCHEMA taxonomy;
    GRANT USAGE ON SCHEMA taxonomy TO app;
    CREATE TABLE taxonomy.places (
      geonames_id int PRIMARY KEY,
      name text NOT NULL,
      ascii_name text NOT NULL,
      alt_names text[] NOT NULL DEFAULT '{}',
      country_code char(2) NOT NULL,
      admin1 text,
      lat double precision NOT NULL,
      lon double precision NOT NULL,
      population int NOT NULL DEFAULT 0,
      timezone text NOT NULL,
      -- '|name|ascii name|alt names|' lower-cased, so "Bangalore" finds Bengaluru
      search_names text NOT NULL
    );
    CREATE INDEX places_ascii_name_trgm ON taxonomy.places USING gin (ascii_name gin_trgm_ops);
    CREATE INDEX places_search_names_trgm ON taxonomy.places
      USING gin (search_names gin_trgm_ops);
    GRANT SELECT ON taxonomy.places TO app;

    -- Short per-workspace number shown as U-0001; the UUID stays the key.
    ALTER TABLE identity.memberships
      ADD COLUMN number int,
      ADD COLUMN place_id int REFERENCES taxonomy.places,
      ADD COLUMN timezone text;
    -- Backfill across all tenants: lift FORCE for the owner only while this runs.
    ALTER TABLE identity.memberships NO FORCE ROW LEVEL SECURITY;
    UPDATE identity.memberships m SET number = n.rn FROM (
      SELECT id, row_number() OVER (PARTITION BY tenant_id ORDER BY id) AS rn
      FROM identity.memberships) n WHERE n.id = m.id;
    ALTER TABLE identity.memberships FORCE ROW LEVEL SECURITY;
    ALTER TABLE identity.memberships
      ALTER COLUMN number SET NOT NULL,
      ADD CONSTRAINT memberships_tenant_number_key UNIQUE (tenant_id, number);
    """)


def downgrade() -> None:
    op.execute("""
    ALTER TABLE identity.memberships
      DROP COLUMN timezone, DROP COLUMN place_id, DROP COLUMN number;
    DROP SCHEMA taxonomy CASCADE;
    """)
