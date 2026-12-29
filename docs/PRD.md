# Smart Source — Product Requirements Document (PRD)

| Field | Value |
|---|---|
| Product | Smart Source (temporary name): an AI sourcing agent with a light ATS (applicant tracking system) |
| Domain | Recruitment technology |
| Document status | Draft v0.3, for review |
| Date | 2026-12-26 |
| Decisions so far | Hybrid data sourcing · Tech stack chosen later (separate architecture doc) · Works with any LLM provider · One PRD, full scope, no phases · Web app for desktop, tablet (iPad) and mobile browsers · Shared public-profile index across tenants · Resume and JD languages: English, Hindi, Arabic, French, German, Spanish · Launch regions: India and US · Contact details fetched during sourcing, shown after accept · Free data sources only at launch (no paid providers) · Hiring manager access customised per tenant |

---

## 1. Summary

Smart Source lets recruiters describe a role (a job description plus structured fields such as title, experience, location, and the platforms to search) and get back a **ranked, explained list of matching candidates**. It does this in two ways:

1. **Internal search**: it searches the organisation's own, growing **Talent Bank** first. This is cheap and fast, and it improves over time.
2. **External search**: it then searches outside sources (licensed data APIs, public web search, public developer platforms), chosen for the job's region. It adds every new profile to the Talent Bank so later searches cost less.

Around the sourcing engine sits a multi-tenant hiring workspace: tenants, users, teams, business units (BUs), jobs, **Events** (Super Packages that group jobs), configurable **Recruitment Processes** (stages → statuses), candidate intake (manual, resume, Excel), filters and dashboards.

**Product principles, in priority order:**
1. **Result quality comes first.** Every match is explained, can be checked, and is ranked against stated requirements.
2. **Cost and token discipline.** Deterministic code first, retrieval second, the LLM last. The LLM never runs on work that cheaper methods can do.
3. **Excellent UX.** Few clicks to value, with sensible defaults everywhere.
4. **Built to grow.** Clear module boundaries, so any part can scale or be swapped later.

---

## 2. Goals and non-goals

### 2.1 Goals
- G1: A recruiter goes from "new job" to a ranked shortlist in **under 5 minutes** of their own time.
- G2: At least 70% of shortlisted candidates rated "relevant" by recruiters (see §14 metrics).
- G3: Average **external sourcing cost per run** falls month over month as the Talent Bank grows (bank hit rate goes up).
- G4: Complete tenant isolation: no tenant can ever see another tenant's private data.
- G5: Recruiters can model *any* hiring workflow without help from engineering.

### 2.2 Non-goals
- Native iOS or Android apps. The web app works fully in desktop, tablet and mobile browsers (§12.1).
- Payroll, HRIS, or post-onboarding employee management.
- Scraping platforms whose terms forbid it (for example, LinkedIn logged-in scraping). See §9.6.
- A built-in video interviewing or assessment engine. Integrations with such tools are in scope (§15).

---

## 3. Users and roles

### 3.1 Personas
| Persona | Needs |
|---|---|
| **Recruiter / Sourcer** | Find good candidates fast, move them through stages, avoid duplicate work. |
| **Hiring Manager** | Review shortlists, give feedback, see pipeline status for their jobs. |
| **Recruitment Lead / TA Head** | Run events and drives, oversee teams, see funnel and productivity dashboards. |
| **Tenant Admin** | Manage users, teams, BUs, roles, processes, integrations, usage and billing. |
| **Platform Super Admin** (us, the platform owner) | Onboard tenants, set plans and quotas, monitor cost and health. Edit any tenant's roles, including Tenant admin. Turn shared-index access on or off per tenant, and the only one who can browse the shared index (§8.2). Can open any tenant and see its data (§5.1). |

### 3.2 Role-based access control (RBAC)
Built-in roles (tenants can clone them and create custom roles):

| Permission area | Tenant Admin | Recruitment Lead | Recruiter | Hiring Manager | Viewer |
|---|---|---|---|---|---|
| Manage users, roles, billing | ✅ | — | — | — | — |
| Manage BUs and teams | ✅ | ✅ (own BU) | — | — | — |
| Create and edit recruitment processes | ✅ | ✅ | ✅ (own) | — | — |
| Create and edit events | ✅ | ✅ | ✅ | — | — |
| Create and edit jobs | ✅ | ✅ | ✅ | — | — |
| Trigger sourcing | ✅ | ✅ | ✅ | — | — |
| Move candidates through stages | ✅ | ✅ | ✅ | ✅ (assigned jobs) | — |
| View candidates and dashboards | ✅ | ✅ | ✅ | ✅ (assigned jobs) | ✅ |
| Export data | ✅ | ✅ | configurable | — | — |
| View audit log | ✅ | — | — | — | — |

**Hiring Manager access is customised per tenant:** the tenant admin chooses which jobs they see (assigned jobs by default), which candidate fields they see (contact details and salary hidden by default), and which actions they can take (move stages, give feedback, view dashboards, trigger sourcing). The ticks in the table above are the defaults.

**Data scope:** permissions combine with **scope**: Tenant → BU → Team → Owned/Assigned. For example, a Recruiter in Team A sees Team A's jobs plus jobs shared with them.

---

## 4. Glossary

| Term | Meaning |
|---|---|
| **Tenant** | A client organisation. The unit of data isolation and billing. |
| **BU (Business Unit)** | An organisational division inside a tenant, such as "Engineering India" or "Sales EMEA". |
| **Team** | A group of users inside a tenant (it may be linked to a BU) that shares ownership of jobs and events. |
| **Job / Requirement** | A role to fill: JD, structured criteria, process, team, BU. |
| **Event / Super Package** | A container that groups many jobs, such as "Bangalore Hiring Drive Q1" or "Campus 2027", with a single combined view. |
| **Recruitment Process** | A reusable template of ordered **Stages**. Each stage has **Statuses (steps)**. |
| **Stage** | A pipeline phase, such as Registration, Assessment, Interview, HR Interview, Offer, Onboarding. |
| **Status** | A state inside a stage, such as Registration → Pending / Invited / Completed. |
| **Talent Bank** | The searchable store of candidate profiles: the tenant's private bank plus the shared public-profile index (see §8.2). |
| **Sourcing Run** | One execution of the sourcing agent for one job. |
| **Match** | A candidate returned by a sourcing run, with a score, explanation and evidence. |
| **Pipeline candidate** | A candidate attached to a job and placed at a stage and status. |

---

## 5. Multi-tenancy and organisation structure

### 5.1 Tenant isolation (hard requirement)
- Every tenant-owned record carries a `tenant_id`. The database enforces isolation (for example, row-level security), not only the application code.
- Every API request resolves its tenant from the authenticated session. A request can never accept a tenant id from the client.
- File storage (resumes, uploads) uses tenant-prefixed paths with signed, short-lived URLs.
- Search indexes (keyword and vector) are filtered by tenant on *every* query. The query layer enforces the filter, not callers.
- Background jobs carry tenant context. Workers refuse to run a job without it.
- Logs and analytics never mix tenant personal data.
- **Platform admin access:** a platform admin can open any tenant (one tenant at a time, like switching workspace) and see and change its data with tenant-admin rights. A banner shows they are in as platform admin; every action, including each candidate or contact viewed, is written to that tenant's audit log, which the tenant admin can read. Customer terms (DPA) must say the platform owner has this access.
- **Upgrade path:** the design allows moving large or enterprise tenants to a dedicated schema or database later, without changing application code.

### 5.2 Tenant lifecycle
- The platform super admin creates a tenant, sets its plan, quotas (sourcing runs, external profile credits, seats) and region, and turns access to the shared public index (§8.2) on or off.
- First tenant admin invite → onboarding wizard: company profile, BUs, invite users, pick or create a default recruitment process, choose default sourcing platforms per region.
- Tenant settings: branding (logo, and one of **5 brand colour themes**; the default theme loads when none is chosen; the tenant admin can change it at any time and it applies to every user in the tenant and to the careers page; see DESIGN_SYSTEM §2.7), default currency and timezone, data retention policy, enabled data sources, SSO.

### 5.3 Users
- Invite by email (single or bulk via CSV). Sign in with email + password or magic link; Google and Microsoft SSO; SAML/OIDC.
- A user normally belongs to one tenant. In **agency mode**, one user can belong to several client tenants and switch between them; each tenant's data stays isolated.
- Deactivating a user keeps their data and lets an admin reassign ownership.

### 5.4 Teams
- Any user with permission can create a team, name it, add members, optionally link a BU, and set a team lead.
- Jobs and events can be owned by a team; all team members get access.
- A user can be in many teams.

### 5.5 Business Units
- Admins and leads define BUs, which can be nested one level (BU → Sub-BU).
- Each job belongs to one BU. BUs drive dashboard slicing and data scope.

### 5.6 Audit log screen
- Tenant admins see a log of every sensitive action (the list in §13 Security) plus sign-ins, settings changes, role changes, process edits and sourcing runs. Credit spend is visible to the platform admin only.
- Filter by user, action, object (job, candidate, process) and date; export to CSV.
- Nobody in the tenant can edit or delete entries. Platform support access (§5.1) is logged here too, so the tenant sees it.
- Entries are kept for at least 1 year (longer if the tenant's retention policy says so).

### 5.7 Notifications and preferences
- **Events that notify:** sourcing run finished; import or resume parsing finished; @mention; candidate moved on a job I own; SLA breached; quota at 80% and 100%; new applicant (§6.7); candidate clash (§6.8).
- **Channels:** in-app (bell, works on phone, tablet and desktop) and email.
- **Each user** turns each event on or off per channel, and can choose a daily email digest instead of instant emails.
- **Tenant admins** set the defaults for new users.

---

## 6. Hiring workspace

### 6.1 Jobs (requirements)
**Fields:**

| Field | Type | Required | Notes |
|---|---|---|---|
| Job title | text | ✅ | Normalised in the background to a standard title taxonomy. |
| Job description | rich text / paste / upload (PDF, DOCX) | ✅ | Parsed into structured criteria (§7.2). |
| Experience range | min–max years | ✅ | |
| Location(s) | one or more cities / countries + work mode (onsite, hybrid, remote) | ✅ | Drives which sources are chosen (§9.3). |
| Sourcing platforms | multi-select, pre-filled from location | ✅ | The user can override. |
| Additional instructions | free text | — | Examples: "prefer product companies", "avoid candidates from X", "must have notice period < 30 days". |
| Must-have skills / Nice-to-have skills | tags | — | Auto-suggested from the JD; the user confirms. |
| Education, certifications | tags | — | |
| Salary range, currency | number | — | Optional, private by default. |
| Openings (headcount) | number | ✅ default 1 | |
| BU, Team, Owner, Hiring manager(s) | refs | ✅ BU | |
| Recruitment process | ref | ✅ | Pick an existing process or create one inline. |
| Event(s) | refs | — | A job can belong to zero or more events. |
| Status | Draft / Open / On hold / Closed-filled / Closed-cancelled | ✅ | |
| Target date | date | — | |

**Behaviour:**
- **Smart create:** paste a JD → the system pre-fills title, experience, location, skills, and suggests platforms. The user reviews and saves. One LLM call, cached by a hash of the JD content.
- Duplicate a job; create from a template; bulk-create jobs from Excel.
- The job page has tabs: **Overview · Pipeline (Kanban/List) · Sourcing · Candidates · Dashboard · Activity**.
- A prominent **"Source candidates"** button on every job (§7).

### 6.2 Events / Super Packages
- Create an event with: name, description, type (Hiring drive, Campus, Location, Project, Custom), location(s), date range, owner/team, BU(s).
- Add existing jobs or create jobs inside the event. A job can belong to several events.
- **Single-place view:** every job in the event, with combined pipeline counts per stage, a candidate list across jobs (with a job column), combined filters, and an event dashboard.
- **Bulk actions:** trigger sourcing for every open job in the event (with a cost estimate before confirming); bulk-move candidates; export.
- Optional event-level recruitment process applied as the default to new jobs in the event.

### 6.3 Recruitment Processes (configurable workflow)
- **Process** = name + description + ordered list of **Stages**. It is reusable across many jobs and can be shared at Tenant, BU, or Team level, or kept private.
- **Stage** fields: name, order, type (`Sourced`, `Screening`, `Assessment`, `Interview`, `Offer`, `Hired`, `Rejected`, `Custom`), colour, an optional SLA (days in stage), and an optional auto-action (for example, send an email on entry).
- **Status (step)** fields inside a stage: name, order, category (`Not started`, `In progress`, `Completed`, `Failed/Dropped`), and an is-default flag.
  - Example: *Registration* → Pending (default), Invited, Completed, Dropped.
- The stage *type* and status *category* are fixed system values that give consistent analytics across fully custom processes. Users name things freely, and dashboards still work.
- **System templates** to start from: "Standard Tech Hiring", "Campus Hiring", "Volume / BPO Hiring", "Executive Search".
- Build processes in a drag-and-drop editor (reorder stages and statuses, add or remove, preview).
- **Editing a process that jobs already use:** adding stages and statuses is always allowed. Removing one that has candidates in it requires choosing where those candidates move. A change shows its impact ("affects 12 jobs, 340 candidates") before saving. Processes are versioned.
- **Process status** (shown on each process, with a filter): **In use** (at least one job uses it), **Not used yet** (no job uses it), **Archived** (kept for the record; new jobs can't pick it, jobs already on it carry on, and it can't be edited until restored). Archiving never deletes; it can be undone and restored.
- **History:** each process shows who changed what and when: created, renamed, description or sharing changed, stages added, removed, changed or reordered (with the version it made), archived and restored.
- **Jobs tab:** each process lists the jobs that use it, with their status.
- **Transitions:** any stage to any stage by default. Optional rules restrict transitions.
- Every move is recorded: who, when, from → to, and an optional reason or note. Rejection reasons are a configurable list.

### 6.4 Adding candidates to a job
| Method | Details |
|---|---|
| **Manual** | Form: name, email, phone, current title or company, location, experience, profile links (LinkedIn, a website or any public profile; the type is detected from the address), tags, notes, resume attachment. |
| **Resume upload** | Single or drag-and-drop bulk (PDF, DOCX, images through OCR). Parsing runs in the background (§8.4) and shows a review screen for low-confidence fields. |
| **Excel / CSV bulk** | Download a template, or upload any sheet and **map columns** (auto-suggested and remembered per tenant). Validation preview with per-row errors; import the valid rows and download a file of the failed rows. Import into a job, an event (one job for every row, or a Job column that names one of the event's jobs) or the talent bank. |
| **From the Talent Bank** | Search the bank and add to a job in one click. |
| **From a sourcing run** | Accept selected or all matches (§7.5). |
| **Inbound applications** | From the careers page, job boards and referral links (§6.7). |

- **Deduplication on every intake:** match on email, phone, profile URL, then fuzzy name + company + location. Show "possible duplicate: merge or keep separate". The system never creates silent duplicates.
  - **Duplicate rules are set per workspace** (Settings → Duplicates): a list of rules, each a set of details that must all match (email, phone, profile link, similar name, company, location; each rule includes one of the first four). Default: email; phone; profile link; name + company; name + location. Admins accept the risk: loose rules mark different people as the same, and dropping email or phone lets the same person in twice.
  - **Imported duplicates wait for a person.** A sheet row that matches someone is held in a review window (now vs. in the sheet). Approve replaces their details with the sheet's non-empty values and adds them to the job; skip leaves them as they are. The candidate's history shows each old and new value, and approve can be undone.
- A candidate can be in many jobs at once; each job has its own stage and status. The candidate profile shows all of them.
- New candidates land in the job's first stage at its default status (configurable).

### 6.5 Candidate profile
- Header: name, headline, current role, location, experience, contact (shown according to permissions), source badges.
- Tabs: **Overview** (AI summary, skills with evidence, career timeline, education), **Jobs** (all pipelines), **Activity** (stage moves, notes, uploads), **Files** (resumes, versions), **Match insight** (for a job: score breakdown and reasons).
- Notes with @mentions, tags, star ratings, and feedback forms and structured scorecards per stage.
- Profile freshness indicator ("last refreshed 4 months ago") with a refresh action that uses credits.

### 6.6 Filters and search (job, event, bank)
- Instant filters: stage, status, source, match score range, experience, location, current company, skills (AND/OR), tags, notice period, added date, owner, last activity.
- Keyword search across name, title, company, and skills.
- **Natural-language filter**: "Java devs in Pune with 5+ years who passed assessment" → turned into structured filters (one small LLM call, cached).
- Saved views per user, which can be shared with a team.
- Kanban and table views; column picker; bulk select → move stage, add tag, export, add to another job.

### 6.7 Inbound applicants: careers page, job posting, referrals
- **Careers page:** each tenant gets a branded careers page (logo and brand theme from tenant settings) listing the jobs it marks as public. It is available at a tenant web address and as a widget the tenant can embed in its own site. It works on phone, tablet and desktop.
- **Apply form:** name, email, phone, resume upload, optional questions set per job, and a consent checkbox linked to the tenant's privacy notice. No sign-up is needed to apply.
- **Job posting:** publish a job to job boards through the connector framework (§9.2), where a board offers a posting API, using the tenant's own credentials. Jobs are also published as a job feed with structured data so search engines can list them.
- **Referrals:** every job has a referral link that any tenant user can share. The referrer's name and email are captured with the application.
- **What happens to an application:** it is deduplicated (§6.4), the resume is parsed (§8.4), and the candidate is added to the tenant's private bank and to the job's first stage, tagged with its source (Careers page, a named job board, or Referral + referrer).
- **Ranking applicants:** applicants are scored against the job brief with the same scoring as sourcing (§7.3 Stages E–F, no external search), so recruiters see the best fits first. The fairness rules in §7.8 apply.

### 6.8 Candidate ownership and clash rules
- Every candidate in the tenant's bank has an **owner**: the user who added or accepted them. The owner can transfer ownership; admins can reassign it (§5.3).
- **Clash warning:** when a user opens, adds or accepts a candidate who is active in another job's pipeline (any stage that is not Hired or Rejected), the system shows who is working them: "Active in 2 jobs: Backend Engineer (Interview, owner Priya), Data Engineer (Screening, owner Ali). Last contacted 3 days ago." Sourcing results show the same badge.
- **Contact rule (tenant setting):** *Warn* (default): the user can go ahead after seeing the warning. *Block*: outreach from a second job is blocked for a set number of days after the last contact, unless the candidate's owner approves.
- Clash checks only look inside the same tenant. In agency mode (§5.3), a candidate's activity at one client tenant is never shown to another (G4).

---

## 7. The AI Sourcing Agent

### 7.1 User flow
1. The recruiter clicks **Source candidates** on a job (or on an event for all its jobs).
2. **Review the brief** (pre-filled, editable): parsed must-haves, nice-to-haves, experience, locations, platforms, extra instructions, the number of candidates wanted (default 50), and the search depth (*Bank only* / *Standard* / *Deep*).
3. **Confirm:** the run is confirmed before it starts. The cost estimate ("estimated ~N external credits", AI usage) is shown **only to the platform admin**; tenant users never see costs.
4. Run in the background, with live progress: *Searching Talent Bank → found 32 → searching external sources → 120 raw → deduplicated 85 → scored → top 50 ready*. Results stream in as they are scored. The user can leave the page and gets a notification when it finishes.
5. **Results screen:** a ranked list showing match score, a one-line "why", must-have coverage chips (✅/⚠️/❌), source badges (Bank / External + platform), and a freshness date. On desktop, selecting a candidate opens a **split review** panel beside the list with the full explanation and evidence (tablet: side sheet; phone: full page).
6. Actions per candidate or in bulk: **Accept → added to the job pipeline** in the first stage automatically (no manual tagging), **Reject** with a quick reason, **Save to bank only**, **Open profile**.
7. **Accept all** / **Accept top N** / **Accept all above score X**.
8. Feedback (accept or reject, with reasons) is stored and used to rerank the rest of the list right away and to improve later runs (§7.6).
9. **"Find more"** continues the same run with deeper or wider queries, without repeating candidates already seen.

### 7.2 Understanding the job description (structured brief)
One LLM call per new or changed JD (cached by content hash) produces a strict JSON brief:
- normalised title plus alternative titles (for example, "SDE II" ≈ "Software Engineer II" ≈ "Backend Engineer")
- must-have and nice-to-have skills, with synonyms and related skills
- seniority, experience range, relevant domains and industries
- target companies or company types (if implied) and exclusions
- location plus nearby cities and remote eligibility
- hard filters (rules a candidate must pass) and soft preferences (they only affect ranking), taken from the additional instructions

The recruiter can edit the brief. **The edited brief, not the raw JD, drives everything after this step.** This keeps runs deterministic, lets them be checked, and lets them be repeated cheaply.

### 7.3 Sourcing pipeline (cost-optimised funnel)
The governing rule: **cheap, deterministic steps narrow the set; expensive LLM steps only touch the final shortlist.**

```
[Brief]
   │
   ▼
Stage A — Talent Bank retrieval            (cost ≈ 0, no LLM)
   hybrid search: keyword (BM25) + vector similarity + structured filters
   → top K_bank candidates
   │
   ▼
Stage B — Decide whether external search is needed
   if bank results ≥ requested count at high confidence → skip external (unless "Deep")
   │
   ▼
Stage C — External search                  (cost = API credits; capped per run)
   region-aware source selection (§9.3)
   query generation: boolean and X-ray strings built from the brief
     (template-based; an LLM is used only to expand synonyms, and that result is cached)
   providers queried in parallel, cheapest first, stopping once the target is reached
   │
   ▼
Stage D — Normalise, deduplicate, store    (no LLM where possible)
   map to the canonical profile schema; entity resolution against the bank
   new profiles → added to the bank (embeddings computed once)
   │
   ▼
Stage E — Deterministic pre-scoring        (no LLM)
   hard filters (location, experience, exclusions) → drop
   feature score: skill overlap (with synonyms), title similarity, seniority fit,
   vector similarity, recency, domain match
   → keep top N × 2
   │
   ▼
Stage F — LLM rerank and explain           (small or cheap model, batched)
   compact profile summaries (pre-computed, about 150–300 tokens each) + brief
   → score 0–100, must-have coverage, a one-line reason, red flags
   strict JSON output; the brief is placed in a cached prompt prefix
   │
   ▼
Stage G — Optional deep review             (stronger model, top ~10 only, "Deep" mode)
   │
   ▼
[Ranked, explained results]
```

### 7.4 Scoring and explainability
- The **final score** blends the deterministic feature score and the LLM judgement (weights are configurable; the default is 40/60).
- Every result shows: **must-have coverage** (each skill: present / partial / missing, *with the evidence snippet* from the profile), experience fit, location fit, the top 3 reasons, and any concerns (for example, "frequent job changes", "no evidence of Kubernetes").
- **Grounding rule:** the LLM may only cite facts present in the profile data. Claims without evidence are removed when the output is validated. No made-up candidates or facts, ever: every result traces back to a source record.
- Each result shows the source and the date its data was last updated.

### 7.5 Accepting results
- Accepted candidates are attached to the job in the process's first stage (or a configured "Sourced" stage), at its default status, tagged `source=AI Sourcing Run #id`.
- Bulk accept is one action that runs as a single transaction, and it can be undone for 10 seconds.
- Anything already in the job's pipeline shows as "Already in pipeline" and is never added twice.

### 7.6 Learning from feedback (no model training needed)
- Accept and reject signals per job update the weights of the remaining candidates (for example, rejects for "too junior" raise the seniority weight) and rerank immediately. This is computed locally, with no LLM call.
- Tenant-level learning: learn which features predict "accepted" and "hired" for this tenant and adjust its default weights.
- Quality evaluation set (internal): labelled JD → candidate relevance pairs, used to regression-test ranking changes before release.

### 7.7 Run controls and safety
- Each run has caps on external credits, LLM tokens, and wall-clock time. Tenant-level daily and monthly quotas.
- Runs can be paused, resumed, and cancelled. Partial results are kept.
- Every run is stored (its brief, sources queried, counts at each stage, cost) and can be audited.

### 7.8 Fair and compliant AI ranking
Recruiting AI is "high-risk" under the EU AI Act, and NYC Local Law 144 requires bias audits of automated hiring tools. These rules apply to sourcing results (§7) and applicant ranking (§6.7).
- **Protected attributes never affect a score:** gender, age or date of birth, photo, name, marital status, religion, ethnicity, nationality and disability. They are removed from the compact profile summary sent to the LLM, and the deterministic scorer does not use them. Graduation years are not scored either, because they reveal age; years of experience are used instead.
- **Discriminatory instructions are refused:** if a JD or the additional instructions ask for a protected attribute (for example, "under 30" or "male only"), the brief (§7.2) flags it and does not turn it into a filter, and the user is told why.
- **A human always decides:** the AI only ranks and explains. It never rejects a candidate or moves them between stages on its own. Every accept or reject is made by a user.
- **Records:** every run keeps its inputs, model versions, scores and the user decisions (§7.7), for the retention period in §9.5.
- **Notice to candidates:** candidates are told that AI helps rank them wherever the law requires it (privacy notice, apply form, candidate portal).
- **Testing:** the evaluation set (§7.6) includes swap tests: the same profile with a different name or gender must get a score within 2 points. A ranking change that fails this does not ship.
- **Bias audit:** a yearly independent audit of selection rates; tenants can download the summary where the law requires publishing it.

---

## 8. Talent Bank

### 8.1 Purpose
A store of candidates that grows with every sourcing run, upload, and import, so each new search is **faster, cheaper, and better**. Users can also search it directly, as a standalone feature.

### 8.2 Data ownership model (confirmed)
| Layer | Contents | Visibility |
|---|---|---|
| **Tenant Private Bank** | Candidates added by the tenant (manual, resume, Excel, applied, accepted from sourcing), plus their notes, stages, and contact details obtained by the tenant | That tenant only |
| **Shared Public Index** (the common talent bank) | Profiles found from *public or licensed* external sources (public professional data only: name, headline, experience, skills, public links), only where the source licence allows sharing. A tenant's own candidates never go in. | Only the platform super admin can browse it. Tenants never see it as a page: the sourcing runs of tenants the platform admin has given access (a per-tenant switch, off by default) pull matches from it, and a match a recruiter keeps becomes a candidate in their private bank. Tenant notes and pipeline data stay private. |

**Why:** the shared index is the main way to save cost. A profile fetched once serves every tenant, so total spend on external APIs drops sharply as usage grows. Whether this is allowed depends on the data provider's licence terms. The design supports per-provider flags such as "can't be shared across tenants" or "must be refreshed after N days".

### 8.3 Profile schema (canonical)
Identity (name, emails, phones, profile URLs, each tagged with its source) · headline · location (normalised geo) · total experience · work history (company, normalised company id, title, normalised title, dates, description) · education · skills (normalised to a skill taxonomy with synonyms and proficiency evidence) · certifications · languages · links · source provenance per field · `last_refreshed_at` · consent and legal-basis fields · pre-computed: summary (short, used in LLM prompts), embedding(s), feature vector.

### 8.4 Ingestion and enrichment
- **Resume parsing:** deterministic text extraction first (PDF/DOCX → text), then section detection and rule-based extraction for email, phone, links, and dates. The LLM is used only to structure the remaining fields, with the cheapest capable model. Results are cached by file hash.
- **Normalisation:** title taxonomy, skill taxonomy (synonyms, parent-child, such as "React" → "Frontend"), company resolution, location geocoding.
- **Entity resolution and merging:** deterministic keys (email, phone, URL), then probabilistic matching. Merge history is kept and merges can be undone.
- **Embeddings:** computed once when a profile is created or changes materially. A cheap embedding model, with the choice configurable.
- **Languages:** resumes and JDs in any supported language are parsed (OCR handles right-to-left scripts such as Arabic). The language is detected, the original text is kept, and skills and titles are mapped to the same taxonomy as English, so a French resume matches an English JD. Embeddings use a multilingual model. Evidence snippets are shown in the original language; an English translation is produced only when the user asks for it, and cached. Supported languages at launch: English, Hindi, Arabic, French, German and Spanish.
- **Freshness:** profiles older than a configurable age are flagged. They are refreshed only when needed (when they reach a shortlist), never in bulk on a schedule by default.

### 8.5 Talent Bank search
- Hybrid search (keyword + semantic + filters) with the same filter set as §6.6.
- "Find similar candidates" from any profile (vector neighbours, no LLM).
- Add to job or event, tag, and create saved searches and talent pools, with alerts when new matching profiles arrive. Alerts show in the app first (a "new" count on each saved search and on Candidates in the menu); the bell, email and digests come with notifications.

---

## 9. External data sources

### 9.1 Source types (hybrid approach)
**At launch we use free sources only.** No paid data provider is chosen yet. Licensed providers plug into the connector framework (§9.2) later with no other changes.

| Type | Examples (to be finalised by evaluation) | Notes |
|---|---|---|
| Licensed people-data APIs | People Data Labs, Apollo, Coresignal, Lusha, ContactOut, and similar | Best structured data; paid per record or per credit. **Not enabled at launch.** |
| Web search (X-ray) | The Brave Search API (an official API with its own index; Google's Custom Search API closes on 1 Jan 2027 and Bing's was retired in 2025), on the workspace's own key, running queries like `site:linkedin.com/in "java" "pune"` | Finds public profile URLs and snippets. Uses the free tiers of search APIs, which have daily limits (to be checked in the provider evaluation). We store only what the snippet and the terms allow. |
| Public developer and professional platforms | GitHub API, Stack Exchange API, ORCID, Kaggle, Behance, Dribbble, Google Scholar, and similar | Free or cheap; the main external source at launch. Strong signals for technical and creative roles. |
| Regional job and resume boards | Naukri (India), Indeed, Seek (ANZ), StepStone (EU), Bayt (MENA), and similar | **Only through official partner or employer APIs and the tenant's own account credentials** (the tenant pays the board, not us). Each one is a plugin connector. |
| Tenant-owned sources (incl. inbound applicants, §6.7) | Their ATS export, career site applicants, referrals, email inbox | Feed the tenant's private bank. Free, and at launch the main source of contact details. |

**Effect of free-only sources on results:**
- **Strong:** tech, design and research roles, where GitHub, Stack Exchange, Behance and ORCID give rich public signals.
- **Thin:** other roles (sales, operations, finance). For these, the Talent Bank, inbound applicants (§6.7), resume uploads and Excel imports carry most of the load until a paid provider is added.
- **Contact details:** free sources rarely publish them. Many sourced candidates will show "No contact found".

### 9.2 Connector framework
- Every source is a **plugin connector** with a standard interface: `capabilities` (search, enrich, contact), `regions`, `cost per call`, `rate limits`, `licence flags` (can store, can share across tenants, retention days), `search(brief) → raw results`, `normalise(raw) → canonical profile`.
- Tenants can bring their own API keys or credentials for a connector (for example, their own job board licence). Their usage is then billed to them directly.
- Connector health, error rate, cost, and yield are tracked. The pipeline automatically avoids failing or low-yield connectors.

### 9.3 Region → platform mapping
- A configurable table maps **country or region → recommended connectors**, with default order and weights. Examples (illustrative):
  - India: Naukri (tenant credentials), X-ray, GitHub
  - US / Canada: X-ray, GitHub, Dice (tech), Indeed (tenant credentials)
  - EU / UK: licensed API (GDPR-compliant only), X-ray, StepStone or Totaljobs (tenant credentials), GitHub
  - MENA: Bayt (tenant credentials), licensed API, X-ray
  - ANZ: Seek (tenant credentials), licensed API, X-ray
- Role-aware boosts: tech roles boost GitHub and Stack Overflow; design roles boost Behance and Dribbble; research roles boost Scholar.
- On the job form, platforms are pre-selected from location + role. The user can change them.
- Platform admins maintain the global default table; tenant admins can override it for their tenant.
- **Launch regions:** India and the US. Their connectors and compliance (India DPDP Act, US CCPA/CPRA) come first.

### 9.4 Cost controls for external sources
- Bank first, always (Stage A/B).
- Search through cheap discovery sources (snippets) first; pay for full enrichment **only for candidates that reach the shortlist**.
- **Contact details (email and phone) are fetched during sourcing** for every candidate in the final results list (after Stage F), not for the raw candidates dropped earlier. With free sources, this means public contact details only (for example, a public GitHub email or a personal website). They are stored in the bank, so a later run for another role reuses them with no new lookup.
- **Contact details are shown only after a candidate is accepted** into a job, or added to a pipeline any other way. Before that, results show "Contact available" or "No contact found" but not the details themselves.
- **Sharing follows the provider's licence:** contact details are shared across tenants (§8.2) only when the source's licence allows it (§9.2 licence flags). Otherwise they are kept in the private bank of the tenant whose run fetched them.
- Contact lookups count in the run's cost preview (§7.1) and credit caps.
- Caching at every layer: query → results (with a time-to-live), profile URL → profile, JD hash → brief.
- Per-run and per-tenant credit caps, with a cost estimate before each run (shown to the platform admin only).
- **Free-tier limits:** search APIs allow a fixed number of free queries a day. Queries are cached (above) and each tenant gets a daily share, so one tenant cannot use up the platform's free quota.

### 9.5 Compliance and legal
- Data collection only through permitted means (licensed APIs, official APIs, public search snippets). **No logged-in scraping, no getting around platform protections.**
- Store the legal basis and source for every profile (GDPR Art. 14 notice obligations for indirectly collected data; India DPDP Act; CCPA/CPRA).
- Data subject requests: a candidate can ask to see, export, or delete their data. Deletion spreads through the bank, the indexes, and caches. A suppression list prevents the profile being re-added.
- Configurable retention per tenant and per source. Automatic purge of stale, unused, non-pipeline profiles.
- Region-aware data residency (for example, EU-hosted deployment).

### 9.6 Note on LinkedIn
LinkedIn forbids automated scraping and offers no general sourcing API. Supported approaches: (a) X-ray search finds public profile URLs through a SERP API, using the snippet only (enrichment through a licensed provider once one is added); (b) a browser extension that the recruiter uses *themselves* to save a profile they are viewing into Smart Source. This is user-initiated, one profile at a time.

---

## 10. AI and LLM layer (works with any provider)

### 10.1 Abstraction
- One internal **LLM gateway** service. All AI calls go through it. Application code never calls a provider directly.
- Each **task** (for example, `jd.parse`, `resume.structure`, `match.rerank`, `match.deep_review`, `filter.nl_to_query`, `query.synonym_expand`) is configured with: provider + model, a fallback model, max tokens, temperature, output schema, and a cache policy. The model for a task can be swapped without code changes.
- Supports Claude, OpenAI, Google, and open-weight models (self-hosted or through a hosting provider).
- Embedding models are abstracted the same way. The model version is stored with every embedding so re-embedding can be done when the model changes.

### 10.2 Token and cost optimisation (must-haves)
1. **Model tiering:** the cheapest capable model by default (parsing, bulk scoring); stronger models only for JD understanding and the "Deep" top-10 review.
2. **Pre-computed compact profile summaries:** we never send full raw profiles to the LLM for ranking.
3. **Batching:** score 10–20 candidates per call, with strict JSON output.
4. **Prompt caching:** fixed instructions + the brief form a cached prefix; candidates are the variable part.
5. **Response caching:** keyed by (task, model, input hash).
6. **Batch APIs** for jobs that are not urgent (bulk resume parsing, backfills), at lower provider prices.
7. **Deterministic first:** regex and rules for contact info, dates and skills; the taxonomy for synonyms; vector search for similarity.
8. **Strict output schemas** with validation and one repair retry, never open-ended long generations.
9. **Token budgets** per task and per run, enforced by the gateway.

### 10.3 Observability
- Every call is logged with: tenant, task, model, input and output tokens, cost, latency, cache hit, and validation result. Prompts with personal data are not logged unless debug is enabled per tenant.
- A cost dashboard per tenant, per task, and per model (platform admin and tenant admin views).
- A quality evaluation harness: offline test sets for JD parsing, resume parsing, and ranking. Results are compared across prompt and model versions before release.

---

## 11. Dashboards and analytics

All dashboards can be filtered by date range, BU, team, owner, job, and event, and they can be exported (CSV, PNG). Metrics use stage *type* and status *category* (§6.3), so they work across custom processes.

### 11.1 Job dashboard
- Funnel: counts and conversion per stage; drop-off reasons.
- Time in stage (average and median) and SLA breaches.
- Source mix: Bank, External by platform, Manual, Resume, Excel, Referral. Conversion by source.
- Sourcing runs: candidates found, accepted rate, cost, and cost per accepted candidate.
- Openings vs. filled; days open; forecast to fill.
- Candidate quality distribution (match score histogram).

### 11.2 Event dashboard
- Combined funnel across all jobs, plus a per-job comparison table (pipeline, conversion, fill rate, ageing).
- Location and BU breakdown; daily activity trend (for hiring drives); candidates who need action.

### 11.3 Tenant and leadership dashboard
- Open jobs, time to fill, time to hire, offer acceptance rate, pipeline health.
- Recruiter and team productivity: candidates sourced, moved, hired.
- Sourcing ROI: credits spent, bank hit rate, cost per hire by source.
- Talent Bank growth and freshness.

### 11.4 Platform admin dashboard (internal)
- Tenants, active users, runs, LLM and external spend per tenant versus plan revenue, connector health, error rates.

### 11.5 Home screen ("My work")
- My open jobs, candidates needing action (SLA due), recent sourcing runs and their results, events I own, quick actions (New job, Source, Upload resumes).

---

## 12. UX requirements

- **Navigation:** left sidebar: Home · Jobs · Events · Candidates (Talent Bank) · Processes · Dashboards · Settings. Global search (⌘/Ctrl+K) for jobs, candidates, events, and commands.
- **Few clicks to value:** "Paste JD → Source" in at most 3 steps, with smart defaults everywhere (platforms from location, process from team default).
- **Long-running work never blocks the user:** sourcing, imports, and parsing run in the background with progress indicators and notifications (in-app and email).
- **Explain everything:** every AI output can be expanded to its "why" and evidence.
- **Bulk-first:** multi-select and bulk actions on every list.
- **Undo** for destructive and bulk actions; confirmation for anything that costs credits (the cost itself is shown to the platform admin only).
- Keyboard shortcuts for power users (move stage, next candidate). Shortcuts are an extra; every action also works by touch.
- Accessibility to WCAG 2.1 AA.
- Empty states that teach (for example, "No processes yet → start from a template").
- Consistent design system; light and dark themes.

### 12.1 Device support: desktop, tablet (iPad) and mobile browsers
Every feature works in all three. No feature is desktop-only; the layout adapts.

| | Phone | Tablet (iPad) | Desktop |
|---|---|---|---|
| Screen width | 360–767 px | 768–1279 px, portrait and landscape | ≥ 1280 px |
| Navigation | Bottom tab bar (Home, Jobs, Candidates, Events, More) | Collapsible sidebar | Full sidebar |
| Lists and tables | Card list; key fields only; tap for details | Table with fewer columns | Full table with column picker |
| Pipeline (Kanban) | One stage at a time, swipe between stages; list view available | Scrollable board | Full board |
| Filters | Bottom sheet | Side panel | Side panel |
| Dashboards | Charts in one column | Two columns | Grid |

- **Supported browsers:** latest two versions of Chrome, Edge, Safari and Firefox on desktop; Safari on iPhone and iPad; Chrome on Android.
- **Touch first:** tap targets at least 44 × 44 px. Every drag-and-drop action (Kanban moves, process editor) also has a tap alternative ("Move to…"). Long-press starts multi-select for bulk actions. Nothing is available only on hover.
- **Uploads on phone:** resume and Excel upload through the phone's file picker; resumes can also be photographed with the camera (OCR, §6.4).
- **Performance on phone:** P95 page load < 3 s on a mid-range phone over 4G.
- **Verified by:** every key flow (create job → source → accept, move candidates, event view, process editor, Excel import, dashboards) is tested on one phone, one iPad and one desktop browser before each release.

---

## 13. Non-functional requirements

| Area | Requirement |
|---|---|
| **Performance** | P95 page load < 2 s; filter and search on a 100k-candidate tenant < 500 ms; Talent Bank retrieval < 1 s; first sourcing results streamed within 30 s; full standard run < 3 min. |
| **Scale (design targets)** | 1,000 tenants; 50k users; 50M profiles in the shared index; 10M candidates per large tenant; 10k concurrent sourcing runs through queue-based workers that scale out. |
| **Availability** | 99.9% for the core app; sourcing degrades gracefully (if external sources fail, bank results are still returned). |
| **Security** | Isolation enforced in the database; encryption in transit (TLS 1.2+) and at rest; secrets in a vault; encrypted personal data fields (contact info); OWASP ASVS L2; audit log of all sensitive actions (export, view contact details, delete, role change); SOC 2 Type II. |
| **Privacy** | GDPR / DPDP / CCPA support as in §9.5; personal data minimisation in logs and LLM prompts; data processing agreements with every provider. |
| **Reliability** | Idempotent background jobs, retries with backoff, dead-letter queues; uploads never lost (stored before processing). |
| **Extensibility** | Modular services (Identity & Tenancy, Hiring Workspace, Sourcing Engine, Talent Bank, LLM Gateway, Connectors, Analytics, Notifications) behind clear APIs; public REST API and webhooks; event-driven internal design so modules can split into separate services later. |
| **Observability** | Structured logs, tracing across API → queue → worker → provider, metrics, alerts on cost spikes and failure rates. |
| **Internationalisation** | UTF-8 everywhere; dates, currencies, and timezones per tenant; UI ready for translation (English only at first); resumes and JDs in many languages (§8.4). |
| **Testing** | Unit and integration tests; tenant-isolation tests on every data path (automated cross-tenant access attempts); AI quality regression suite. |

---

## 14. Success metrics

| Metric | Target (6 months after launch) |
|---|---|
| Shortlist relevance (recruiter accept rate on sourced candidates) | ≥ 40% accepted, ≥ 70% rated relevant |
| Time from job created to first shortlist | < 5 min of user time |
| Bank hit rate (share of run results served from the bank) | ≥ 50% and rising |
| Average external cost per sourcing run | falls ≥ 30% from month 1 to month 6 |
| LLM cost per run | below a set ceiling (set after benchmarking) |
| Sourced → interviewed conversion | tracked; beats the tenant's baseline from other sources |
| Weekly active recruiters / seats | ≥ 60% |
| Cross-tenant data incidents | 0 |
| Name and gender swap tests (§7.8) | every swapped pair within 2 points |

---

## 15. Further capabilities
These are in scope and not described in earlier sections.

- **Candidate communication:** email templates sent by recruiters; automated outreach sequences (email, and InMail where allowed) with reply tracking.
- **Candidate self-service portal:** candidates register, take assessments and pick interview slots; their actions update their stage and status (for example, Registration → Completed).
- **Calendar integration:** Google and Microsoft calendars for interview scheduling.
- **Integrations:** public REST API and webhooks; ATS import and export; assessment and video interview tools.
- **Recruiter browser extension:** saves the profile the recruiter is viewing into Smart Source (§9.6).
- **Enterprise options:** dedicated database per tenant (§5.1) and EU data residency (§9.5).

---

## 16. Deferred decisions

1. **Business model:** to be decided later (seat-based, credit-based, or a mix). The build tracks usage per tenant (seats, sourcing runs, search queries, LLM tokens), so any model can be applied without changes.
2. **Product name:** "Smart Source" is temporary. The name appears only in branding and text, never in code identifiers, so renaming is cheap.

---

## 17. Assumptions
- Web application only, used in desktop, tablet and mobile browsers; English UI at launch.
- Tenants accept the platform's chosen default providers but can bring their own keys.
- The tech stack and infrastructure will be decided in a separate Architecture document after this PRD is approved. Nothing in this PRD depends on a particular language or framework.

---

## 18. Next documents (after PRD sign-off)
1. **Architecture & Tech Stack** decision record (services, database, search and vector store, queue, hosting, cost model).
2. **Data model / ERD** (detailed entities and relationships).
3. **Sourcing Engine design spec** (ranking features, prompts, evaluation set, connector benchmarks).
4. **UX wireframes** for desktop, tablet and phone, for key flows: create job → source → accept; event view; process editor; Excel import.
5. **Build backlog** (epics → stories with acceptance criteria).
