"""Domain events and notifications (ARCHITECTURE §4.2, PRD §5.7, DATA_MODEL §4, §14.1).

core.outbox_events: modules write events in their own transaction; a worker claims them with
core.claim_events() (the one cross-tenant read) and handles each inside its tenant.
notifications: the bell's rows, each person's choices per event and channel, the workspace's
defaults for people who haven't chosen, and whether a person wants a daily email instead.

Revision ID: 0023
Revises: 0022
"""

from alembic import op

from migrations.rls import tenant_table

revision = "0023"
down_revision = "0022"

TYPES = ("'run_finished', 'import_finished', 'mention', 'candidate_moved', 'sla_breached',"
         " 'quota_80', 'quota_100', 'new_applicant', 'candidate_clash'")


def upgrade() -> None:
    op.execute(f"""
    -- Ids and codes only in payloads, never names or contacts.
    CREATE TABLE core.outbox_events (
      id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      type text NOT NULL,
      payload jsonb NOT NULL DEFAULT '{{}}',
      attempts smallint NOT NULL DEFAULT 0,
      created_at timestamptz NOT NULL DEFAULT now(),
      dispatched_at timestamptz
    );
    CREATE INDEX ON core.outbox_events (created_at) WHERE dispatched_at IS NULL;
    {tenant_table("core.outbox_events", "INSERT")}
    GRANT USAGE ON SEQUENCE core.outbox_events_id_seq TO app;

    -- The worker takes up to n waiting events (any tenant) and marks them taken. An event
    -- that fails goes back with core.release_event; after 5 tries it stays taken (dropped).
    CREATE FUNCTION core.claim_events(n int)
      RETURNS TABLE (id bigint, tenant_id uuid, type text, payload jsonb)
    LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, core AS $$
      UPDATE core.outbox_events o SET dispatched_at = now(), attempts = o.attempts + 1
      WHERE o.id IN (SELECT e.id FROM core.outbox_events e WHERE e.dispatched_at IS NULL
                     ORDER BY e.id LIMIT n FOR UPDATE SKIP LOCKED)
      RETURNING o.id, o.tenant_id, o.type, o.payload
    $$;
    CREATE FUNCTION core.release_event(p_id bigint) RETURNS void
    LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, core AS $$
      UPDATE core.outbox_events SET dispatched_at = NULL WHERE id = p_id AND attempts < 5
    $$;
    CREATE FUNCTION core.prune_events() RETURNS void
    LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, core AS $$
      DELETE FROM core.outbox_events WHERE dispatched_at < now() - interval '7 days'
    $$;
    REVOKE ALL ON FUNCTION core.claim_events(int), core.release_event(bigint),
      core.prune_events() FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION core.claim_events(int), core.release_event(bigint),
      core.prune_events() TO app;

    CREATE SCHEMA IF NOT EXISTS notifications;
    GRANT USAGE ON SCHEMA notifications TO app;

    CREATE TABLE notifications.notifications (
      id uuid PRIMARY KEY,
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      user_id uuid NOT NULL,
      type text NOT NULL CHECK (type IN ({TYPES})),
      payload jsonb NOT NULL DEFAULT '{{}}',  -- ids only; names are looked up when shown
      in_app boolean NOT NULL DEFAULT true,  -- false: email only, not in the bell
      email text NOT NULL DEFAULT 'none' CHECK (email IN ('none', 'pending', 'sent')),
      read_at timestamptz,
      created_at timestamptz NOT NULL DEFAULT now(),
      FOREIGN KEY (tenant_id, user_id) REFERENCES identity.memberships (tenant_id, user_id)
    );
    CREATE INDEX ON notifications.notifications (tenant_id, user_id, created_at DESC);
    CREATE INDEX ON notifications.notifications (tenant_id, user_id)
      WHERE read_at IS NULL AND in_app;
    CREATE INDEX ON notifications.notifications (tenant_id) WHERE email = 'pending';
    {tenant_table("notifications.notifications")}

    CREATE TABLE notifications.preferences (
      tenant_id uuid NOT NULL,
      user_id uuid NOT NULL,
      type text NOT NULL CHECK (type IN ({TYPES})),
      in_app boolean NOT NULL,
      email boolean NOT NULL,
      PRIMARY KEY (tenant_id, user_id, type),
      FOREIGN KEY (tenant_id, user_id) REFERENCES identity.memberships (tenant_id, user_id)
    );
    {tenant_table("notifications.preferences")}

    CREATE TABLE notifications.tenant_defaults (
      tenant_id uuid NOT NULL REFERENCES identity.tenants,
      type text NOT NULL CHECK (type IN ({TYPES})),
      in_app boolean NOT NULL,
      email boolean NOT NULL,
      PRIMARY KEY (tenant_id, type)
    );
    {tenant_table("notifications.tenant_defaults")}

    CREATE TABLE notifications.user_settings (
      tenant_id uuid NOT NULL,
      user_id uuid NOT NULL,
      email_digest boolean NOT NULL DEFAULT false,  -- one email a day instead of each one
      PRIMARY KEY (tenant_id, user_id),
      FOREIGN KEY (tenant_id, user_id) REFERENCES identity.memberships (tenant_id, user_id)
    );
    {tenant_table("notifications.user_settings")}
    """)


def downgrade() -> None:
    op.execute("""
    DROP SCHEMA notifications CASCADE;
    DROP FUNCTION core.claim_events(int);
    DROP FUNCTION core.release_event(bigint);
    DROP FUNCTION core.prune_events();
    DROP TABLE core.outbox_events;
    """)
