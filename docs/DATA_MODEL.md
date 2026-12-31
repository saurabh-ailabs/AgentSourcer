# Smart Source — Data Model

| Field | Value |
|---|---|
| Status | Draft v0.1, for review |
| Date | 2026-12-26 |
| Based on | [PRD.md](PRD.md) (§) and [ARCHITECTURE.md](ARCHITECTURE.md) (Arch §) |
| Database | PostgreSQL 16 + pgvector + pg_trgm + citext (Arch §3) |

---

## 1. Conventions

| Topic | Rule |
|---|---|
| Schemas | One Postgres schema per module (Arch §4): `core`, `identity`, `workspace`, `intake`, `careers`, `bank`, `sourcing`, `connectors`, `llm`, `taxonomy`, `notifications`, `comms`, `compliance`, `integrations`, `analytics`. A module only reads and writes its own schema. |
| Primary keys | `id uuid`, **UUIDv7** generated in the app (time-ordered, so indexes stay compact). High-volume log tables use `bigint` identity. |
| Tenant column | `tenant_id uuid not null` on every tenant-owned table, always the **first column of every index**. |
| Same-tenant references | References between tenant tables use **composite foreign keys** `(tenant_id, x_id) → (tenant_id, id)`, so the database itself rejects a link to another tenant's row. Every tenant table therefore has `unique (tenant_id, id)`. |
| Timestamps | `created_at timestamptz not null default now()`; `updated_at` where rows change; `created_by uuid` (user) where a person creates them. |
| Enumerations | `text` + `CHECK (col IN (...))`, not Postgres enum types (easier to change in migrations). Values are listed in Appendix A. |
| Flexible data | `jsonb` only where the shape is user-defined or versioned (brief content, scorecard answers, apply questions, filters). Anything filtered or joined on gets a real column. |
| Deleting | Hard delete by default. `archived_at` only where the PRD needs a hidden-but-kept state (jobs, processes, events). Users are deactivated, never deleted (§5.3). |
| Money | `numeric(12,2)` + `currency char(3)`. |
| Personal data | Every column holding personal data is listed in §15, which drives data requests and retention. Contact values are encrypted (Arch §10.2). |
| Cross-module foreign keys | Allowed now for integrity. Every one is listed in §16 so it can be dropped cleanly when a module becomes a separate service. |

Notation below: `PK` primary key, `FK` foreign key, `U` unique, `IX` index, `?` nullable. Columns not marked `?` are `not null`.

---

## 2. Tenant isolation in the schema

### 2.1 Policy pattern (applied to every tenant table)
```sql
ALTER TABLE workspace.jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace.jobs FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON workspace.jobs
  USING      (tenant_id = current_setting('app.tenant_id')::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id')::uuid);
```

### 2.2 Tables that mix shared and tenant rows
Some tables hold **shared rows** (`tenant_id IS NULL`) next to tenant rows: `bank.profiles` and its child tables, `bank.contact_points`, `connectors.connector_configs`, `connectors.region_connector_map`, `llm.llm_cache`.
```sql
-- Own rows: full access. Permissive policies are OR-ed, so SELECT also sees shared rows via the second policy.
CREATE POLICY own_rows ON bank.profiles FOR ALL
  USING      (tenant_id = current_setting('app.tenant_id')::uuid)
  WITH CHECK (tenant_id = current_setting('app.tenant_id')::uuid);
CREATE POLICY read_shared ON bank.profiles FOR SELECT
  USING (tenant_id IS NULL);
```
Shared rows can only be written by the separate `shared_writer` role used by ingestion workers (Arch §5.3).

### 2.3 Global tables (no tenant, no RLS)
`taxonomy.*`, `identity.users`, `identity.platform_admins`, `connectors.connector_health`, `compliance.fairness_audits`. The app reads them freely; only migrations and platform tooling write them, except `users`, which auth writes.

### 2.4 Database roles
| Role | Used by | Rights |
|---|---|---|
| `app` | API and workers for tenant work | DML on module tables, subject to RLS. No `BYPASSRLS`. No DDL. No UPDATE/DELETE on `identity.audit_log`. |
| `shared_writer` | Ingestion workers writing the shared index | Insert/update shared rows in `bank.*`; read-only elsewhere. |
| `platform` | Platform admin tooling, rollup jobs | Reads across tenants for aggregates (§11.4); every use is logged. |
| `owner` | Migrations only | Owns schemas, tables and policies. |

---

## 3. Entity overview

```
identity    Tenant ─< Membership >─ User ;  Membership >─ Role ;  Tenant ─< BusinessUnit (1 level nesting)
            Tenant ─< Team >─< User ;  Tenant ─< AuditLog ;  Tenant ─< SsoConnection

workspace   Process ─< ProcessVersion ─< Stage ─< Status
            Job >─ ProcessVersion, BU, Team, Owner ;  Event >─< Job (event_jobs)
            Job ─< PipelineEntry >─ Candidate ;  PipelineEntry ─< StageMove, Note, Scorecard

bank        Profile (shared or tenant-private) ─< Experience, Education, ProfileSkill, ProfileLink, SourceRecord
            Candidate (tenant overlay) ─> Profile ;  ContactPoint ─> Profile

sourcing    Job ─< Brief ─< SourcingRun ─< RunEvent, Match ─> Profile ;  Match ─> PipelineEntry (on accept)

careers     Job ─ JobPosting ─< BoardPosting ;  Job ─< Application ─> Candidate ;  ReferralLink

taxonomy    Skill ─< SkillLabel (per language), SkillRelation ;  Title ─< TitleLabel ;  Company ;  Place
```

### 3.1 The key design: Profile vs Candidate
- **`bank.profiles`** holds *who the person is*: identity, history, skills, summary, embedding. `tenant_id IS NULL` means the row is in the **shared public index** (§8.2); `tenant_id = X` means it is **private to tenant X** (from a resume, Excel import, application or manual entry).
- **`bank.candidates`** is the **tenant's overlay**: owner, tags, notice period, pipelines, notes. It points to one profile, which may be shared or private.
- **Accepting a shared-index match** creates only a candidate row pointing to the shared profile; nothing is copied.
- **Copy on write:** if a tenant edits profile fields of a shared profile (for example, after a resume arrives), the app creates a private profile with `shared_profile_id` set to the shared one, and moves the candidate to it. Search hides a shared profile when the tenant has a private profile linked to it, so the same person never shows up twice.
- One search query over `bank.profiles` covers both the private bank and the shared index; RLS decides which rows each tenant sees.

---

## 4. `core`

```
core.files
  id PK · tenant_id · storage_key U · filename · mime_type · size_bytes bigint · sha256 bytea
  purpose CHECK(resume, jd, import, export, logo, attachment, report) · uploaded_by? · created_at
  uploaded_at?                                 -- set once the browser's direct upload is confirmed (HEAD, size match)
  IX (tenant_id, sha256)                       -- resume parse cache, duplicate uploads

core.outbox_events                              -- domain events (Arch §4.2)
  id bigint identity PK · tenant_id · type · payload jsonb (ids and codes only) · attempts int · created_at · dispatched_at?
  IX (created_at) WHERE dispatched_at IS NULL   -- dispatcher queue; dispatched rows deleted after 7 days
  -- the app role may only INSERT (RLS). The dispatcher (Celery beat, every 10 s) uses SECURITY DEFINER
  -- core.claim_events(n) (SKIP LOCKED, marks them dispatched), core.release_event(id) (put back, up to 5 tries)
  -- and core.prune_events() (deletes dispatched rows older than 7 days).
```

---

## 5. `identity`

```
identity.tenants
  id PK · name · slug U (used in careers subdomain) · status CHECK(active, suspended, closed)
  region · default_timezone · default_currency char(3) · logo_file_id? FK core.files
  clash_rule CHECK(warn, block) default 'warn' · clash_block_days int default 14     -- §6.8
  theme_key? CHECK(indigo, ocean, violet, graphite, plum)   -- NULL = default theme (DESIGN_SYSTEM §2.7)
  plan_code?                                   -- business model not decided (PRD §16)
  shared_bank_access bool default false        -- may search the shared public index (PRD §8.2); set by the platform admin only
  created_at · updated_at

identity.users                                  -- global: one person, possibly many tenants (agency mode)
  id PK · email citext U · full_name · password_hash? · status CHECK(invited, active, deactivated)
  locale default 'en' · last_login_at? · created_at · updated_at

identity.user_identities                        -- Google / Microsoft / OIDC / SAML logins
  id PK · user_id FK · provider · subject · U (provider, subject)

identity.auth_tokens                            -- magic links, invites, password resets
  id PK · user_id FK · purpose CHECK(magic_link, invite, password_reset) · token_hash U
  expires_at · used_at? · invite_tenant_id? FK tenants (set only for invites: the workspace the invite is for)

identity.sessions
  id PK · user_id FK · active_tenant_id FK tenants · created_at · expires_at · revoked_at?
  ip inet? · user_agent? · token_hash U (SHA-256 of the cookie token; the token itself is never stored)
  -- identity.user_workspaces(user_id): SECURITY DEFINER function returning only that user's active
  -- workspaces, so sign-in can list them before a tenant is set (RLS blocks it otherwise).

identity.platform_admins
  user_id PK FK users · created_at

identity.roles
  id PK · tenant_id · name · system_key? CHECK(tenant_admin, recruitment_lead, recruiter, hiring_manager, viewer)
  permissions text[]                           -- Appendix A.6
  scope CHECK(tenant, bu, team, own_assigned)  -- data scope (§3.2), enforced by identity.access():
     -- tenant: everything · bu: their membership's BU (+ its sub-units) · team: teams they're in
     -- (+ those teams' BUs) · own_assigned: only records assigned to them. New roles default to tenant.
  U (tenant_id, name)
  -- The 5 built-in roles are copied into each tenant at creation, so tenants can customise them
  -- (including Hiring Manager access, §3.2) without affecting other tenants.

identity.memberships
  id PK · tenant_id · user_id FK users · role_id (FK tenant) · status CHECK(invited, active, deactivated)
  invited_by? · joined_at? · digest_email bool default false          -- §5.7
  number int                                   -- readable per-workspace ID, shown as U-0001
  place_id? FK taxonomy.places · timezone?     -- where they work; timezone defaults from the place
  bu_id? (FK tenant)                           -- their business unit, for scope 'bu' (§3.2 data scope)
  via_platform bool default false              -- a platform admin who opened this tenant (PRD §5.1): Tenant admin role,
                                               -- not listed in their workspace switcher, every request audited, tenant can't edit it
  U (tenant_id, user_id) · U (tenant_id, number) · IX (user_id)
  -- Name lives on users (one account, many workspaces): admins set it only until the person
  -- joins. Location and timezone are per workspace, editable by the admin and the person.

identity.business_units
  id PK · tenant_id · name · parent_id? (FK tenant, self) · U (tenant_id, parent_id, name)
  -- one level of nesting only: CHECK enforced by trigger (a parent must have parent_id IS NULL)

identity.teams
  id PK · tenant_id · name · bu_id? (FK tenant) · lead_user_id? · U (tenant_id, name)

identity.team_members
  tenant_id · team_id (FK tenant) · user_id · PK (team_id, user_id) · IX (tenant_id, user_id)

identity.sso_connections
  id PK · tenant_id · type CHECK(saml, oidc) · email_domains text[] · config_encrypted bytea
  key_id · enabled bool · created_at

identity.support_access_grants                  -- §5.1, platform support access
  id PK · tenant_id · platform_user_id FK users · granted_by · reason · expires_at · created_at

identity.audit_log                              -- §5.6; insert-only; partitioned by month on created_at
  id bigint identity · tenant_id · actor_type CHECK(user, system, platform_support, api_key)
  actor_id? · action · object_type? · object_id? · metadata jsonb (no personal data) · ip inet?
  created_at · PK (id, created_at)
  IX (tenant_id, created_at desc) · IX (tenant_id, actor_id, created_at) · IX (tenant_id, object_type, object_id)
  -- read by Settings → Audit log (audit.view + whole-workspace reach), through the compliance module;
  -- names are looked up when shown. Showing a candidate's contacts writes candidate.contacts_viewed.
  -- Nothing deletes rows (the app role has no UPDATE/DELETE), so entries outlive the 1-year minimum.

identity.quotas                                 -- limits per tenant (§5.2, §7.7, §9.4)
  tenant_id · metric CHECK(seats, sourcing_runs, search_queries, llm_tokens, contact_lookups, external_credits)
  period CHECK(day, month) · limit_value bigint · PK (tenant_id, metric, period)

identity.usage_counters                         -- measured usage; feeds quotas and the future business model
  tenant_id · metric · period_start date · used bigint · PK (tenant_id, metric, period_start)
```

---

## 6. `workspace`

### 6.1 Processes (§6.3)
```
workspace.processes
  id PK · tenant_id · name · description? · visibility CHECK(tenant, bu, team, private)
  bu_id? · team_id? · owner_id · current_version_id? · archived_at? · created_at · updated_at

workspace.process_versions                      -- editing a process creates a new version
  id PK · tenant_id · process_id (FK tenant) · version int · created_by · created_at
  U (process_id, version)

workspace.stages
  id PK · tenant_id · process_version_id (FK tenant) · name · position int
  type CHECK(sourced, screening, assessment, interview, offer, hired, rejected, custom)   -- A.1
  color CHECK(slate, indigo, teal, sky, violet, pink, orange, lime)   -- DESIGN_SYSTEM §2.5
  sla_days? CHECK(1–365) · auto_action jsonb?
  U (process_version_id, position)

workspace.statuses
  id PK · tenant_id · stage_id (FK tenant) · name · position int
  category CHECK(not_started, in_progress, completed, failed_dropped)                     -- A.2
  is_default bool
  U (stage_id, position) · U (stage_id) WHERE is_default      -- exactly one default per stage

workspace.transition_rules                      -- none for a version = any stage to any stage
  tenant_id · process_version_id · from_stage_id · to_stage_id · PK (process_version_id, from_stage_id, to_stage_id)

workspace.rejection_reasons
  id PK · tenant_id · label · position int · active bool
```
Process status is derived, not stored: `archived_at` set → archived; else any job on it → in use; else not used yet. History comes from `identity.audit_log` (actions `process.created/updated/archived/restored`, metadata = changed field keys and the new version number, never names) plus a stage diff between consecutive `process_versions`.

System templates ("Standard Tech Hiring" and the others) live as JSON in the code and are **copied** into a tenant when used, so there are no cross-tenant template rows.

### 6.2 Jobs (§6.1)
```
workspace.jobs
  id PK · tenant_id · title · title_id? FK taxonomy.titles · description text · description_file_id?
  exp_min numeric(4,1) · exp_max numeric(4,1) · work_mode CHECK(onsite, hybrid, remote)
  openings int default 1 · salary_min? · salary_max? · salary_currency? char(3)
  status CHECK(draft, open, on_hold, closed_filled, closed_cancelled)
  target_date? · bu_id · team_id? · owner_id · process_version_id
  additional_instructions? · current_brief_id? · is_template bool default false
  created_by · created_at · updated_at · closed_at? · archived_at?
  IX (tenant_id, status) · IX (tenant_id, owner_id) · IX (tenant_id, bu_id) · IX (tenant_id, team_id)

workspace.job_locations       tenant_id · job_id · place_id FK taxonomy.places · position · PK (job_id, place_id)
workspace.job_skills          tenant_id · job_id · skill_id FK taxonomy.skills · importance CHECK(must, nice) · position · PK (job_id, skill_id)
workspace.job_qualifications  id PK · tenant_id · job_id · kind CHECK(education, certification) · label · position
workspace.job_platforms       tenant_id · job_id · connector_key · PK (job_id, connector_key)     -- selected sources
workspace.job_members         tenant_id · job_id · user_id · role CHECK(hiring_manager, collaborator)
                              PK (job_id, user_id) · IX (tenant_id, user_id)      -- "assigned jobs" scope
```
- A **draft** may leave description, experience, work mode and locations empty (nullable columns); the API requires them once status leaves `draft`.
- A job is pinned to the process **version** it was given; a newer process version doesn't move it. Picking another process takes that process's current version. Archived processes can't be picked.
- `closed_at` is set when status becomes `closed_*` and cleared when it reopens. Salary is returned only with `salary.view`, and a save without it keeps the stored salary.
- Activity comes from `audit_log` (`job.created`, `job.updated` with field keys and the new status only).
- Not built yet: `description_file_id` (file storage), `current_brief_id` (intake), `is_template`, `job_platforms` (connectors), `archived_at` use.

### 6.3 Events (§6.2)
```
workspace.events
  id PK · tenant_id · name · description? · type CHECK(hiring_drive, campus, location, project, custom)
  start_date? · end_date? · owner_id · team_id? · default_process_id? · status CHECK(planned, active, closed)
  created_at · updated_at · archived_at?

workspace.event_jobs       tenant_id · event_id · job_id · position int · PK (event_id, job_id) · IX (tenant_id, job_id)
workspace.event_locations  tenant_id · event_id · place_id · PK (event_id, place_id)
workspace.event_bus        tenant_id · event_id · bu_id · PK (event_id, bu_id)
```
- Who sees an event: tenant scope, its owner, members of its team, or (BU scope) members of one of its `event_bus`. Jobs and events owned by a team are open to every member of that team, whatever their role's scope (PRD §3.3).
- Editing an event needs `events.edit` and that visibility. Adding or removing a job also needs the job to be visible to you; it never changes the job.
- `end_date` ≥ `start_date` (CHECK). A new job started from an event takes its `default_process_id` and is added to the event after it is created (two calls, not one transaction).
- Activity comes from `audit_log` (`event.created`, `event.updated` with field keys, `event.job_added` / `event.job_removed` with the job id).
- Not built yet: `archived_at` use, `position` ordering in the UI.

### 6.4 Pipelines (§6.3–§6.6, §7.5)
```
workspace.pipeline_entries                      -- one candidate in one job
  id PK · tenant_id · job_id (FK tenant) · candidate_id (FK tenant)
  stage_id (FK tenant) · status_id (FK tenant)
  outcome CHECK(active, hired, rejected, withdrawn) default 'active'   -- kept in step with stage type; used by clash checks (§6.8)
  source CHECK(manual, resume, excel, bank, sourcing, careers, job_board, referral, api, ats_import)   -- A.3
  source_ref?                                    -- run id, board key, referral link id
  match_id? FK sourcing.matches · match_score? smallint
  rating? smallint · rejection_reason_id?
  added_by? · added_at · stage_entered_at · last_activity_at
  U (job_id, candidate_id)                       -- never added twice (§7.5)
  IX (tenant_id, job_id, stage_id) · IX (tenant_id, candidate_id) WHERE outcome = 'active'
  IX (tenant_id, job_id, match_score desc)

workspace.stage_moves                           -- every move is recorded (§6.3)
  id bigint identity PK · tenant_id · pipeline_entry_id (FK tenant)
  from_stage_id? · from_status_id? · to_stage_id · to_status_id
  moved_by? · moved_at · reason_id? · note?
  IX (tenant_id, pipeline_entry_id, moved_at)

workspace.notes
  id PK · tenant_id · candidate_id (FK tenant) · pipeline_entry_id? · author_id · body text
  mentions uuid[] · created_at · edited_at?
  IX (tenant_id, candidate_id, created_at desc)

workspace.scorecard_templates
  id PK · tenant_id · name · questions jsonb · stage_type? · created_by · created_at

workspace.scorecards
  id PK · tenant_id · pipeline_entry_id · stage_id · template_id? · reviewer_id
  answers jsonb · overall_rating smallint? · recommendation CHECK(strong_yes, yes, no, strong_no)?
  submitted_at?
  IX (tenant_id, pipeline_entry_id)

workspace.saved_views                           -- §6.6 saved views; bank saved searches with alerts (§8.5)
  -- scope 'dashboard': a saved dashboard layout; filters = {"widgets": [{id, size}]} (PRD dashboards)
  id PK · tenant_id · owner_id · scope CHECK(job, event, bank, dashboard) · scope_id? · name
  filters jsonb · columns jsonb? · shared_team_id? (FK teams, set null) · alert_enabled bool default false
  seen_at default now() · created_at · IX (tenant_id, scope, owner_id) · IX (shared_team_id) partial
-- Shared with one team the owner is in: read-only to that team. Alerts (in-app for now) count bank
-- candidates matching the filters and added after seen_at, within the owner's reach.
```

---

## 7. `bank`

```
bank.profiles                                   -- shared (tenant_id NULL) or tenant-private (§3.1)
  id PK · tenant_id? · shared_profile_id? FK self      -- private copy of a shared profile
  full_name · headline? · current_title? · current_title_id? · current_company? · current_company_id?
  location_place_id? · country_code? char(2) · total_experience_months? int
  primary_language? char(2)                    -- detected (§8.4)
  summary_compact text?                        -- protected attributes and name removed (§7.8); used for LLM and embedding
  embedding vector(1024)? · embedding_model?   -- dimension fixed by the chosen model; a model change adds a new column, backfills, then swaps
  search_tsv tsvector GENERATED (title, headline, skills, summary; 'simple' config so every language works)
  provenance jsonb                             -- field → source_record_id
  last_refreshed_at · created_at · updated_at
  IX (tenant_id) · GIN (search_tsv) · HNSW (embedding vector_cosine_ops)
  IX (tenant_id, country_code, total_experience_months) · GIN trgm (full_name)
  IX (shared_profile_id) WHERE shared_profile_id IS NOT NULL

bank.profile_experiences
  id PK · tenant_id? · profile_id FK · position smallint · company_name · company_id? · title · title_id?
  start_date? · end_date? · is_current bool · description?
  IX (profile_id) · IX (company_id) · IX (title_id)  -- company_id, title_id and their indexes land with title matching

bank.profile_educations                         -- stored for display; never scored (§7.8)
  id PK · tenant_id? · profile_id FK · institution · degree? · field? · start_year? · end_year?

bank.profile_skills
  tenant_id? · profile_id FK · skill_id FK taxonomy.skills · raw_label · evidence text?
  source CHECK(resume, source_record, recruiter, inferred) · PK (profile_id, skill_id)
  IX (skill_id, profile_id)

bank.profile_links
  id PK · tenant_id? · profile_id FK · kind CHECK(linkedin, github, stackoverflow, orcid, website, portfolio, other)
  url · url_normalized · IX (url_normalized)                 -- dedupe key (§6.4)

bank.source_records                             -- where each profile came from (§8.3, §9.2)
  id PK · tenant_id? · profile_id FK · connector_key · external_id · url?
  fetched_at · raw jsonb · licence_can_share bool · retention_until? date
  U (tenant_id, connector_key, external_id) NULLS NOT DISTINCT · IX (profile_id) · IX (retention_until)

bank.contact_points                             -- §9.4
  id PK · tenant_id?                            -- NULL only if the source licence allows sharing
  profile_id FK · kind CHECK(email, phone) · value_encrypted bytea · key_id smallint
  value_hmac bytea                              -- dedupe and suppression lookups without decrypting
  source_record_id? · is_primary bool · created_at
  IX (value_hmac) · IX (profile_id)

bank.candidates                                 -- the tenant's overlay (§3.1)
  id PK · tenant_id · profile_id FK profiles · owner_id                  -- §6.8 ownership
  origin CHECK(manual, resume, excel, sourcing, bank, careers, job_board, referral, api, ats_import)
  notice_period_days? · expected_salary? · salary_currency? · last_contacted_at?
  merged_into_id? (FK tenant, self) · created_by? · created_at · updated_at
  U (tenant_id, profile_id) · IX (tenant_id, owner_id) · IX (tenant_id, last_contacted_at)

bank.candidate_files                            -- resumes and attachments, versioned
  tenant_id · candidate_id · file_id FK core.files · kind CHECK(resume, other) · version int
  PK (candidate_id, file_id)

bank.profile_merges                             -- merge history, undoable (§8.4)
  id PK · tenant_id · kept_profile_id · merged_profile_id · merged_by · snapshot jsonb
  merged_at · undone_at?

bank.duplicate_suspects                         -- "possible duplicate: merge or keep separate" (§6.4)
  id PK · tenant_id · profile_a_id · profile_b_id · score real · reason
  status CHECK(open, merged, kept_separate) · decided_by? · decided_at?
  U (tenant_id, profile_a_id, profile_b_id)

bank.duplicate_rules                            -- the workspace's duplicate rules (§6.4); none = the defaults
  tenant_id PK · rules jsonb (list of field sets: email, phone, link, name, company, location;
  each set needs email, phone, link or name) · updated_by · updated_at

bank.candidate_changes                          -- old and new value of every field an import replaced
  id PK · tenant_id · candidate_id (FK tenant) · field CHECK(full_name, current_title,
  current_company, location, experience, email, phone, link)
  old_value? · new_value? text · old_encrypted? · new_encrypted? bytea · key_id?   -- email/phone encrypted only
  source CHECK(excel, manual, resume, portal) · source_ref? (the import row; undo reverts by it)
  changed_by · changed_at · reverted_at?
  IX (tenant_id, candidate_id, changed_at DESC) · IX (source_ref)

bank.tags                                       -- the workspace's candidate tags (talent bank, PRD §8.5)
  id PK · tenant_id · name citext CHECK(1..40 chars) · created_by · created_at
  U (tenant_id, name) · U (tenant_id, id)
bank.candidate_tags
  tenant_id · candidate_id (FK tenant, cascade) · tag_id (FK tenant, cascade) · added_by · added_at
  PK (candidate_id, tag_id) · IX (tenant_id, tag_id)
-- Talent bank search today: ILIKE per word on name, title, company, headline and skill labels, plus
-- the filters, ranked by trigram closeness then newest. search_tsv + GIN and the embedding join the
-- one rank expression in bank.search() when a workspace passes ~50k candidates / embeddings land.

bank.talent_pools          id PK · tenant_id · name citext · owner_id · created_at · U (tenant_id, name)
bank.talent_pool_members   tenant_id · pool_id (FK tenant, cascade) · candidate_id (FK tenant, cascade)
  added_by · added_at · PK (pool_id, candidate_id) · IX (tenant_id, candidate_id)
```
**Contact visibility (§9.4):** the API decrypts a contact only when (a) the tenant has a `bank.candidates` row for the profile with at least one `workspace.pipeline_entries` row, and (b) the user's role has `contacts.view`. Search results only get `has_contact` (true or false).

---

## 8. `intake` (§6.4, §8.4)

```
intake.import_jobs                              -- one Excel/CSV import (§6.4)
  id PK · tenant_id · kind CHECK(excel) · file_id
  target CHECK(job, event, bank) · target_job_id? · target_event_id?   -- event: job_id fixed, or a Job column
  status CHECK(uploading, reading, mapping, validating, ready, importing, done, failed) · error?
  headers jsonb? · column_mapping jsonb? · row_errors jsonb? (first 200, row number + field + code)
  total · valid · processed (resume checkpoint) · added · duplicates · failed int
  error_file_id? (xlsx of failed rows) · created_by · created_at · updated_at · finished_at?
  IX (tenant_id, created_at DESC)

intake.column_mappings                          -- remembered per tenant (§6.4)
  tenant_id · header_signature bytea (hash of the header row) · mapping jsonb · updated_at
  PK (tenant_id, header_signature)

intake.import_rows                              -- an imported row that matched someone; waits for approve/skip
  id PK · tenant_id · import_job_id (FK tenant) · row_number · data_encrypted bytea · key_id
  job_id? · candidate_id (the match) · reason CHECK(email, phone, link, name)
  status CHECK(pending, approved, skipped) · pipeline_entry_id? · decided_by? · decided_at?

intake.resume_parses                            -- one uploaded resume on its way to a candidate
  id PK · tenant_id · file_id · job_id? · import_job_id? (with bulk import)
  status CHECK(queued, parsed, needs_review, failed) · error?   -- error code, e.g. no_text, no_key, budget
  language? char(2) · extracted jsonb?          -- no email or phone in here
  confidence jsonb?                             -- which fields a person must check
  contacts_encrypted bytea? · key_id?           -- email/phone found, AES-256-GCM; cleared once the candidate exists
  method CHECK(rules, rules_llm) · candidate_id? (ON DELETE SET NULL)
  created_by · reviewed_by? · reviewed_at? · dismissed_at? · created_at · updated_at
  IX (tenant_id, status) · IX (tenant_id, file_id)
```

---

## 9. `careers` (§6.7)

```
careers.settings
  tenant_id PK · published bool · privacy_notice_url? CHECK(^https?://) · ai_notice_text? (≤1000)   -- §7.8 notice
  updated_by? · updated_at
  -- The page lives at /careers/<identity.tenants.slug>; a subdomain comes later (same slug).
  -- Theme: the workspace's brand theme (identity.tenants.theme_key), no separate copy.
  -- careers.page_for(slug) SECURITY DEFINER: the one cross-tenant lookup, slug → (tenant_id,
  -- name, theme_key) for an active workspace whose page is published. Everything after it runs
  -- under that tenant's RLS.

careers.job_postings
  tenant_id · job_id PK (FK tenant) · is_public bool · slug CHECK(^[a-z0-9-]{1,80}$)
  apply_questions jsonb (≤5: id, label, required) · published_at? · updated_at · U (tenant_id, slug)

careers.board_postings                                               -- not built yet (posting to boards is parked)
  id PK · tenant_id · job_id · connector_key · external_id? · status CHECK(pending, live, closed, failed)
  posted_at? · last_error?

careers.referral_links
  id PK · tenant_id · job_id · created_by (FK membership) · token_hash U · created_at · disabled_at?
  U (job_id, created_by)   -- one link per person per job; the token is derived, so it can be shown again

careers.applications
  id PK · tenant_id · job_id · candidate_id · pipeline_entry_id? (null when already in the job)
  source CHECK(careers, job_board, referral) · referral_link_id?   -- the referrer is the link's owner
  answers jsonb (question label + answer, as asked) · resume_file_id?
  consent_version (hash of the notice texts shown) · consented_at · created_at
  IX (tenant_id, job_id, created_at)
```

---

## 10. `sourcing` (§7)

```
sourcing.briefs                                 -- §7.2; versioned; the edited brief drives the run
  id PK · tenant_id · job_id · version int · content_hash bytea · content jsonb (schema in the AI spec)
  fairness_flags jsonb                          -- protected-attribute words found in the job (§7.8), shown, never a filter
  edited_by? · created_at · U (job_id, version)

sourcing.runs
  id PK · tenant_id · job_id · brief_id · event_id? · parent_run_id?   -- "Find more" continues a run
  kind CHECK(sourcing, applicant_scoring)       -- applicant ranking reuses Stages E–F (§6.7)
  depth CHECK(bank, standard, deep) · requested_count int · connectors text[]
  status CHECK(queued, running, paused, completed, cancelled, failed)
  current_step? · stage_counts jsonb · caps jsonb · ai_used bool  -- false: ranked by rules only
  cost_estimate numeric(10,4) · cost_actual numeric(10,4) · llm_tokens bigint · contact_lookups int
  started_by? · created_at · started_at? · finished_at?
  IX (tenant_id, job_id, created_at desc) · IX (status) WHERE status IN ('queued','running')

sourcing.run_events                             -- live progress (Arch §7.1); kept 90 days
  id bigint identity PK · tenant_id · run_id · step · data jsonb? · created_at
  IX (run_id, id)

sourcing.matches
  id PK · tenant_id · run_id · profile_id FK bank.profiles · candidate_id? (tenant_id, candidate_id) FK bank.candidates · rank int
  final_score smallint · feature_score smallint · llm_score? smallint
  features jsonb                                -- the pre-score feature values (AI spec §7.1.2); null = unknown
  coverage jsonb                                -- [{skill, status: present|partial|missing|unverified, evidence}]
  reasons jsonb · concerns jsonb · source_connectors text[]
  decision CHECK(pending, accepted, rejected, saved) default 'pending'
  decision_reason? · decided_by? · decided_at? · pipeline_entry_id?
  U (run_id, profile_id) · IX (tenant_id, run_id, rank) · IX (tenant_id, candidate_id)

sourcing.score_weights                          -- §7.6 feedback learning
  id PK · tenant_id · job_id? (NULL = tenant default, nightly learning: not built yet) · weights jsonb
  · decisions int (accepts + rejects counted; every 5th compares the two groups) · updated_at
  U (tenant_id, job_id) NULLS NOT DISTINCT

sourcing.explanations                           -- "Explain with AI" for people already in a job (PRD §6.5)
  id PK · tenant_id · job_id (FK tenant) · candidate_id (FK tenant) · status CHECK(pending, done, failed)
  brief_hash? (the brief it was made for; stale when it differs or the profile changed after done_at)
  llm_score? · coverage jsonb · reasons jsonb · concerns jsonb · requested_by? · created_at · done_at?
  U (job_id, candidate_id)
```

---

## 11. `connectors` (§9)

```
connectors.connector_configs                    -- tenant_id NULL = platform default
  id PK · tenant_id? · connector_key · enabled bool · credentials_encrypted bytea? · key_id?
  connector_key CHECK (github, stackexchange, orcid, xray, naukri, indeed, dice)
  -- boards store {account_id, secret} as one encrypted JSON value (not checked until their connector exists)
  last4? · updated_by? · updated_at             -- shown in Settings → Sources; the token never is
  settings jsonb · daily_query_share? int       -- tenant's share of free-tier limits (§9.4)
  U (tenant_id, connector_key) NULLS NOT DISTINCT

connectors.region_connector_map                 -- §9.3; tenant_id NULL = global default
  id PK · tenant_id? · region_code · connector_key · position smallint · weight real
  region_code CHECK ('*' or ISO alpha-2)        -- '*' = any country (fallback when a country has no rows)
  role_family? CHECK (tech, design, research)   -- NULL = base list for the region; set = boost for that role
  -- seeded (0025): IN naukri, xray · US xray, indeed · * xray · * tech github, stackexchange · US tech dice · * research orcid
  -- a workspace's own rows for a (region, role_family) replace the global ones
  U (tenant_id, region_code, role_family, connector_key) NULLS NOT DISTINCT

connectors.connector_health                     -- global, daily
  connector_key · day date · calls int · errors int · avg_latency_ms int · cost numeric(10,4)
  profiles_yielded int · PK (connector_key, day)
```
Connector code, capabilities, cost per call and licence flags are defined **in code** (Arch §7.2), not in the database.

---

## 12. `llm` (§10)

```
llm.llm_calls                                   -- every call; ids, counts and cost only (no prompts or outputs)
  id bigint identity · tenant_id? · task · prompt_version · provider · model
  key_source CHECK(tenant, platform)            -- whose key paid; only platform calls count against the daily cap
  run_id?
  input_tokens int · output_tokens int · cached_tokens int · cost_usd numeric(10,6)
  latency_ms int · cache_hit bool · valid bool · created_at · PK (id)   -- monthly partitions later (§17)
  IX (tenant_id, created_at) · IX (task, created_at)

llm.llm_cache
  key_hash bytea PK                             -- hash(task, model, input[, tenant_id])
  tenant_id?                                    -- set when the task's cache scope is "tenant"; NULL when "global"
  task · model · response jsonb · created_at · expires_at?
  IX (expires_at)

llm.provider_keys                               -- the workspace's own AI provider; without one the platform's Anthropic key is used
  tenant_id · provider CHECK(anthropic, openai, deepseek, openai_compatible)
  key_encrypted? bytea · key_id? · last4?       -- required except for an OpenAI-compatible server
  base_url? (OpenAI-compatible only; private addresses refused outside local development)
  model? (all but Anthropic, whose models come from the task config)
  updated_by · updated_at · PK (tenant_id, provider) · U (tenant_id): one provider per workspace
```
Task configuration lives in YAML in the repository (Arch §8), not in the database.

---

## 13. `taxonomy` (global, read-only to the app)

```
taxonomy.skills           id uuid PK · esco_uri? U · onet_tool? U · preferred_label (English) · kind CHECK(skill, knowledge, tool, language)
                          -- ESCO skills, plus O*NET software tools ESCO lacks (kind tool; skipped when ESCO has the name)
taxonomy.skill_labels     skill_id FK · lang char(2) · label · is_preferred bool · PK (skill_id, lang, label)
                          IX (lower(label) text_pattern_ops) · GIN trgm (lower(label))   -- synonym and fuzzy lookup
taxonomy.skill_relations  parent_id · child_id · kind CHECK(broader, related) · PK (parent_id, child_id, kind)
taxonomy.titles           id uuid PK · esco_uri? U · onet_code? U · preferred_label · seniority_hint?
                          -- ESCO and O*NET occupations are separate rows; matching goes through labels
taxonomy.title_labels     title_id FK · lang · label · is_preferred bool · PK (title_id, lang, label)
                          IX (lower(label) text_pattern_ops) · GIN trgm (lower(label))
                          -- loaded by app.modules.taxonomy.load_esco (ESCO CSVs: en, ar, fr, de, es)
                          -- and load_onet (O*NET 31.1, CC BY 4.0, credited in the UI); upserts, never deletes
taxonomy.companies        id PK · name · normalized_name · domain? · aliases text[] · GIN trgm (normalized_name)
taxonomy.places           geonames_id int PK · name · ascii_name · alt_names text[] · country_code char(2)
                          admin1? · lat · lon · population int · timezone (IANA)
                          search_names ('|name|ascii|alt names|', lower) · GIN trgm (ascii_name, search_names)
                          -- cities ≥ 15,000 people from GeoNames (CC BY 4.0, credited in the UI);
                          -- loaded by app.modules.taxonomy.load_places
taxonomy.taxonomy_versions source CHECK(esco, onet, geonames) · version · loaded_at · PK (source, version)
```
`companies` grows as new companies are found in profiles; it is written by the `shared_writer` role.

---

## 14. `notifications`, `comms`, `compliance`, `integrations`, `analytics`

### 14.1 `notifications` (§5.7)
```
notifications.notifications
  id PK · tenant_id · user_id · type (A.5) · payload jsonb (ids only) · in_app bool · email CHECK(none, pending, sent)
  read_at? · created_at
  IX (tenant_id, user_id, created_at desc) WHERE read_at IS NULL
  -- in_app false = email-only row, hidden from the bell; email pending = waiting for the instant send or the digest

notifications.preferences        tenant_id · user_id · type · in_app bool · email bool · PK (tenant_id, user_id, type)
notifications.tenant_defaults    tenant_id · type · in_app bool · email bool · PK (tenant_id, type)
notifications.user_settings      tenant_id · user_id · email_digest bool · PK (tenant_id, user_id)
  -- choice order: the user's row, then the workspace default, then the built-in default
```

### 14.2 `comms` (§15)
```
comms.mailbox_connections
  id PK · tenant_id · user_id · provider CHECK(google, microsoft, test) · email · tokens_encrypted bytea?
  key_id? · scopes text[] · status CHECK(active, expired, revoked) · created_at · U (tenant_id, user_id)
  -- test = local mailbox that sends through Mailpit; offered only when the app is not on https

comms.email_templates
  id PK · tenant_id · name · subject · body text · visibility CHECK(tenant, private) · owner_id · created_at · updated_at

comms.sequences             id PK · tenant_id · name · owner_id · active bool · created_at
comms.sequence_steps        id PK · tenant_id · sequence_id · position smallint · delay_days smallint · template_id
comms.sequence_enrollments  id PK · tenant_id · sequence_id · candidate_id · job_id? · mailbox_id · enrolled_by
                            status CHECK(active, completed, stopped_reply, stopped_manual, failed)
                            next_step_position? · next_send_at? · IX (next_send_at) WHERE status = 'active'
                            U (tenant_id, candidate_id) WHERE status = 'active'   -- one live sequence per candidate

comms.messages
  id PK · tenant_id · candidate_id · job_id? · mailbox_id? · enrollment_id? · sent_by?
  direction CHECK(outbound, inbound) · provider_message_id? · thread_id? · subject? · body_preview?
  status CHECK(queued, sent, failed, received) · sent_at? · created_at
  IX (tenant_id, candidate_id, created_at desc) · IX (thread_id) · U (tenant_id, mailbox_id, provider_message_id)
  -- writing an outbound message updates bank.candidates.last_contacted_at (clash rule, §6.8)

comms.interviews                                -- booked on the organiser's calendar (§15)
  id PK · tenant_id · candidate_id · job_id · pipeline_entry_id · mailbox_id? · organizer_id
  title · starts_at · ends_at (CHECK > starts_at) · interviewer_ids uuid[] · invite_candidate bool
  meeting CHECK(google_meet, teams, link, in_person, phone) · location_or_link? · notes?
  calendar_event_id? · status CHECK(scheduled, completed, cancelled, no_show) · created_at · updated_at
  IX (tenant_id, candidate_id, starts_at desc) · IX (tenant_id, starts_at) WHERE status = 'scheduled'
  -- candidate and pipeline entry FKs ON DELETE CASCADE; Meet comes from a Google mailbox, Teams from Microsoft

comms.portal_invites                            -- candidate self-service portal (§15): one emailed link
  id PK · tenant_id · candidate_id · job_id · pipeline_entry_id · created_by · token_hash U (sha256)
  expires_at (14 days) · revoked_at? · opened_at? · completed_at? · created_at
  ask_details bool · details_at? · consent_version? (hash of the notice they agreed to)
  assessment_name? · assessment_url? · assessment_at?   -- a pasted link; they say when they've finished
  slot_minutes? · slot_interviewer_ids uuid[] · slot_meeting? · slot_location? · slot_notes? · interview_id? (FK SET NULL)
  CHECK at least one step · U (tenant_id, pipeline_entry_id) WHERE revoked_at IS NULL
  -- candidate and pipeline entry FKs ON DELETE CASCADE; a new invite revokes the old one
  -- the token starts with the tenant id (hex), then 24 random bytes; only its hash is stored
comms.portal_slots          id PK · tenant_id · invite_id (FK CASCADE) · starts_at · U (invite_id, starts_at)
                            -- 1–6 times the recruiter offers; the pick books on the inviter's calendar

comms.assessments                               -- external assessment tools (§15)
  id PK · tenant_id · pipeline_entry_id · provider · external_id · status · score? · report_url? · updated_at
```

### 14.3 `compliance` (§9.5, §7.8)
```
compliance.suppression_list                     -- never re-add these people (shared_table RLS)
  id PK · tenant_id? (NULL = platform-wide) · kind CHECK(email, phone, url) · value_hmac bytea
  reason CHECK(deleted, requested) · created_by? · created_at
  U (tenant_id, kind, value_hmac) NULLS NOT DISTINCT
  -- checked before every manual add, resume, import row and sourcing result (url keys)

compliance.data_requests                        -- the request log; holds no subject details
  id PK · tenant_id · type CHECK(access, export, delete)
  status CHECK(received, verifying, in_progress, completed, rejected)
  received_at · due_at · completed_at? · handled_by?
  -- today an export or delete is logged as completed when an admin runs it from the profile;
  -- subject_hmac and export_file_id come with a request inbox (requests received first)

compliance.retention_policies                   -- not built yet: the nightly purge uses each
                                                -- source's retention_until (see §15)
  tenant_id · target CHECK(non_pipeline_profiles, rejected_candidates, contact_points, files, applications)
  days int · PK (tenant_id, target)

compliance.consents
  id PK · tenant_id · candidate_id · kind CHECK(privacy_notice, ai_notice, outreach)
  version · given_at · channel CHECK(careers, portal, email, import) · withdrawn_at?

compliance.fairness_audits                      -- global; yearly bias audit (§7.8)
  id PK · period_start · period_end · auditor · report_file_id · created_at
```

### 14.4 `integrations` (§15)
```
integrations.api_keys
  id PK · tenant_id · name · prefix (shown) · key_hash U · scopes text[] · created_by
  last_used_at? · revoked_at? · created_at

integrations.webhooks
  id PK · tenant_id · url · secret_encrypted bytea · key_id · events text[] · active bool · created_at

integrations.webhook_deliveries
  id bigint identity PK · tenant_id · webhook_id · outbox_event_id · status CHECK(pending, delivered, failed)
  attempts smallint · next_attempt_at? · last_status_code? · last_error? · created_at
  IX (next_attempt_at) WHERE status = 'pending'
```

### 14.5 `analytics` (§11; rollups refreshed every 5 minutes, Arch §9)
```
analytics.pipeline_daily
  tenant_id · job_id · day date · stage_type · entered int · exited int · in_stage int
  avg_hours_in_stage real · sla_breaches int · PK (tenant_id, job_id, day, stage_type)

analytics.source_daily
  tenant_id · job_id · day · source · added int · advanced int · hired int · PK (tenant_id, job_id, day, source)

analytics.sourcing_daily
  tenant_id · job_id · day · runs int · found int · accepted int · cost numeric(10,4) · bank_hits int
  PK (tenant_id, job_id, day)
```
Event and tenant dashboards add these up over `workspace.event_jobs` and BU/team. Rollups always carry `tenant_id` and RLS.

**Not built yet:** these rollups. The job dashboard and Home read the pipeline tables live (`workspace.entry_histories`, `my_jobs`, `due_entries`, `sourcing.run_stats`) and the `analytics` module works the numbers out; switch to the rollups once a dashboard takes more than a second to load.

---

## 15. Personal data map (drives data requests, retention and security)

| Data | Where | Protection | On a delete request |
|---|---|---|---|
| Name, headline, work history, education, skills | `bank.profiles` + child tables | RLS; name removed from LLM/embedding input | Delete the profile rows (cascade); delete the linked candidate rows |
| Email, phone | `bank.contact_points` | Encrypted (AES-256-GCM) + HMAC | Delete; add the HMAC to the suppression list |
| Raw source payloads | `bank.source_records.raw` | RLS; deleted at `retention_until` | Delete |
| Resumes and files | `core.files` + object storage | Signed URLs, tenant path prefix | Delete the object and the row |
| Resume parse results | `intake.resume_parses.extracted`, `contacts_encrypted` | RLS; contacts encrypted and cleared once the candidate exists | Delete the parse rows for the file or candidate |
| Imported rows waiting on a duplicate decision | `intake.import_rows.data_encrypted` | Whole row encrypted (AES-256-GCM); RLS | Delete the rows for the candidate |
| Change history (old and new values) | `bank.candidate_changes` | RLS; email/phone values encrypted | Delete the rows for the candidate |
| Notes, scorecards, messages | `workspace.notes`, `workspace.scorecards`, `comms.messages` | RLS | Delete |
| Sequence enrollments | `comms.sequence_enrollments` | RLS | Deleted with the candidate (cascade) |
| Interviews (title, time, notes) | `comms.interviews` | RLS; included in the export | Deleted with the candidate (cascade); the events stay in the organisers' calendars |
| Portal invites (link hash, consent version, step times) | `comms.portal_invites`, `comms.portal_slots` | RLS; only the link's hash is stored; included in the export | Deleted with the candidate (cascade) |
| Connected mailbox (address, OAuth tokens) | `comms.mailbox_connections` | Tokens encrypted (AES-256-GCM); cleared on disconnect | Disconnect: status revoked, tokens cleared |
| Applications and answers | `careers.applications` | RLS; included in the export | Delete |
| Notifications about a candidate | `notifications.notifications.payload` | RLS; ids only (names looked up when shown) | Delete the rows that name the candidate |
| Sourcing matches | `sourcing.matches` | RLS | Delete the rows (the run keeps counts only) |
| User accounts | `identity.users` | Argon2 password hashes | Deactivate; anonymise the name and email after the retention period |
| Member location and timezone | `identity.memberships.place_id`, `timezone` | RLS | Clear both |
| Sign-in sessions | `identity.sessions` (ip, user agent) | Token stored as a hash; expire after 14 days | Delete the user's sessions |
| Audit log | `identity.audit_log` | Insert-only; no personal data in `metadata` | Kept (legal basis: security record); actor ids only |
| Workspace AI key | `llm.provider_keys` | Encrypted (AES-256-GCM); last 4 characters shown; admins can reveal it, each reveal audited | Delete with the workspace |
| LLM cache and call log | `llm.llm_calls`, `llm.llm_cache` | No personal data in the call log; cache entries expire | Delete cache entries keyed to the profile's inputs |

The `compliance` module runs each delete through the owning module's service (Arch §9), then clears the search indexes and Redis keys. A common-bank profile is not deleted by a workspace: only its link to the workspace goes, and the person's links are blocked for that workspace.

**Retention purge (nightly, Celery beat):** sourced candidates (origin `sourcing`) whose profile the workspace owns, whose every source record is past `retention_until`, and who are in no pipeline or talent pool are deleted (not blocked). For everyone else, `source_records.raw` past `retention_until` is cleared; the connector, URL and date stay as the record of source and legal basis.

---

## 16. Cross-module foreign keys (to drop if a module becomes a separate service)

| From | To |
|---|---|
| `workspace.pipeline_entries.candidate_id` | `bank.candidates` |
| `workspace.pipeline_entries.match_id` | `sourcing.matches` |
| `workspace.jobs.title_id`, `job_skills.skill_id`, `job_locations.place_id` | `taxonomy.*` |
| `bank.*.skill_id / title_id / company_id / place_id` | `taxonomy.*` |
| `sourcing.matches.profile_id` | `bank.profiles` |
| `sourcing.matches.pipeline_entry_id` | `workspace.pipeline_entries` |
| `careers.applications.candidate_id / pipeline_entry_id` | `bank.candidates` / `workspace.pipeline_entries` |
| Every `tenant_id`, `*_by`, `owner_id`, `user_id` | `identity.tenants` / `identity.users` |
| `identity.memberships.place_id` | `taxonomy.places` |
| `workspace.processes.bu_id / team_id / owner_id` | `identity.business_units` / `identity.teams` / `identity.memberships` |
| Every `*_file_id` | `core.files` |

---

## 17. Growth and maintenance

| Table | Expected size | Plan |
|---|---|---|
| `bank.profiles` + children | Millions to 50M (§13) | HNSW and GIN indexes; move search to OpenSearch at the Arch §13 trigger. The table stays the source of truth. |
| `identity.audit_log`, `llm.llm_calls` | Large, append-only | Monthly partitions; old partitions moved to cheap storage after the retention period. |
| `sourcing.run_events` | Large, short-lived | Deleted after 90 days by a nightly job. |
| `core.outbox_events` | Constant churn | Dispatched rows deleted after 7 days. |
| `workspace.stage_moves` | Medium | Partition by year if it passes 100M rows. |

**Migration rules:** every change is backward compatible with the running code (add, backfill, switch, then remove). Every new tenant table must ship with its RLS policy in the same migration; the CI check (Arch §5.2) fails otherwise.

---

## Appendix A. Enumerations

**A.1 Stage types:** `sourced`, `screening`, `assessment`, `interview`, `offer`, `hired`, `rejected`, `custom`. `pipeline_entries.outcome` follows the stage type: `hired` → hired, `rejected` → rejected, anything else → active (unless withdrawn).

**A.2 Status categories:** `not_started`, `in_progress`, `completed`, `failed_dropped`.

**A.3 Candidate sources:** `manual`, `resume`, `excel`, `bank`, `sourcing`, `careers`, `job_board`, `referral`, `api`, `ats_import`.

**A.4 Job statuses:** `draft`, `open`, `on_hold`, `closed_filled`, `closed_cancelled`.

**A.5 Notification types (§5.7):** `run_finished`, `import_finished`, `mention`, `candidate_moved`, `sla_breached`, `quota_80`, `quota_100`, `new_applicant`, `candidate_clash`, `candidate_replied`, `portal_step`.

**A.6 Permissions** (stored in `identity.roles.permissions`; defaults follow the table in PRD §3.2):

| Permission | Meaning |
|---|---|
| `users.manage`, `roles.manage`, `billing.manage` | Tenant administration |
| `bu.manage`, `teams.manage` | Organisation structure |
| `processes.edit`, `events.edit`, `jobs.edit` | Workspace setup |
| `sourcing.run` | Trigger sourcing runs |
| `pipeline.move`, `feedback.give` | Move candidates; notes and scorecards |
| `candidates.view`, `dashboards.view` | Viewing |
| `contacts.view`, `salary.view` | Sensitive fields (Hiring Manager default: off, §3.2) |
| `data.export` | Exports |
| `audit.view` | Audit log screen (§5.6) |
| `careers.manage`, `integrations.manage`, `comms.send` | Careers page, integrations, emailing candidates |

---

## Assumptions to confirm
1. The proposed architecture decisions it relies on (ADR-003 Postgres for search, ADR-004 RLS, ADR-007 contact encryption) are accepted.
2. Embedding dimension **1024** is a placeholder until the embedding model is chosen in the AI spec.
3. Built-in roles are **copied per tenant**, so each tenant can customise them (including Hiring Manager access) without affecting others.
4. System process templates live in code and are copied into a tenant when used.
