"""taxonomy: skills and job titles from ESCO and O*NET (DATA_MODEL §13)

Global reference data, not tenant data: no tenant_id or RLS. The app role only reads it;
the loaders (app.modules.taxonomy.load_esco / load_onet) write it as the owner.

Revision ID: 0006
Revises: 0005
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
    -- ESCO skills, plus O*NET software tools ESCO lacks (Kubernetes, React...) as kind 'tool'.
    CREATE TABLE taxonomy.skills (
      id uuid PRIMARY KEY,
      esco_uri text UNIQUE,
      onet_tool text UNIQUE,
      preferred_label text NOT NULL,
      kind text NOT NULL CHECK (kind IN ('skill', 'knowledge', 'tool', 'language')),
      CHECK (esco_uri IS NOT NULL OR onet_tool IS NOT NULL)
    );

    -- Every name a skill goes by, per language: synonym and fuzzy lookup.
    CREATE TABLE taxonomy.skill_labels (
      skill_id uuid NOT NULL REFERENCES taxonomy.skills ON DELETE CASCADE,
      lang char(2) NOT NULL,
      label text NOT NULL,
      is_preferred bool NOT NULL DEFAULT false,
      PRIMARY KEY (skill_id, lang, label)
    );
    CREATE INDEX skill_labels_prefix ON taxonomy.skill_labels (lower(label) text_pattern_ops);
    CREATE INDEX skill_labels_trgm ON taxonomy.skill_labels USING gin (lower(label) gin_trgm_ops);

    CREATE TABLE taxonomy.skill_relations (
      parent_id uuid NOT NULL REFERENCES taxonomy.skills ON DELETE CASCADE,
      child_id uuid NOT NULL REFERENCES taxonomy.skills ON DELETE CASCADE,
      kind text NOT NULL CHECK (kind IN ('broader', 'related')),
      PRIMARY KEY (parent_id, child_id, kind)
    );
    CREATE INDEX ON taxonomy.skill_relations (child_id);

    -- ESCO occupations and O*NET occupations are separate rows; matching goes through labels.
    CREATE TABLE taxonomy.titles (
      id uuid PRIMARY KEY,
      esco_uri text UNIQUE,
      onet_code text UNIQUE,
      preferred_label text NOT NULL,
      seniority_hint text,
      CHECK (esco_uri IS NOT NULL OR onet_code IS NOT NULL)
    );

    CREATE TABLE taxonomy.title_labels (
      title_id uuid NOT NULL REFERENCES taxonomy.titles ON DELETE CASCADE,
      lang char(2) NOT NULL,
      label text NOT NULL,
      is_preferred bool NOT NULL DEFAULT false,
      PRIMARY KEY (title_id, lang, label)
    );
    CREATE INDEX title_labels_prefix ON taxonomy.title_labels (lower(label) text_pattern_ops);
    CREATE INDEX title_labels_trgm ON taxonomy.title_labels USING gin (lower(label) gin_trgm_ops);

    CREATE TABLE taxonomy.taxonomy_versions (
      source text NOT NULL CHECK (source IN ('esco', 'onet', 'geonames')),
      version text NOT NULL,
      loaded_at timestamptz NOT NULL DEFAULT now(),
      PRIMARY KEY (source, version)
    );

    GRANT SELECT ON taxonomy.skills, taxonomy.skill_labels, taxonomy.skill_relations,
      taxonomy.titles, taxonomy.title_labels, taxonomy.taxonomy_versions TO app;
    """)


def downgrade() -> None:
    op.execute("""
    DROP TABLE taxonomy.taxonomy_versions, taxonomy.title_labels, taxonomy.titles,
      taxonomy.skill_relations, taxonomy.skill_labels, taxonomy.skills;
    """)
