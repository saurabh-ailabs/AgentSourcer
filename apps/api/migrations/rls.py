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
