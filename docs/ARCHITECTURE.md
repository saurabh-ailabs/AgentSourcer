# Smart Source — Architecture & Tech Stack

| Field | Value |
|---|---|
| Status | Draft v0.1, for review |
| Date | 2026-12-26 |
| Source of requirements | [PRD.md](PRD.md). Section references (§) below point to the PRD unless marked "Arch §". |
| Decisions so far | TypeScript (Next.js) web app + Python (FastAPI) backend · low-cost managed hosting, containerised · built by one developer with Claude Code now, a large team later |

---

## 1. Guiding decisions

1. **One backend, many modules (a modular monolith).** One codebase and one deploy are right for a single developer. Strict module boundaries (Arch §4) let a large team later split modules into separate services without rewriting them.
2. **Postgres does as much as possible.** Relational data, tenant isolation, keyword search, vector search and caching all start in Postgres. Fewer services means less cost and less to run. Each one has a planned replacement once it hits a measured limit (Arch §13).
3. **Everything slow runs in the background.** Sourcing, parsing, imports, embeddings and emails run on workers. The API answers fast and streams progress.
4. **Free and open first.** Open-source libraries and free datasets (skills, titles, places) come before paid services, in line with the "free sources only" decision (§9.1).
5. **Portable from day one.** Everything runs in containers, configured through environment variables, with no lock-in to a hosting platform. Moving to AWS or GCP is a redeploy, not a rewrite.

---

## 2. System overview

```
                         Users (phone · iPad · desktop browsers)
                                        │
                              Cloudflare (DNS, CDN, WAF)
                     ┌──────────────────┴───────────────────┐
                     ▼                                      ▼
          ┌──────────────────────┐              ┌──────────────────────┐
          │  Web app (Next.js)   │   HTTPS/JSON │   API (FastAPI)      │
          │  app UI + careers    │─────────────▶│   REST /v1 + SSE     │
          │  pages               │              │   auth, RBAC, RLS    │
          └──────────────────────┘              └──────────┬───────────┘
                                                           │ enqueue tasks / publish progress
                         ┌─────────────────────────────────┼──────────────────────┐
                         ▼                                 ▼                      ▼
              ┌──────────────────┐             ┌──────────────────┐   ┌──────────────────┐
              │ Postgres 16      │             │ Redis (Valkey)   │   │ Object storage   │
              │ + pgvector       │◀───────────▶│ queue · cache ·  │   │ (S3-compatible)  │
              │ + pg_trgm, FTS   │             │ rate limits ·    │   │ resumes, files,  │
              │ RLS per tenant   │             │ pub/sub          │   │ exports          │
              └────────▲─────────┘             └────────┬─────────┘   └────────▲─────────┘
                       │                                │                      │
                       │                     ┌──────────▼───────────┐          │
                       └─────────────────────│ Workers (Celery,     │──────────┘
                                             │ same Python code)    │
                                             │ sourcing · parsing · │
                                             │ imports · embeddings │
                                             │ email · webhooks     │
                                             └──────────┬───────────┘
                                                        │
                  ┌─────────────────────────────────────┼─────────────────────────────┐
                  ▼                                     ▼                             ▼
      External sources (§9)                 LLM & embedding providers      Email / calendar
      GitHub, Stack Exchange, ORCID,        (through the LLM gateway,      (transactional email;
      search API free tiers,                Arch §8)                       recruiters' Gmail and
      job boards (tenant credentials)                                      Outlook accounts)
```

**Running processes at launch:** `web` (Next.js), `api` (FastAPI), `worker` (Celery, 2 queues), `scheduler` (Celery beat). Managed services: Postgres, Redis, object storage.

---

## 3. Tech stack

| Layer | Choice | Why | Rejected alternatives |
|---|---|---|---|
| Web framework | **Next.js (App Router), TypeScript** | Server rendering for fast careers pages and search-engine indexing (§6.7); a mature React ecosystem for a complex, responsive UI. | Plain React SPA (no server rendering for careers pages); Remix (smaller ecosystem). |
| UI components | **Tailwind CSS + shadcn/ui (Radix primitives)** | Accessible (WCAG 2.1 AA, §12) building blocks; easy to make responsive; the code lives in our repo, so there's no lock-in. | MUI (heavy, hard to restyle). |
| Data fetching / forms / tables | TanStack Query · react-hook-form + zod · TanStack Table | Caching and live updates; typed validation; virtualised tables for large candidate lists. | |
| Drag and drop | **dnd-kit** | Supports touch and keyboard, as the Kanban board and process editor need (§12.1). | react-beautiful-dnd (unmaintained). |
| Charts | Recharts | Simple, responsive, enough for the dashboards in §11. | ECharts (heavier). |
| Translation readiness | next-intl | The UI is ready for translation (§13). | |
| Backend language | **Python 3.12** | Best libraries for parsing, OCR, NLP, search and AI. | Node (weaker parsing and ML libraries). |
| API framework | **FastAPI + Pydantic v2** | Fast, typed, generates OpenAPI automatically (used for the TypeScript client and the public API). | Django (heavier ORM and admin we don't need). |
| Database access | SQLAlchemy 2.0 + Alembic migrations | Mature, handles row-level security session settings cleanly. | |
| Background jobs | **Celery + Redis** | Retries, routing, scheduled jobs, chains and groups for the sourcing pipeline; widely known by future team members. | RQ / Dramatiq (fewer workflow features); a Postgres-backed queue (less mature in Python). |
| Database | **Postgres 16 + pgvector + pg_trgm + full-text search** | One store for relational data, tenant isolation (RLS), keyword search, vector search and fuzzy dedupe. | Separate OpenSearch / vector DB at launch (more cost, more to run). |
| Cache, rate limits, pub/sub | **Redis (Valkey-compatible)** | Already needed for Celery; token buckets for source rate limits (§9.4); live progress events. | |
| Object storage | **Cloudflare R2** (S3 API) | No fees for downloading data out; works with any S3 client. | AWS S3 (egress fees). |
| Resume and document parsing | PyMuPDF (PDF), python-docx (DOCX), **Tesseract OCR** (images, incl. Arabic and Hindi scripts), `phonenumbers`, `dateparser` | Free, deterministic first (§8.4). | Paid parsing APIs. |
| Language detection | `lingua` | Accurate on short texts; free. | |
| Excel / CSV | openpyxl (streaming read) + csv | Handles large sheets without loading them fully. | |
| Taxonomies (free data) | **ESCO** (skills and occupations, multilingual), **O\*NET** (US titles and skills), **GeoNames** (cities) | Free, licensed for reuse. ESCO covers the launch languages except Hindi (§8.4); Hindi resumes and JDs match through ESCO's English labels (skills are mostly written in English) and the cached `query.synonym_expand` step. Loaded into Postgres. | Paid taxonomies. |
| LLM access | **LiteLLM Python SDK** behind our own gateway module (Arch §8) | One interface for Claude, OpenAI, Google and open-weight models; reports token usage and cost. | Each provider's SDK called directly (the PRD requires one gateway, §10.1). |
| Auth | Built into the API: Argon2 passwords, magic links, **Authlib** (Google, Microsoft, OIDC), **python3-saml** (SAML) | No per-user auth vendor fees; covers every sign-in method in §5.3. | Auth0 / Clerk (cost per active user grows with tenants). |
| Transactional email | Resend or Amazon SES (chosen at setup) | Cheap, reliable notification emails (§5.7). | |
| Candidate emails and calendars | Recruiters' own **Gmail / Microsoft 365** accounts through their APIs | Better delivery, replies land in their inbox and can be tracked, and calendar booking uses the same connection (§15). | Sending outreach from our domain. |
| Errors and tracing | **Sentry** (errors) + **OpenTelemetry** → Grafana Cloud (free tier to start) | Tracing across API → queue → worker → provider (§13). | |
| Logs | structlog (JSON) | Structured logs with tenant id and request id; no personal data. | |
| Hosting | **Render** (web, API, workers, cron, managed Postgres, managed Redis) + Cloudflare in front + R2 | Low cost and little to maintain; runs Docker images, so it is portable. | AWS from day one (more cost and work now; planned later, Arch §13). |
| Repo and CI | One GitHub repository (monorepo), GitHub Actions | One place for web, API, infra and docs. | |
| Python tooling | uv, ruff, mypy, pytest, import-linter | Fast installs; lint, types, tests; module boundaries checked in CI. | |
| TypeScript tooling | pnpm, ESLint, tsc, Vitest, **Playwright** | Playwright runs the device tests on phone, iPad and desktop screen sizes (§12.1). | |

---

## 4. Code structure and module boundaries

### 4.1 Repository layout
```
<repo root>/
├── apps/
│   ├── web/                      Next.js app (app UI + careers pages + embeddable widget)
│   └── api/                      Python package `app`
│       ├── app/
│       │   ├── core/             config, db session, tenant context, auth deps, errors, events
│       │   ├── modules/
│       │   │   ├── identity/     tenants, users, memberships, roles, teams, BUs, SSO, audit log
│       │   │   ├── workspace/    jobs, events, processes, stages, statuses, pipelines, notes
│       │   │   ├── intake/       manual add, resume upload, Excel import, dedupe, applications
│       │   │   ├── careers/      careers page data, apply form, referrals, job feeds
│       │   │   ├── bank/         profiles, shared index, tenant bank, search, embeddings
│       │   │   ├── sourcing/     briefs, runs, pipeline stages A–G, scoring, feedback
│       │   │   ├── connectors/   one sub-package per source + the connector interface
│       │   │   ├── llm/          gateway, task config, caching, budgets, usage logging
│       │   │   ├── taxonomy/     skills, titles, companies, places, normalisation
│       │   │   ├── analytics/    dashboard queries and rollups
│       │   │   ├── notifications/ in-app, email, preferences
│       │   │   ├── comms/        email templates, outreach sequences, calendar
│       │   │   ├── compliance/   retention, data subject requests, suppression list, fairness checks
│       │   │   └── integrations/ public API keys, webhooks, ATS import/export
│       │   ├── api/              FastAPI routers (thin: validate → call module service)
│       │   └── workers/          Celery app and task registration
│       ├── migrations/           Alembic
│       └── tests/
├── packages/
│   └── api-client/               TypeScript client generated from the API's OpenAPI spec
├── evals/                        AI quality and fairness test sets and runner (§7.6, §7.8)
├── infra/                        Dockerfiles, docker-compose (local), render.yaml
└── docs/                         PRD, architecture, data model, sourcing/AI spec, design system, ADRs
```

### 4.2 Module rules (these make a later split possible)
1. Each module exposes **one public interface** (`modules/<name>/service.py` plus its schemas). Other modules import only that, never its models or internals. **import-linter fails CI** on any violation.
2. **A module owns its tables.** Other modules never query them directly; they call the owning module's service.
3. **Cross-module side effects go through domain events** (for example, `candidate.accepted`, `application.received`). Events are written to an **outbox table** in the same transaction, then dispatched by a worker. Later, the outbox can publish to a real message broker without code changes in the modules.
4. API routers hold no business logic; workers call the same module services as the API.

When the large team arrives, each module (or group of modules) can become its own service with its own team. The first to split will be `sourcing` + `connectors` + `llm`, because they have the heaviest and most different load.

---

## 5. Multi-tenancy and isolation (§5.1)

### 5.1 How isolation is enforced
| Layer | Mechanism |
|---|---|
| Database | Every tenant-owned table has `tenant_id` and **Postgres row-level security (RLS)**. The app connects as a role **without** `BYPASSRLS`. Each request or task opens a transaction and runs `SET LOCAL app.tenant_id = '<id>'`; policies compare against it. |
| Request | The tenant comes from the session only. The API never reads a tenant id from the request body or query. |
| Workers | Every task carries `tenant_id` in its payload. A base task class sets the tenant context and refuses to run without it. |
| Search | Keyword and vector search run in Postgres, so RLS applies to them too. The future OpenSearch adapter (Arch §13) must add a tenant filter in the adapter itself. |
| Files | Object keys start with `tenants/<tenant_id>/`. Downloads use signed URLs that expire in 5 minutes. |
| Cache | Redis keys for tenant data start with `t:<tenant_id>:`. |
| Migrations | Run as a separate owner role. The app role cannot change schema or policies. |

### 5.2 Checks that prove it (run in CI)
- A test lists every table and **fails if any table with `tenant_id` lacks RLS enabled and a policy**.
- A cross-tenant test suite creates two tenants and tries to read and write every API resource of tenant B while signed in as tenant A. Every attempt must return 404.

### 5.3 Shared vs tenant data (§8.2)
| Data | Table group | `tenant_id` | Who can read |
|---|---|---|---|
| Shared public profiles | `bank.profiles`, `bank.profile_*` | none | Sourcing runs of tenants with `shared_bank_access` on (read-only); browsing only by platform admins |
| Tenant candidates | `bank.tenant_candidates` (links to a shared profile when there is one) | yes | That tenant |
| Contact details | `bank.contact_points` | null if the source licence allows sharing, otherwise the fetching tenant | Per licence flag (§9.4) |
| Notes, pipelines, stages, files | `workspace.*`, `intake.*` | yes | That tenant |

Shared tables are read-only to the app role in tenant requests. Only the ingestion workers, running with a separate "shared-writer" role, insert or update them.

### 5.4 Agency mode (§5.3)
A `memberships` table links users to tenants. The session holds one **active tenant**; switching tenant issues a new session. Nothing is ever queried across two tenants in one request.

A platform admin (`identity.platform_admins`) can open any tenant the same way: the session gets that tenant as its active tenant with tenant-admin permissions and a `platform_admin` flag. RLS stays as it is, the UI shows a banner, and every request in that session is audited in the tenant's audit log (PRD §5.1).

---

## 6. Data model overview

The full model goes in the separate data model document. These are the core entity groups and how they relate.

```
identity:   Tenant ─< Membership >─ User      Tenant ─< BU ─< SubBU      Tenant ─< Team >─< User
            Tenant ─< Role (built-in + custom, with permission sets)      Tenant ─< AuditLogEntry

workspace:  Process ─< ProcessVersion ─< Stage ─< Status
            Job >── BU, Team, Owner, ProcessVersion        Event >─< Job
            Job ─< Pipeline (one per candidate per job) ── current Stage + Status
            Pipeline ─< StageMove (who, when, from, to, reason)     Pipeline ─< Note / Scorecard

bank:       Profile (shared) ─< Experience, Education, ProfileSkill, SourceRecord
            TenantCandidate ──> Profile (optional) ;  TenantCandidate ─< Pipeline
            ContactPoint (email/phone, encrypted) ──> Profile or TenantCandidate

sourcing:   Job ─< Brief (versioned, JD hash) ─< SourcingRun ─< RunEvent, Match (score, reasons, evidence)
            Match ── user decision (accept/reject + reason)

careers:    Job ─ JobPosting (public flag, boards) ─< Application ;  ReferralLink

llm:        LlmCall (task, model, tokens, cost, cache hit) ;  LlmCache (key → response)
```

**Pipeline ownership and clashes (§6.8):** `TenantCandidate.owner_id`, plus a query over the candidate's active `Pipeline` rows (stage type not Hired or Rejected).

**Process versioning (§6.3):** jobs point to a `ProcessVersion`. Editing a process creates a new version; moving jobs to it runs as a background task with a preview of its impact.

---

## 7. Sourcing engine (§7)

### 7.1 Run execution
A sourcing run is a **Celery chain** of steps. Each step is idempotent and saves its output, so a run can pause, resume or retry from the last finished step (§7.7).

```
build_brief ─▶ bank_retrieve ─▶ decide_external ─▶ group(search_connector × N) ─▶ normalise_dedupe
     ─▶ prescore ─▶ group(rerank_batch × M) ─▶ fetch_contacts ─▶ [deep_review] ─▶ finalise
```

| Step | Implementation |
|---|---|
| Brief (§7.2) | LLM task `jd.parse`, cached by JD hash. Stored as a versioned `Brief`. |
| Bank retrieval (Stage A) | One SQL query: full-text rank (`ts_rank_cd` on title, skills and summary) + pgvector cosine similarity (HNSW index) + structured filters. Results are merged with **reciprocal rank fusion**. |
| External search (Stage C) | One Celery task per connector, run in parallel. Each checks the Redis rate limit and the tenant's daily share (§9.4). Query results are cached in Redis with a time-to-live. |
| Normalise and dedupe (Stage D) | Taxonomy mapping (ESCO and O*NET, GeoNames) → match on deterministic keys (HMAC of email or phone, profile URL) → `pg_trgm` fuzzy match on name + company + city. |
| Pre-score (Stage E) | Pure Python: hard filters, then a weighted feature score. Weights are stored per job, so feedback can change them (§7.6). |
| Rerank (Stage F) | LLM task `match.rerank`, 10–20 candidates per call, strict JSON. Each claim must quote evidence that exists in the profile; claims without it are dropped (§7.4). |
| Contacts | Public contact details from the sources, saved encrypted (Arch §10.2), hidden until accept (§9.4). |
| Fairness (§7.8) | The summary builder removes protected attributes **before** any text reaches the LLM or the embedder. A unit test checks this on every build. |

**Progress:** each step writes a `RunEvent` row and publishes it on Redis pub/sub. The API streams events to the browser with **Server-Sent Events**, and results appear as they are scored.

### 7.2 Connector interface (§9.2)
```python
class Connector(Protocol):
    key: str                       # "github", "stackexchange", "orcid", "serp_xray", ...
    capabilities: set[Capability]  # SEARCH, ENRICH, CONTACT, POST_JOB
    regions: set[str]
    cost_per_call: Decimal
    rate_limit: RateLimit
    licence: LicenceFlags          # can_store, can_share_across_tenants, retention_days

    async def search(self, brief: Brief, budget: Budget) -> list[RawResult]: ...
    def normalise(self, raw: RawResult) -> CanonicalProfile: ...
```
**Connectors at launch (free, §9.1):** GitHub, Stack Exchange, ORCID, one search API free tier for X-ray queries (chosen in the provider evaluation), and job boards through tenant credentials where the board offers an API.

---

## 8. LLM gateway (§10)

- A single module, `llm`. The only code allowed to call an AI provider; import-linter blocks any other module from importing LiteLLM or a provider SDK.
- **One call shape:** `llm.run(task="match.rerank", input=..., tenant_id=..., run_id=...) -> validated Pydantic object`.
- **Task configuration** lives in a version-controlled YAML file: model, fallback model, max tokens, effort (temperature only for providers that accept it; current Claude models reject it), output schema, prompt version, cache policy, token budget. Changing a model is a config change, not a code change.
- **Order of operations on every call:** check the response cache (Postgres `llm_cache`, key = hash of task + model + input) → check the budget for the run and the tenant → call the provider, with prompt caching where the provider supports it → validate against the schema → one repair retry if invalid → log a usage row → store in the cache.
- **Batch jobs** (bulk resume parsing, re-embedding) use provider batch APIs where available.
- **Embeddings** go through the same gateway. The default is a hosted **multilingual** embedding model (§8.4); the model name and dimension are saved with each vector, so the model can be changed and vectors re-created. Embedding inputs come from the summary builder, which has already removed names and protected attributes.
- **Default models per task** are chosen by running the evaluation set (§7.6) on 2–3 candidate models per provider and picking the cheapest one that meets the quality bar. Results are recorded in the AI spec document.

---

## 9. Other key flows

| Flow | Design |
|---|---|
| **Resume upload** (§6.4) | Browser uploads directly to R2 using a signed URL → API records the file → worker: detect file type → extract text (PyMuPDF / python-docx / Tesseract) → detect language → rule-based extraction (email, phone, links, dates) → LLM `resume.structure` for the rest (cached by file hash) → dedupe → create or merge the candidate → index. Fields with low confidence are flagged for the review screen. |
| **Excel import** (§6.4) | Upload → worker reads the header row and suggests a column mapping (saved per tenant) → preview of validation results → import in chunks of 500 rows → a file of failed rows for download. |
| **Brand theme** (§5.2) | The tenant's `theme_key` comes with the session; the web app's root layout renders `<html data-brand=…>` on the server, so there is no flash of the default colours. Theme tokens are CSS only (DESIGN_SYSTEM §2.7, §13). |
| **Careers pages** (§6.7) | Next.js server-rendered pages at `<tenant>.<careers-domain>` with JobPosting structured data for search engines; the embeddable widget is a script tag that loads an iframe. Apply → API → `application.received` event → intake pipeline. |
| **Dashboards** (§11) | Live counts use indexed queries on pipeline tables. Heavier charts (funnels, time in stage) read **rollup tables** refreshed by workers every 5 minutes and after big bulk actions. |
| **Notifications** (§5.7) | Domain events → `notifications` module → in-app row (pushed live over SSE) and/or email, according to user preferences. A daily digest job sends batched emails. |
| **Public API and webhooks** (§13, §15) | The same FastAPI app under `/v1`, with per-tenant API keys (stored hashed) and scopes. Webhooks are sent by workers, signed with HMAC, and retried with backoff. |
| **Data subject requests and retention** (§9.5) | The `compliance` module finds every row for a person across modules (through each module's service), deletes or exports it, removes it from indexes and caches, and adds the person to the suppression list. A nightly job applies retention rules. |

---

## 10. Security (§13)

### 10.1 Authentication and sessions
- Session cookie: httpOnly, Secure, SameSite=Lax, set on the parent domain shared by `app.` and `api.`. A CSRF token is required on requests that change data.
- Passwords hashed with Argon2id. Magic links are single-use and expire in 15 minutes.
- Google, Microsoft and OIDC through Authlib; SAML through python3-saml, configured per tenant.
- Public API: per-tenant keys, stored hashed, with scopes and rate limits.

### 10.2 Protecting personal data
- **Contact details are encrypted in the app** (AES-256-GCM) before they are stored. A key id is stored with each value so keys can be rotated. Lookups for dedupe use a **separate HMAC of the normalised value**, so duplicates are found without decrypting anything.
- At launch, keys and secrets are stored as encrypted environment variables on the hosting platform; they move to a managed key service when we move clouds (Arch §13).
- Logs and traces never contain personal data. The logger removes emails and phone numbers as a safety net.
- Audit log entries (§5.6) are insert-only: the app role has no UPDATE or DELETE rights on that table.

### 10.3 Web security
Cloudflare WAF and rate limiting in front; Content Security Policy headers; strict file type checks on uploads, with a size limit (resumes 10 MB, Excel 25 MB); signed upload and download URLs.

---

## 11. Environments, deployment and operations

| Environment | Purpose | Setup |
|---|---|---|
| Local | Development | `docker compose`: Postgres + pgvector, Redis; a local S3-compatible store is added with file uploads (MinIO no longer publishes a public Docker image); `pnpm dev` + `uv run`. Seed script creates 2 demo tenants. |
| Staging | Testing before release | Same as production, smaller instances; demo data only, never real candidate data. |
| Production | Live | Render services + managed Postgres (daily backups with point-in-time recovery) + managed Redis + R2. |

- **CI (GitHub Actions) on every pull request:** ruff, mypy, ESLint, tsc → unit tests → tenant-isolation tests (Arch §5.2) → import-linter → Playwright on phone (390 px), iPad (820 px) and desktop (1440 px) → build images.
- **AI evaluation** runs whenever a prompt, task config or ranking weight changes: quality and fairness swap tests (§7.8) must pass.
- **Deploy:** merge to `main` → deploy to staging automatically → promote the same images to production by hand.
- **Migrations:** Alembic, run as a release step before the new code starts; changes must work with both the old and the new code (expand, then contract).

**Rough launch cost (to check against current pricing):** about **US$100–250 a month** for hosting (web, API, 1–2 workers, Postgres, Redis), plus LLM and embedding usage. Sentry, Grafana Cloud and R2 start on free tiers.

---

## 12. How the architecture meets the PRD's performance targets (§13)

| Target | How |
|---|---|
| Page load P95 < 2 s (desktop), < 3 s (phone on 4G) | Server-rendered shell, code splitting per route, CDN for static files, TanStack Query cache. |
| Filter and search < 500 ms on 100k candidates | Indexes on tenant + filter columns, GIN indexes for full-text and tags, keyset pagination, virtualised lists. |
| Bank retrieval < 1 s | One combined SQL query with an HNSW vector index and filters; tuned using `EXPLAIN` on a 1M-profile test dataset. |
| First sourcing results < 30 s | Bank results are scored and streamed first; external connectors run in parallel with timeouts. |
| Run complete < 3 min | Parallel connector tasks, batched LLM calls, a time limit per step. |

---

## 13. Growth path: what changes, and when

Each change happens only when its trigger is reached. Nothing here is built in advance.

| Component | At launch | Trigger to change | Change to |
|---|---|---|---|
| Search | Postgres full-text + pgvector | Shared index above ~10M profiles, or bank retrieval P95 above 1 s | OpenSearch (keyword + vector) behind the existing `bank` search interface |
| Analytics | Postgres rollup tables | Dashboard queries slow down the main database | ClickHouse, filled from the outbox events |
| Backend shape | Modular monolith | The large team arrives, or sourcing load affects the app | Split `sourcing` + `connectors` + `llm` into a service first; others later |
| Events | Outbox table + Celery | More than one service consumes events | Managed queue or stream (for example SQS/SNS or Kafka) fed by the same outbox |
| Hosting | Render + Cloudflare + R2 | Enterprise needs: dedicated database per tenant (§5.1), EU residency (§9.5), private networking, SOC 2 | AWS or GCP with Terraform; the same container images |
| Secrets | Platform environment variables | Moving cloud, or SOC 2 work starts | Managed key service and secrets manager (envelope encryption) |
| Embeddings | Hosted multilingual model | Embedding spend becomes significant | Self-hosted open multilingual model on worker machines |

---

## 14. Decision log

| # | Decision | Status |
|---|---|---|
| ADR-001 | Modular monolith with import-checked module boundaries and an outbox for events | Proposed |
| ADR-002 | Next.js web app + FastAPI backend, typed client generated from OpenAPI | Accepted (by you) |
| ADR-003 | Postgres for relational data, keyword search, vector search and LLM cache at launch | Proposed |
| ADR-004 | Tenant isolation through Postgres RLS with `SET LOCAL`, proven by CI tests | Proposed |
| ADR-005 | Celery + Redis for background work; sourcing run as a chain of idempotent steps | Proposed |
| ADR-006 | LiteLLM behind our own gateway; task configuration in YAML | Proposed |
| ADR-007 | Contact details encrypted in the app, with an HMAC for dedupe lookups | Proposed |
| ADR-008 | Render + Cloudflare + R2 at launch, all in containers | Accepted (by you) |
| ADR-009 | Auth built into the API (no per-user auth vendor) | Proposed |
| ADR-010 | Free datasets for taxonomies: ESCO, O*NET, GeoNames | Proposed |

---

## 15. Open items
1. **Primary hosting region:** one region at launch, nearest to the first tenants (Singapore for India, US East for the US). It is deployment configuration only and does not affect the code; decide it before the first production deploy, because moving a live database later means a planned migration.
2. **Search API for X-ray queries:** Brave Search API, on each workspace's own key (Settings → Sources). Chosen Dec 2026: Google's Custom Search API takes no new customers and closes 1 Jan 2027, Bing's was retired, and SERP scrapers conflict with §9.5.
3. **Transactional email:** Resend or Amazon SES, decided at setup.
4. **Domains:** the app, API and careers domains, once the name is final ("Smart Source" is temporary).

---

## 16. Next documents
1. **Data model** (full entities, fields, indexes, RLS policies).
2. **Sourcing engine and AI spec** (features and weights, prompts, schemas, evaluation and fairness sets).
3. **`CLAUDE.md`** for the repository (commands, module rules, conventions), so every build session follows this document.
