# Smart Source

*(temporary product name)*

A multi-tenant AI sourcing agent with a light ATS. A recruiter describes a role; the system searches the company's own Talent Bank first, then free external sources, and returns ranked candidates with the reasons for each match. It also runs jobs, events, configurable recruitment processes and dashboards.

## Documents

Read them in order. When code and a document disagree, the document wins until someone decides otherwise.

| # | Document | Decides |
|---|---|---|
| 1 | [PRD](docs/PRD.md) | What to build: features, goals, scope |
| 2 | [Architecture](docs/ARCHITECTURE.md) | How it is built: stack, modules, tenant isolation, hosting |
| 3 | [Data model](docs/DATA_MODEL.md) | Tables, columns, indexes, row-level security, personal data map |
| 4 | [Sourcing and AI spec](docs/SOURCING_AI_SPEC.md) | Sourcing pipeline, scoring, LLM tasks, cost caps, evaluation gates |
| 5 | [Design system](docs/DESIGN_SYSTEM.md) | Colour, type, spacing, motion, components, charts |

[CLAUDE.md](CLAUDE.md) holds the working rules and commands for building it.

## Run it locally

Needs Docker, [uv](https://docs.astral.sh/uv/) and pnpm.

```bash
docker compose -f infra/docker-compose.yml up -d     # Postgres 16 + pgvector, Redis
uv run --directory apps/api alembic upgrade head     # create the database schema
uv run --directory apps/api python -m app.seed      # demo workspace; open the invite at http://localhost:8025
uv run --directory apps/api python -m app.modules.taxonomy.load_places  # cities for location pickers (GeoNames, ~35k rows)
uv run --directory apps/api python -m app.modules.taxonomy.load_onet    # job titles + software tools (O*NET 31.1; downloads itself; run after load_esco)
uv run --directory apps/api python -m app.modules.taxonomy.load_esco <folder>  # skills + occupations from unzipped ESCO CSVs (en, ar, fr, de, es; ESCO emails the download link)
uv run --directory apps/api uvicorn app.main:app --reload
pnpm install
pnpm --filter web dev
```

Checks:

```bash
uv run --directory apps/api pytest -q
uv run --directory apps/api ruff check . && uv run --directory apps/api mypy
pnpm --filter web lint && pnpm --filter web typecheck && pnpm --filter web build
pnpm --filter api-client generate
```

## Layout

```
apps/api/     Python API and workers (FastAPI, SQLAlchemy, Alembic)
apps/web/     Next.js web app
docs/         Design documents (reading order in the table above)
infra/        Docker Compose and database setup
```
