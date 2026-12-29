"""llm.provider_keys: any provider (Anthropic, OpenAI, DeepSeek, an OpenAI-compatible server).

One row per workspace: the provider it chose, its key (optional for a self-hosted server),
the server address (OpenAI-compatible only) and the model (all but Anthropic, whose models
come from the task config). RLS is unchanged from 0010.

Revision ID: 0012
Revises: 0011
"""

from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.execute("""
    ALTER TABLE llm.provider_keys DROP CONSTRAINT provider_keys_provider_check;
    ALTER TABLE llm.provider_keys
      ADD CONSTRAINT provider_keys_provider_check
        CHECK (provider IN ('anthropic', 'openai', 'deepseek', 'openai_compatible')),
      ALTER COLUMN key_encrypted DROP NOT NULL,
      ALTER COLUMN key_id DROP NOT NULL,
      ALTER COLUMN last4 DROP NOT NULL,
      ADD COLUMN base_url text,
      ADD COLUMN model text,
      ADD CONSTRAINT provider_keys_key CHECK (
        provider = 'openai_compatible' OR key_encrypted IS NOT NULL),
      ADD CONSTRAINT provider_keys_base_url CHECK (
        (provider = 'openai_compatible') = (base_url IS NOT NULL)),
      ADD CONSTRAINT provider_keys_model CHECK (provider = 'anthropic' OR model IS NOT NULL);
    CREATE UNIQUE INDEX provider_keys_one_per_tenant ON llm.provider_keys (tenant_id);
    """)


def downgrade() -> None:
    op.execute("""
    DELETE FROM llm.provider_keys WHERE provider <> 'anthropic';
    DROP INDEX llm.provider_keys_one_per_tenant;
    ALTER TABLE llm.provider_keys
      DROP CONSTRAINT provider_keys_key, DROP CONSTRAINT provider_keys_base_url,
      DROP CONSTRAINT provider_keys_model, DROP COLUMN base_url, DROP COLUMN model,
      ALTER COLUMN key_encrypted SET NOT NULL, ALTER COLUMN key_id SET NOT NULL,
      ALTER COLUMN last4 SET NOT NULL,
      DROP CONSTRAINT provider_keys_provider_check,
      ADD CONSTRAINT provider_keys_provider_check CHECK (provider IN ('anthropic'));
    """)
