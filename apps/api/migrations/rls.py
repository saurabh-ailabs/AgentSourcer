"""SQL helpers for tenant tables. Every tenant table goes through `tenant_table` (CLAUDE.md)."""


def tenant_table(table: str, grants: str = "SELECT, INSERT, UPDATE, DELETE") -> str:
    """Enable + force RLS, add the tenant policy, and grant the app role."""
    return f"""
    ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
    ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
    CREATE POLICY tenant_isolation ON {table}
      USING (tenant_id = core.current_tenant_id())
      WITH CHECK (tenant_id = core.current_tenant_id());
    GRANT {grants} ON {table} TO app;
    """


def shared_table(table: str) -> str:
    """A table holding shared rows (tenant_id NULL) next to tenant rows (DATA_MODEL §2.2).

    The app reads its own rows and the shared ones but writes only its own; only the
    shared_writer role (ingestion workers) writes shared rows.
    """
    return f"""
    ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
    ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
    CREATE POLICY own_rows ON {table} FOR ALL TO app
      USING (tenant_id = core.current_tenant_id())
      WITH CHECK (tenant_id = core.current_tenant_id());
    CREATE POLICY read_shared ON {table} FOR SELECT TO app USING (tenant_id IS NULL);
    CREATE POLICY shared_rows ON {table} FOR ALL TO shared_writer
      USING (tenant_id IS NULL) WITH CHECK (tenant_id IS NULL);
    GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO app;
    GRANT SELECT, INSERT, UPDATE ON {table} TO shared_writer;
    """
