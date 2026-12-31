"""Sourcing from the workspace's own talent bank (PRD §7, SOURCING_AI_SPEC §3, §5, §7).

A run: the job's brief → bank search (Stage A) → hard filters + feature score (Stage E) →
AI rerank of the best 2N when an AI provider is set (Stage F) → the top N stored as matches.
The AI only ranks and explains; people accept (into the pipeline) or reject, and their
decisions tune the job's feature weights (§7.6). "Find more" continues a run without
repeating anyone it already showed. Depth "standard" also searches the free public sources
(Stages B–D): when the bank has too few strong matches, people found there are stored in the
bank (the common bank if the workspace shares with it) and scored with the rest.
"""

import hashlib
import json
import math
import re
import time
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session
from uuid_utils.compat import uuid7

from app.core import events
from app.core.tenant import tenant_session
from app.modules.bank import service as bank
from app.modules.bank.schemas import BankFilter, PoolProfile
from app.modules.compliance import service as compliance
from app.modules.connectors import service as connectors
from app.modules.connectors.schemas import QuerySkill, SearchQuery
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, Forbidden, NotFound
from app.modules.llm import service as llm
from app.modules.llm.schemas import JdParse, Rerank
from app.modules.sourcing import scoring
from app.modules.sourcing.schemas import (
    Brief,
    BriefLocation,
    BriefSkill,
    BulkAcceptIn,
    CoverageItem,
    DecisionIn,
    Estimate,
    ExplainIn,
    ExplainOut,
    FairnessFlag,
    Features,
    JdIn,
    JdSuggestions,
    JobScore,
    Match,
    MatchIds,
    Progress,
    Run,
    RunIn,
    RunResults,
    RunStats,
    SourcingView,
)
from app.modules.taxonomy import service as taxonomy
from app.modules.taxonomy.schemas import Place, Skill
from app.modules.workspace import service as workspace
from app.modules.workspace.schemas import Job

BATCH = 15  # candidates per rerank call (§7.2)
WALL_SECONDS = 180  # a bank run never takes longer than this (PRD §12: full run < 3 min)
# shortcut: Haiku list prices; read the real price per provider when own keys get a cost cap.
PRICE_IN, PRICE_OUT = 0.10 / 1e6, 0.50 / 1e6

# Words in a job that ask for a protected attribute (§7.8). Shown as a warning, never a filter.
_FAIRNESS = [
    (r"\b(?:under|below|not (?:older|more) than|max(?:imum)? age)\s+\d{2}\b"
     r"|\bage[sd]?\s*(?:of\s*)?\d{2}\s*(?:-|to)\s*\d{2}\b|\byoung\b|\byouthful\b", "age"),
    (r"\b(?:male|female|men|women|man|woman|girls?|boys?|ladies|gents)\s+(?:only|candidates?"
     r"|preferred|required)\b|\bonly\s+(?:male|female|men|women)\b", "gender"),
    (r"\b(?:married|unmarried|marital|spouse|children|kids)\b|\bpregnan", "family status"),
    (r"\b(?:hindu|muslim|christian|sikh|jain|buddhist|jewish|religion|religious)\b",
     "religion"),
    (r"\bcaste\b|\bcommunity\s+(?:only|preferred)\b", "caste"),
    (r"\b(?:nationals?|citizens?)\s+only\b|\bnative\s+(?:english\s+)?speakers?\b|\bnationality\b",
     "nationality"),
    (r"\b(?:photo|photograph|picture)\b|\bgood[- ]looking\b|\bfair\s+complexion\b|\bheight\b",
     "appearance"),
    (r"\bable[- ]bodied\b|\bno\s+disabilit", "disability"),
]


_STOPWORDS = {"and", "the", "for", "with", "senior", "junior", "lead", "intern", "trainee",
              "remote", "hybrid", "onsite", "test"}


def _tenant(current: CurrentSession, permission: str) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, permission):
        raise Forbidden
    return current.tenant_id


def fairness_flags(*texts: str | None) -> list[FairnessFlag]:
    out: list[FairnessFlag] = []
    for t in texts:
        for pattern, attribute in _FAIRNESS:
            for m in re.finditer(pattern, t or "", re.IGNORECASE):
                if not any(f.text.lower() == m.group(0).lower() for f in out):
                    out.append(FairnessFlag(text=m.group(0), attribute=attribute))
    return out


def brief_of(job: Job) -> Brief:
    """The brief from the job's own fields (§3.3)."""
    terms = taxonomy.skill_terms([k.id for k in job.must_skills + job.nice_skills])

    def skill(k: Any) -> BriefSkill:
        t = terms.get(k.id)
        return BriefSkill(skill_id=k.id, label=k.label,
                          synonyms=[x for x in (t.labels if t else [])
                                    if scoring.norm(x) != scoring.norm(k.label)][:8],
                          related=t.related if t else [])

    alternatives = [x for x in (taxonomy.title_labels(job.title_id) if job.title_id else [])
                    if scoring.norm(x) != scoring.norm(job.title)][:8]
    return Brief(
        title=job.title, title_id=job.title_id, alternatives=alternatives,
        experience_min=job.exp_min, experience_max=job.exp_max,
        must_have=[skill(k) for k in job.must_skills],
        nice_to_have=[skill(k) for k in job.nice_skills],
        locations=[BriefLocation(place_id=p.id, label=p.name) for p in job.locations],
        work_mode=job.work_mode, education=job.education, certifications=job.certifications,
        fairness_flags=fairness_flags(job.title, job.description, job.additional_instructions))



# --- Reading a job description (§3.2) -----------------------------------------------------

_YEARS = r"(?:years?|yrs?|ans|jahren?|años|anos|वर्षों|वर्ष|साल|سنوات|سنة|أعوام|عاما)"
_NUM = r"(\d{1,2}(?:[.,]\d)?)"
_YEAR_RANGE = re.compile(
    rf"{_NUM}\s*(?:-|–|to|à|a|bis|até|से|إلى|الى)\s*{_NUM}\s*\+?\s*{_YEARS}", re.I)
_YEAR_MIN = re.compile(rf"{_NUM}\s*\+\s*{_YEARS}|(?:at least|minimum|min\.?)\s*{_NUM}\s*{_YEARS}",
                       re.I)
_WORD = re.compile(r"[\w+#.]+(?:-[\w+#.]+)*")
_JD_CHARS = 16_000  # the free pass reads as much as the AI does


def years_in(text_: str) -> tuple[float | None, float | None]:
    """The first "3-6 years" or "5+ years" in the text (six launch languages)."""
    def n(v: str) -> float:
        return float(v.replace(",", "."))
    if m := _YEAR_RANGE.search(text_):
        lo, hi = n(m.group(1)), n(m.group(2))
        if lo <= hi <= 60:
            return lo, hi
    if m := _YEAR_MIN.search(text_):
        lo = n(m.group(1) or m.group(2))
        return (lo, None) if lo <= 60 else (None, None)
    return None, None


def skills_in(text_: str) -> list[Skill]:
    """Skills named in the text: word runs of up to four words that are a skill's name in any
    language, longest first ("Apache Spark", not also "Spark"). Single generic ESCO words
    ("design", "planning") are left out: too common to mean a requirement."""
    words = [w.strip(".").lower() for w in _WORD.findall(text_[:_JD_CHARS])]
    words = [w for w in words if w]
    grams = {" ".join(words[i:i + n]) for n in range(1, 5) for i in range(len(words) - n + 1)}
    hit = taxonomy.skills_by_labels(list(grams))
    found: list[UUID] = []
    i = 0
    while i < len(words):
        for n in (4, 3, 2, 1):
            g = " ".join(words[i:i + n])
            if i + n <= len(words) and g in hit:
                if hit[g] not in found:
                    found.append(hit[g])
                i += n
                break
        else:
            i += 1
    skills = taxonomy.get_skills(found)
    single = {hit[g] for g in hit if " " not in g}
    return [skills[k] for k in found if k in skills
            and not (skills[k].kind == "skill" and k in single)][:30]


def _resolve_skills(labels: list[str], unmatched: list[str]) -> list[Skill]:
    exact = taxonomy.skills_by_labels(labels)
    out: list[Skill] = []
    for label in labels[:15]:
        sid = exact.get(" ".join(label.lower().split()))
        found = list(taxonomy.get_skills([sid]).values()) if sid else \
            taxonomy.search_skills(label, 1)
        if not found:
            unmatched.append(label)
        elif found[0].id not in {k.id for k in out}:
            out.append(found[0])
    return out


def jd_input(title: str, description: str) -> str:
    """What jd.parse reads (the evals send the same)."""
    return f"Title: {title}\n\n{description}"


def parse_description(current: CurrentSession, body: JdIn) -> JdSuggestions:
    """Job-form suggestions from a description (§3.2): the AI (jd.parse, cached per workspace
    and text) when the workspace has it, else a free word pass for skills and years. Fairness
    phrases are always looked for and only shown (§7.8). The recruiter picks what to keep."""
    tenant_id = _tenant(current, "jobs.edit")
    flags = fairness_flags(body.title, body.description)
    lo, hi = years_in(body.description)
    try:
        raw = llm.run(tenant_id, "jd.parse", jd_input(body.title, body.description))
    except llm.LlmUnavailable:
        return JdSuggestions(
            ai_used=False, title=None, experience_min=lo, experience_max=hi, work_mode=None,
            must_have=[], nice_to_have=skills_in(body.description), locations=[],
            education=[], certifications=[], fairness_flags=flags, unmatched=[])
    assert isinstance(raw, JdParse)
    unmatched: list[str] = []
    must = _resolve_skills(raw.must_have, unmatched)
    nice = [k for k in _resolve_skills(raw.nice_to_have, unmatched)
            if k.id not in {m.id for m in must}]
    places: list[Place] = []
    for label in raw.locations[:20]:
        hit = taxonomy.search_places(label, 1)
        if not hit:
            unmatched.append(label)
        elif hit[0].id not in {p.id for p in places}:
            places.append(hit[0])
    # An AI flag counts only when its words are really in the text (§7.4 spirit).
    said = f"{body.title}\n{body.description}".lower()
    for f in raw.fairness_flags:
        if f.text.strip() and f.text.lower() in said \
                and not any(x.text.lower() == f.text.lower() for x in flags):
            flags.append(FairnessFlag(text=f.text, attribute=f.attribute))

    def years(v: float | None) -> float | None:
        return None if v is None or not 0 <= v <= 60 else v

    ai_lo, ai_hi = years(raw.experience_min), years(raw.experience_max)
    if ai_lo is None and ai_hi is None:
        ai_lo, ai_hi = lo, hi
    if ai_lo is not None and ai_hi is not None and ai_hi < ai_lo:
        ai_hi = None
    return JdSuggestions(
        ai_used=True, title=(raw.title or "").strip()[:200] or None, experience_min=ai_lo,
        experience_max=ai_hi, work_mode=raw.work_mode, must_have=must, nice_to_have=nice,
        locations=places, education=[x[:120] for x in raw.education if x.strip()][:5],
        certifications=[x[:120] for x in raw.certifications if x.strip()][:5],
        fairness_flags=flags, unmatched=unmatched[:20])

def estimate(tenant_id: UUID, n: int) -> Estimate:
    """Upper bound: the AI reads at most 2N candidates, BATCH at a time."""
    if not llm.available(tenant_id):
        return Estimate(requested_count=n, ai=False, cost_usd=0, tokens=0)
    k = 2 * n
    tokens_in = math.ceil(k / BATCH) * (2000 + 250 * BATCH)
    tokens_out = 120 * k
    return Estimate(requested_count=n, ai=True, tokens=tokens_in + tokens_out,
                    cost_usd=round(tokens_in * PRICE_IN + tokens_out * PRICE_OUT, 4))


_RUN = ("SELECT r.id, r.job_id, r.status, r.current_step, r.stage_counts, r.requested_count,"
        " r.depth, r.connectors, r.ai_used, r.parent_run_id, r.started_by, r.created_at,"
        " r.finished_at FROM sourcing.runs r")


def _runs(s: Session, where: str, params: dict[str, Any]) -> list[Run]:
    rows = s.execute(text(_RUN + where), params).all()
    names = identity.names(s, list({r.started_by for r in rows if r.started_by}))
    return [Run(id=r.id, job_id=r.job_id, status=r.status, current_step=r.current_step,
                stage_counts=r.stage_counts, requested_count=r.requested_count, depth=r.depth,
                sources=[k for k in r.connectors if k != "bank"], ai_used=r.ai_used,
                parent_run_id=r.parent_run_id,
                started_by_name=names.get(r.started_by, ""), created_at=r.created_at,
                finished_at=r.finished_at) for r in rows]


def run_stats(s: Session, job_ids: list[UUID], since: datetime | None,
              until: datetime | None) -> RunStats:
    """Sourcing runs on these jobs started in the range (the caller checked they are visible)."""
    r = s.execute(text(
        "SELECT count(DISTINCT r.id) AS runs, count(m.id) AS found,"
        " count(m.id) FILTER (WHERE m.decision = 'accepted') AS accepted"
        " FROM sourcing.runs r LEFT JOIN sourcing.matches m ON m.run_id = r.id"
        " WHERE r.job_id = ANY(:ids) AND r.kind = 'sourcing'"
        "  AND (CAST(:since AS timestamptz) IS NULL OR r.created_at >= :since)"
        "  AND (CAST(:until AS timestamptz) IS NULL OR r.created_at < :until)"),
        {"ids": job_ids, "since": since, "until": until}).one()
    return RunStats(**r._mapping)


def my_runs(s: Session, current: CurrentSession, limit: int) -> list[Run]:
    """The member's latest sourcing runs, newest first."""
    return _runs(s, " WHERE r.started_by = :u AND r.kind = 'sourcing'"
                 " ORDER BY r.created_at DESC LIMIT :n", {"u": current.user_id, "n": limit})


def _run(s: Session, current: CurrentSession, run_id: UUID) -> Run:
    """The run if the member can see its job, else NotFound."""
    found = _runs(s, " WHERE r.id = :id", {"id": run_id})
    if not found:
        raise NotFound
    workspace.visible_job(s, current, found[0].job_id)
    return found[0]


def overview(current: CurrentSession, job_id: UUID) -> SourcingView:
    tenant_id = _tenant(current, "candidates.view")
    with tenant_session(tenant_id) as s:
        job = workspace.visible_job(s, current, job_id)
        runs = _runs(s, " WHERE r.job_id = :j ORDER BY r.created_at DESC LIMIT 10",
                     {"j": job_id})
    cost = estimate(tenant_id, 50)
    if not identity.is_platform_admin(current.user_id):  # cost is the platform owner's business
        cost = cost.model_copy(update={"cost_usd": None, "tokens": None})
    brief = brief_of(job)
    return SourcingView(brief=brief, estimate=cost, runs=runs,
                        sources=connectors.choices(tenant_id, _countries(brief), brief.title),
                        can_run=identity.has_permission(current, "sourcing.run")
                        and not job.status.startswith("closed"))


def _countries(b: Brief) -> list[str]:
    """The countries of the job's places, in order."""
    coords = taxonomy.place_coords([x.place_id for x in b.locations])
    return list(dict.fromkeys(c.country_code for c in coords.values()))


def start_run(current: CurrentSession, job_id: UUID, body: RunIn,
              parent: UUID | None = None) -> Run:
    """Queue a run (the caller enqueues the worker task). One run per job at a time."""
    tenant_id = _tenant(current, "sourcing.run")
    with tenant_session(tenant_id) as s:
        job = workspace.visible_job(s, current, job_id)
        if job.status.startswith("closed"):
            raise Conflict("job_closed")
        s.execute(text("SELECT id FROM workspace.jobs WHERE id = :j FOR UPDATE"), {"j": job_id})
        if s.execute(text("SELECT 1 FROM sourcing.runs WHERE job_id = :j"
                          " AND status IN ('queued', 'running')"), {"j": job_id}).first():
            raise Conflict("run_active")
        brief_id, _ = _save_brief(s, current, job)
        chosen: list[str] = []
        if body.depth != "bank":
            b = brief_of(job)
            chosen = list(body.sources) if body.sources is not None else [
                c.key for c in connectors.choices(tenant_id, _countries(b), b.title)
                if c.recommended and c.needs is None]
        run_id = uuid7()
        s.execute(text(
            "INSERT INTO sourcing.runs (id, tenant_id, job_id, brief_id, depth, requested_count,"
            " connectors, cost_estimate, started_by, parent_run_id) VALUES (:id, :t, :j, :b,"
            " :depth, :n, :conns, :cost, :u, :parent)"),
            {"id": run_id, "t": tenant_id, "j": job_id, "b": brief_id, "n": body.requested_count,
             "cost": estimate(tenant_id, body.requested_count).cost_usd, "u": current.user_id,
             "parent": parent, "depth": body.depth,
             "conns": ["bank", *chosen]})
        identity.audit(s, current, "sourcing.run_started", "job", job_id,
                       {"run_id": str(run_id), "requested": str(body.requested_count),
                        "continues": str(parent) if parent else ""})
        return _runs(s, " WHERE r.id = :id", {"id": run_id})[0]


def _digest(b: Brief) -> bytes:
    return hashlib.sha256(b.model_dump_json().encode()).digest()


def _save_brief(s: Session, current: CurrentSession, job: Job) -> tuple[UUID, bytes]:
    """The job's current brief as a stored version (a new one only when it changed)."""
    brief = brief_of(job)
    digest = _digest(brief)
    last = s.execute(text("SELECT id, version, content_hash FROM sourcing.briefs"
                          " WHERE job_id = :j ORDER BY version DESC LIMIT 1"),
                     {"j": job.id}).first()
    if last is not None and bytes(last.content_hash) == digest:
        return last.id, digest
    brief_id = uuid7()
    s.execute(text(
        "INSERT INTO sourcing.briefs (id, tenant_id, job_id, version, content_hash,"
        " content, fairness_flags, edited_by) VALUES (:id, :t, :j, :v, :h,"
        " CAST(:c AS jsonb), CAST(:f AS jsonb), :u)"),
        {"id": brief_id, "t": current.tenant_id, "j": job.id,
         "v": (last.version if last is not None else 0) + 1, "h": digest,
         "c": brief.model_dump_json(),
         "f": _json([f.model_dump() for f in brief.fairness_flags]), "u": current.user_id})
    return brief_id, digest


def find_more(current: CurrentSession, run_id: UUID) -> Run:
    """A new run continuing this one (§7.1 step 9): same size, a wider search, nobody the
    earlier runs already showed. Only from the job's latest finished run."""
    with tenant_session(_tenant(current, "sourcing.run")) as s:
        run = _run(s, current, run_id)
        latest = s.execute(text("SELECT id FROM sourcing.runs WHERE job_id = :j"
                                " ORDER BY created_at DESC LIMIT 1"), {"j": run.job_id}).scalar()
    if run.status != "completed" or latest != run.id:
        raise Conflict("not_latest_run")
    return start_run(current, run.job_id,
                     RunIn.model_validate({"requested_count": run.requested_count,
                                           "depth": run.depth, "sources": run.sources
                                           if run.depth != "bank" else None}), run.id)


def _chain(s: Session, run_id: UUID) -> list[UUID]:
    """This run and every run it continues."""
    return list(s.execute(text(
        "WITH RECURSIVE c(id, parent) AS (SELECT id, parent_run_id FROM sourcing.runs"
        " WHERE id = :id UNION ALL SELECT r.id, r.parent_run_id FROM sourcing.runs r"
        " JOIN c ON r.id = c.parent) SELECT id FROM c"), {"id": run_id}).scalars())


def _weights(s: Session, job_id: UUID) -> dict[str, float]:
    w = s.execute(text("SELECT weights FROM sourcing.score_weights WHERE job_id = :j"),
                  {"j": job_id}).scalar()
    return dict(w) if w else dict(scoring.WEIGHTS)


def job_scores(s: Session, job: Job, candidate_ids: list[UUID]) -> dict[UUID, JobScore]:
    """A score for each of these candidates against the job (PRD §6.4–6.6): the same rules as
    sourcing (Stage E), blended with an AI explanation when one was asked for and the job and
    profile haven't changed since; else the score of the sourcing match they were accepted from.
    shortcut: worked out on each read, so it's always current; stored on the pipeline entry
    (DATA_MODEL match_score) once jobs hold thousands or the list is filtered in SQL."""
    if not candidate_ids:
        return {}
    b = brief_of(job)
    digest = _digest(b)
    weights = _weights(s, job.id)
    pool = {p.candidate_id: p for p in bank.pool_of(s, candidate_ids)}
    coords = taxonomy.place_coords(list({p.place_id for p in pool.values() if p.place_id}
                                        | {x.place_id for x in b.locations}))
    accepted = {r.candidate_id: r for r in s.execute(text(
        "SELECT DISTINCT ON (m.candidate_id) m.candidate_id, m.final_score, m.features,"
        " m.coverage, m.reasons, m.concerns, m.llm_score FROM sourcing.matches m"
        " JOIN sourcing.runs r ON r.id = m.run_id WHERE r.job_id = :j"
        " AND m.decision = 'accepted' AND m.candidate_id = ANY(:ids)"
        " ORDER BY m.candidate_id, m.decided_at DESC"), {"j": job.id, "ids": candidate_ids})}
    explained = {r.candidate_id: r for r in s.execute(text(
        "SELECT candidate_id, status, brief_hash, llm_score, coverage, reasons, concerns,"
        " done_at FROM sourcing.explanations WHERE job_id = :j AND candidate_id = ANY(:ids)"),
        {"j": job.id, "ids": candidate_ids})}
    out: dict[UUID, JobScore] = {}
    for c, p in pool.items():
        assert c
        f = scoring.features(b, p, coords)
        feature = scoring.feature_score(f, weights)
        e = explained.get(c)
        pending = e is not None and e.status == "pending"
        if (e is not None and e.status == "done" and bytes(e.brief_hash) == digest
                and e.done_at >= p.updated_at):
            out[c] = JobScore(score=scoring.final(feature, e.llm_score), features=f,
                              coverage=[CoverageItem.model_validate(x) for x in e.coverage],
                              from_sourcing=False, ai=True, reasons=e.reasons,
                              concerns=e.concerns)
        elif c in accepted:
            m = accepted[c]
            out[c] = JobScore(score=m.final_score, features=Features.model_validate(m.features),
                              coverage=[CoverageItem.model_validate(x) for x in m.coverage],
                              from_sourcing=True, ai=m.llm_score is not None,
                              reasons=m.reasons, concerns=m.concerns, explaining=pending)
        else:
            out[c] = JobScore(score=round(100 * feature), features=f,
                              coverage=scoring.rule_coverage(b, p), from_sourcing=False,
                              explaining=pending)
    return out


def explain_estimate(current: CurrentSession, job_id: UUID) -> Estimate:
    """What explaining everyone in the job would use (the cost only for the platform admin)."""
    tenant_id = _tenant(current, "sourcing.run")
    with tenant_session(tenant_id) as s:
        workspace.visible_job(s, current, job_id)
        n = len(workspace.job_candidate_ids(s, job_id))
    if not llm.available(tenant_id):
        return Estimate(requested_count=n, ai=False, cost_usd=0, tokens=0)
    tokens_in = math.ceil(n / BATCH) * (2000 + 250 * BATCH)
    est = Estimate(requested_count=n, ai=True, tokens=tokens_in + 120 * n,
                   cost_usd=round(tokens_in * PRICE_IN + 120 * n * PRICE_OUT, 4))
    if not identity.is_platform_admin(current.user_id):
        est = est.model_copy(update={"cost_usd": None, "tokens": None})
    return est


def explain(current: CurrentSession, job_id: UUID, body: ExplainIn) -> ExplainOut:
    """Ask the AI to rank and explain people already in the job (the caller enqueues the
    worker). It never moves or rejects anyone. Asked again only when stale or failed."""
    tenant_id = _tenant(current, "sourcing.run")
    if not llm.available(tenant_id):
        raise Conflict("no_ai")
    with tenant_session(tenant_id) as s:
        job = workspace.visible_job(s, current, job_id)
        _, digest = _save_brief(s, current, job)
        inside = set(workspace.job_candidate_ids(s, job_id))
        wanted = [c for c in (body.candidate_ids or list(inside)) if c in inside][:200]
        fresh = {c for c, sc in job_scores(s, job, wanted).items() if sc.ai and not
                 sc.from_sourcing}
        todo = [c for c in wanted if c not in fresh]
        for c in todo:
            s.execute(text(
                "INSERT INTO sourcing.explanations (id, tenant_id, job_id, candidate_id, status,"
                " brief_hash, requested_by) VALUES (:id, :t, :j, :c, 'pending', :h, :u)"
                " ON CONFLICT (job_id, candidate_id) DO UPDATE SET status = 'pending',"
                " brief_hash = EXCLUDED.brief_hash, requested_by = EXCLUDED.requested_by,"
                " created_at = now(), done_at = NULL"),
                {"id": uuid7(), "t": tenant_id, "j": job_id, "c": c, "h": digest,
                 "u": current.user_id})
        if todo:
            identity.audit(s, current, "sourcing.explain_requested", "job", job_id,
                           {"count": str(len(todo))})
    return ExplainOut(queued=len(todo))


def run_explanations(tenant_id: UUID, job_id: UUID) -> None:
    """The worker side: the same AI rerank as sourcing (§7.2), on summary_compact only, with
    every evidence quote checked (§7.4). Failures leave the rules score in place."""
    with tenant_session(tenant_id) as s:
        rows = s.execute(text(
            "SELECT e.candidate_id, b.content FROM sourcing.explanations e"
            " JOIN sourcing.briefs b ON b.job_id = e.job_id AND b.content_hash = e.brief_hash"
            " WHERE e.job_id = :j AND e.status = 'pending'"), {"j": job_id}).all()
        if not rows:
            return
        b = Brief.model_validate(rows[0].content)
        pool = bank.pool_of(s, [r.candidate_id for r in rows])
    status = "done"
    for i in range(0, len(pool), BATCH):
        batch = pool[i:i + BATCH]
        try:
            ranked = _rerank(tenant_id, b, batch) if status == "done" else {}
        except llm.LlmUnavailable:
            status, ranked = "failed", {}
        with tenant_session(tenant_id) as s:
            for p in batch:
                r = ranked.get(p.profile_id)
                if r is None:
                    s.execute(text("UPDATE sourcing.explanations SET status = 'failed',"
                                   " done_at = now() WHERE job_id = :j AND candidate_id = :c"),
                              {"j": job_id, "c": p.candidate_id})
                    continue
                llm_score, coverage, reasons, concerns = scoring.checked(
                    r, b, bank.profile_text(p))
                s.execute(text(
                    "UPDATE sourcing.explanations SET status = 'done', llm_score = :ls,"
                    " coverage = CAST(:cov AS jsonb), reasons = CAST(:rea AS jsonb),"
                    " concerns = CAST(:con AS jsonb), done_at = now()"
                    " WHERE job_id = :j AND candidate_id = :c"),
                    {"ls": llm_score, "cov": _json([c.model_dump() for c in coverage]),
                     "rea": _json(reasons), "con": _json(concerns), "j": job_id,
                     "c": p.candidate_id})


def _json(value: Any) -> str:
    return json.dumps(value)


# --- The worker ----------------------------------------------------------------------------

def _step(tenant_id: UUID, run_id: UUID, step: str, counts: dict[str, int],
          status: str = "running") -> None:
    with tenant_session(tenant_id) as s:
        s.execute(text(
            "UPDATE sourcing.runs SET status = :st, current_step = :step,"
            " stage_counts = CAST(:c AS jsonb), started_at = coalesce(started_at, now()),"
            " finished_at = CASE WHEN :st IN ('completed', 'failed') THEN now() END"
            " WHERE id = :id"), {"st": status, "step": step, "c": _json(counts), "id": run_id})
        s.execute(text("INSERT INTO sourcing.run_events (tenant_id, run_id, step, data)"
                       " VALUES (:t, :r, :step, CAST(:c AS jsonb))"),
                  {"t": tenant_id, "r": run_id, "step": step, "c": _json(counts)})
        if status in ("completed", "failed"):
            r = s.execute(text("SELECT job_id, started_by, kind FROM sourcing.runs"
                               " WHERE id = :id"), {"id": run_id}).one()
            if r.kind == "sourcing" and r.started_by:
                events.emit(s, "sourcing.run_finished", run_id=run_id, job_id=r.job_id,
                            user_id=r.started_by, status=status, found=counts.get("results", 0))


def _brief_text(b: Brief) -> str:
    """The brief as the AI reads it: the role's needs only, no fairness words or exclusions."""
    lines = [f"Title: {b.title}"]
    if b.alternatives:
        lines.append("Also called: " + ", ".join(b.alternatives))
    if b.experience_min is not None or b.experience_max is not None:
        lines.append(f"Experience years: {b.experience_min or 0}–{b.experience_max or 'any'}")
    lines.append("Must-have skills: " + (", ".join(k.label for k in b.must_have) or "none"))
    if b.nice_to_have:
        lines.append("Nice-to-have skills: " + ", ".join(k.label for k in b.nice_to_have))
    if b.locations:
        lines.append("Locations: " + ", ".join(x.label for x in b.locations))
    if b.work_mode:
        lines.append(f"Work mode: {b.work_mode}")
    if b.education:
        lines.append("Education: " + ", ".join(b.education))
    if b.certifications:
        lines.append("Certifications: " + ", ".join(b.certifications))
    return "\n".join(lines)


def rerank_input(b: Brief, batch: list[PoolProfile]) -> tuple[str, dict[str, UUID]]:
    """The rerank call's text and its short ids (c01...); the evals send exactly this."""
    ids = {f"c{i + 1:02d}": p.profile_id for i, p in enumerate(batch)}
    data = f"<brief>\n{_brief_text(b)}\n</brief>\n" + "\n".join(
        f'<candidate id="{k}">\n{bank.summary_compact(p)}\n</candidate>'
        for k, p in zip(ids, batch, strict=True))
    return data, ids


def _rerank(tenant_id: UUID, b: Brief, batch: list[PoolProfile]) -> dict[UUID, Any]:
    """One AI call for a batch; {profile_id: Ranked}. Candidates get short ids (c01...), and
    their summaries carry no names, contacts or protected attributes (§8.1)."""
    data, ids = rerank_input(b, batch)
    out = llm.run(tenant_id, "match.rerank", data)
    assert isinstance(out, Rerank)
    return {ids[r.id]: r for r in out.results if r.id in ids}


def execute(tenant_id: UUID, run_id: UUID) -> None:
    """Run a queued run to the end. Any error marks it failed (shown in the tab)."""
    try:
        _execute(tenant_id, run_id)
    except Exception:
        _step(tenant_id, run_id, "failed", {}, "failed")
        raise


def _execute(tenant_id: UUID, run_id: UUID) -> None:
    started = time.monotonic()
    with tenant_session(tenant_id) as s:
        r = s.execute(text(
            "SELECT r.job_id, r.status, r.requested_count, r.parent_run_id, r.depth,"
            " r.connectors, r.started_by, b.content"
            " FROM sourcing.runs r"
            " JOIN sourcing.briefs b ON b.id = r.brief_id WHERE r.id = :id"),
            {"id": run_id}).first()
        if r is None or r.status != "queued":
            return  # gone, or already picked up (a retried task)
        b = Brief.model_validate(r.content)
        n = r.requested_count
        seen: list[UUID] = []
        if r.parent_run_id:  # Find more: wider, and nobody shown before
            seen = list(s.execute(text("SELECT candidate_id FROM sourcing.matches"
                                       " WHERE run_id = ANY(:ids)"),
                                  {"ids": _chain(s, r.parent_run_id)}).scalars())
            b = b.model_copy(update={"locations": [
                x.model_copy(update={"radius_km": 2 * x.radius_km}) for x in b.locations]})
        weights = _weights(s, r.job_id)
        skill_ids = [k.skill_id for k in b.must_have + b.nice_to_have if k.skill_id]
        related = [x for k in (b.must_have + b.nice_to_have if seen else b.must_have)
                   for x in k.related]
        # Whole titles, and the title's own words, so "Data Engineer (night shift)" still
        # finds data engineers; the pre-score ranks exact titles first.
        words = [w for w in re.findall(r"\w+", b.title.lower()) if len(w) >= 3
                 and w not in _STOPWORDS]
        terms = [b.title, *b.alternatives, *words] + [
            x for k in b.must_have + b.nice_to_have for x in (k.label, *k.synonyms)]
        shares = identity.shares_bank(s)  # the platform admin's switch for this workspace
        pool = bank.sourcing_pool(s, skill_ids=skill_ids + related, terms=terms,
                                  exclude=workspace.job_candidate_ids(s, r.job_id) + seen,
                                  shared=shares)
        ok = compliance.allowed_profiles(s, [p.profile_id for p in pool if not p.candidate_id])
        pool = [p for p in pool if p.candidate_id or p.profile_id in ok]  # blocked people
        skip = set(workspace.job_candidate_ids(s, r.job_id)) | set(seen)
    counts = {"bank_found": len(pool)}
    _step(tenant_id, run_id, "bank_searched", counts)

    def prescore(ps: list[PoolProfile]) -> list[tuple[float, PoolProfile]]:
        kept = [p for p in ps if not scoring.hard_filtered(b, p, coords)]
        counts["filtered"] = counts.get("filtered", 0) + len(kept)
        return [(scoring.feature_score(scoring.features(b, p, coords), weights), p)
                for p in kept]

    places = {p.place_id for p in pool if p.place_id} | {x.place_id for x in b.locations}
    coords = taxonomy.place_coords(list(places))
    scored = prescore(pool)
    origin: dict[UUID, list[str]] = {
        p.profile_id: ["bank" if p.candidate_id else "common"] for p in pool}

    # Stage B: public sources only when the bank lacks strong matches (§2).
    strong = sum(1 for f, _ in scored if f >= 0.70)
    if r.depth != "bank" and r.started_by and strong < n:
        _step(tenant_id, run_id, "searching_external", counts)
        countries = {coords[x.place_id].country_code for x in b.locations if x.place_id in coords}
        q = SearchQuery(title=b.title, cities=[(x.place_id, x.label) for x in b.locations],
                        country_code=next(iter(countries)) if len(countries) == 1 else None,
                        skills=[QuerySkill(skill_id=k.skill_id, label=k.label,
                                           must=k in b.must_have)
                                for k in b.must_have + b.nice_to_have if k.skill_id])
        found, per = connectors.search(tenant_id, q, 2 * (n - strong),
                                       [k for k in r.connectors if k != "bank"])
        counts["external_found"] = len(found)
        counts |= {f"from_{k}": v for k, v in per.items()}
        with tenant_session(tenant_id) as s:
            found = compliance.allowed_external(s, found)
            stored = bank.store_external(s, tenant_id, r.started_by, found, shares)
            extra = bank.pool_of(s, list({x.candidate_id for x in stored if x.candidate_id
                                          not in skip and x.candidate_id not in
                                          {p.candidate_id for p in pool}}))
            via = {x.candidate_id: x.connector_key for x in stored}
            for p in extra:
                origin[p.profile_id] = [via[p.candidate_id]] if p.candidate_id else []
        counts["external_new"] = sum(1 for x in stored if x.new)
        coords |= taxonomy.place_coords(list({p.place_id for p in extra if p.place_id}))
        scored += prescore(extra)
    scored.sort(key=lambda x: -x[0])
    counts["scored"] = len(scored)
    _step(tenant_id, run_id, "scored", counts)

    top = scored[: 2 * n]
    ranked: dict[UUID, Any] = {}
    ai = llm.available(tenant_id)
    for i in range(0, len(top), BATCH):
        if not ai or time.monotonic() - started > WALL_SECONDS:
            break
        try:
            ranked |= _rerank(tenant_id, b, [p for _, p in top[i:i + BATCH]])
        except llm.LlmUnavailable:
            break  # rules only from here on ("AI explanation unavailable")
        counts["reranked"] = len(ranked)
        _step(tenant_id, run_id, "reranked", counts)

    rows = []
    for feature, p in top:
        f = scoring.features(b, p, coords)
        coverage, llm_score = scoring.rule_coverage(b, p), None
        reasons: list[str] = []
        concerns: list[str] = []
        if p.profile_id in ranked:
            llm_score, coverage, reasons, concerns = scoring.checked(
                ranked[p.profile_id], b, bank.profile_text(p))
        rows.append((scoring.final(feature, llm_score), feature, llm_score, f, coverage,
                     reasons, concerns, p))
    rows.sort(key=lambda x: -x[0])
    with tenant_session(tenant_id) as s:
        # Common-bank people join the workspace only when shown (§7.1): a candidate each.
        adopted = bank.adopt(s, tenant_id, r.started_by, [
            p.profile_id for *_, p in rows[:n] if p.candidate_id is None]) \
            if r.started_by else {}
        for rank, (final, feature, llm_score, f, coverage, reasons, concerns, p) in enumerate(
                rows[:n], start=1):
            s.execute(text(
                "INSERT INTO sourcing.matches (id, tenant_id, run_id, profile_id, candidate_id,"
                " rank, final_score, feature_score, llm_score, features, coverage, reasons,"
                " concerns, source_connectors) VALUES (:id, :t, :r, :p, :c, :rank, :fs, :feat,"
                " :ls, CAST(:f AS jsonb), CAST(:cov AS jsonb), CAST(:rea AS jsonb),"
                " CAST(:con AS jsonb), :src) ON CONFLICT (run_id, profile_id) DO NOTHING"),
                {"id": uuid7(), "t": tenant_id, "r": run_id, "p": p.profile_id,
                 "c": p.candidate_id or adopted.get(p.profile_id), "rank": rank, "fs": final,
                 "feat": round(100 * feature),
                 "ls": llm_score, "f": f.model_dump_json(),
                 "cov": _json([c.model_dump() for c in coverage]), "rea": _json(reasons),
                 "con": _json(concerns), "src": origin.get(p.profile_id, ["bank"])})
        s.execute(text("UPDATE sourcing.runs SET ai_used = :ai WHERE id = :id"),
                  {"ai": bool(ranked), "id": run_id})
    counts["results"] = min(n, len(rows))
    _step(tenant_id, run_id, "completed", counts, "completed")


# --- Results and decisions -----------------------------------------------------------------

def _reach(s: Session, current: CurrentSession) -> dict[str, Any]:
    """Same visibility as the talent bank: below whole-workspace access, only candidates the
    member owns or that sit in a job they can see."""
    if identity.access(current).scope == "tenant":
        return {}
    return {"only_owner": current.user_id, "only_ids": workspace.visible_candidate_ids(s, current)}


def progress(current: CurrentSession, run_id: UUID) -> Progress:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        r = _run(s, current, run_id)
    return Progress(status=r.status, current_step=r.current_step, stage_counts=r.stage_counts)


def results(current: CurrentSession, run_id: UUID) -> RunResults:
    with tenant_session(_tenant(current, "candidates.view")) as s:
        run = _run(s, current, run_id)
        rows = s.execute(text(
            "SELECT id, candidate_id, final_score, feature_score, llm_score, features,"
            " coverage, reasons, concerns, decision, decision_reason, source_connectors"
            " FROM sourcing.matches"
            " WHERE run_id = ANY(:ids) ORDER BY final_score DESC, rank"),
            {"ids": _chain(s, run_id)}).all()
        ids = [r.candidate_id for r in rows]
        cards = {c.id: c for c in bank.search(s, BankFilter(), within=ids, limit=max(1, len(ids)),
                                              **_reach(s, current)).rows}
        piped = set(workspace.job_candidate_ids(s, run.job_id))
        clash = workspace.clashes(s, current, list(cards), exclude_job=run.job_id)
        learned = s.execute(text("SELECT 1 FROM sourcing.score_weights WHERE job_id = :j"),
                            {"j": run.job_id}).first() is not None
    shown = [r for r in rows if r.candidate_id in cards]
    return RunResults(run=run, learned=learned, matches=[Match(
        id=r.id, candidate_id=r.candidate_id, full_name=cards[r.candidate_id].full_name,
        current_title=cards[r.candidate_id].current_title,
        current_company=cards[r.candidate_id].current_company,
        location=cards[r.candidate_id].location, rank=rank, final_score=r.final_score,
        feature_score=r.feature_score, llm_score=r.llm_score,
        features=Features.model_validate(r.features),
        coverage=[CoverageItem.model_validate(c) for c in r.coverage], reasons=r.reasons,
        concerns=r.concerns, decision=r.decision, decision_reason=r.decision_reason,
        in_pipeline=r.candidate_id in piped, clashes=clash.get(r.candidate_id, []),
        sources=r.source_connectors)
        for rank, r in enumerate(shown, start=1)])


_MATCH = ("SELECT m.id, m.run_id, m.candidate_id, m.decision, m.pipeline_entry_id,"
          " m.final_score FROM sourcing.matches m")


def _apply(s: Session, current: CurrentSession, job_id: UUID, m: Any, decision: str,
           reason: str | None) -> None:
    """One decision on one locked match row: the pipeline change, the row, the audit."""
    entry = m.pipeline_entry_id
    if decision == "accepted" and m.decision != "accepted":
        try:
            entry = workspace.add_to_pipeline(s, current, job_id, m.candidate_id,
                                              "sourcing").id
        except Conflict as e:
            if str(e) != "already_in_job":
                raise
    if decision != "accepted" and entry is not None:
        if not workspace.remove_new_entries(s, current, [entry]):
            raise Conflict("entry_moved")  # moved on in the pipeline: undo it there
        entry = None
    s.execute(text(
        "UPDATE sourcing.matches SET decision = :d, decision_reason = :why,"
        " decided_by = CASE WHEN :d = 'pending' THEN NULL ELSE CAST(:u AS uuid) END,"
        " decided_at = CASE WHEN :d = 'pending' THEN NULL ELSE now() END,"
        " pipeline_entry_id = :e WHERE id = :id"),
        {"d": decision, "why": reason if decision == "rejected" else None,
         "u": current.user_id, "e": entry, "id": m.id})
    identity.audit(s, current, f"sourcing.match_{decision}", "job", job_id,
                   {"match_id": str(m.id)})


def _learn(s: Session, tenant_id: UUID, job_id: UUID, reasons: list[str | None],
           decided: int) -> None:
    """§7.6 within a job: each reject reason lifts its feature; every LEARN_EVERY decisions
    the weights move toward what separates accepted from rejected. Pending matches are
    re-scored from their stored features and AI score (no new AI call), then re-ranked.
    shortcut: undoing a decision doesn't take its effect on the weights back."""
    if not decided:
        return
    row = s.execute(text("SELECT weights, decisions FROM sourcing.score_weights"
                         " WHERE job_id = :j FOR UPDATE"), {"j": job_id}).first()
    weights = dict(row.weights) if row else dict(scoring.WEIGHTS)
    before = row.decisions if row else 0
    for why in reasons:
        weights = scoring.after_reject(weights, why)
    if (before + decided) // scoring.LEARN_EVERY > before // scoring.LEARN_EVERY:
        groups: dict[str, list[Features]] = {"accepted": [], "rejected": []}
        for r in s.execute(text(
                "SELECT m.decision, m.features FROM sourcing.matches m JOIN sourcing.runs r"
                " ON r.id = m.run_id WHERE r.job_id = :j"
                " AND m.decision IN ('accepted', 'rejected')"), {"j": job_id}):
            groups[r.decision].append(Features.model_validate(r.features))
        weights = scoring.after_batch(weights, groups["accepted"], groups["rejected"])
    s.execute(text(
        "INSERT INTO sourcing.score_weights (id, tenant_id, job_id, weights, decisions)"
        " VALUES (:id, :t, :j, CAST(:w AS jsonb), :n) ON CONFLICT (tenant_id, job_id)"
        " DO UPDATE SET weights = EXCLUDED.weights, decisions = EXCLUDED.decisions,"
        " updated_at = now()"),
        {"id": uuid7(), "t": tenant_id, "j": job_id, "w": _json(weights),
         "n": before + decided})
    for r in s.execute(text(
            "SELECT m.id, m.features, m.llm_score FROM sourcing.matches m JOIN sourcing.runs r"
            " ON r.id = m.run_id WHERE r.job_id = :j AND m.decision = 'pending'"),
            {"j": job_id}).all():
        feature = scoring.feature_score(Features.model_validate(r.features), weights)
        s.execute(text("UPDATE sourcing.matches SET feature_score = :f, final_score = :s"
                       " WHERE id = :id"),
                  {"f": round(100 * feature), "s": scoring.final(feature, r.llm_score),
                   "id": r.id})
    s.execute(text(
        "UPDATE sourcing.matches m SET rank = x.n FROM (SELECT m.id, row_number() OVER"
        " (PARTITION BY m.run_id ORDER BY m.final_score DESC, m.rank) AS n"
        " FROM sourcing.matches m JOIN sourcing.runs r ON r.id = m.run_id"
        " WHERE r.job_id = :j) x WHERE x.id = m.id"), {"j": job_id})


def decide(current: CurrentSession, match_id: UUID, body: DecisionIn) -> Match:
    """accepted: into the job's pipeline (source 'sourcing'); rejected needs a reason; saved
    keeps it for later; pending undoes the last decision (and takes back an untouched add)."""
    tenant_id = _tenant(current, "pipeline.move")
    if body.decision == "rejected" and body.reason is None:
        raise Conflict("reason_required")
    with tenant_session(tenant_id) as s:
        m = s.execute(text(_MATCH + " WHERE m.id = :id FOR UPDATE"), {"id": match_id}).first()
        if m is None:
            raise NotFound
        run = _run(s, current, m.run_id)
        if not bank.visible_ids(s, [m.candidate_id], **_reach(s, current)):
            raise NotFound
        _apply(s, current, run.job_id, m, body.decision, body.reason)
        counts = body.decision in ("accepted", "rejected") and m.decision != body.decision
        _learn(s, tenant_id, run.job_id,
               [body.reason] if counts and body.decision == "rejected" else [], int(counts))
    return next(x for x in results(current, run.id).matches if x.id == match_id)


def accept_many(current: CurrentSession, run_id: UUID, body: BulkAcceptIn) -> MatchIds:
    """Accept top N / all above a score (§7.1 step 7) in one transaction: pending matches
    of this run and the runs it continues, best first, skipping anyone already in the job."""
    tenant_id = _tenant(current, "pipeline.move")
    with tenant_session(tenant_id) as s:
        run = _run(s, current, run_id)
        rows = s.execute(text(
            _MATCH + " WHERE m.run_id = ANY(:ids) AND m.decision = 'pending'"
            " AND m.final_score >= :min ORDER BY m.final_score DESC, m.rank FOR UPDATE"),
            {"ids": _chain(s, run_id), "min": body.min_score or 0}).all()
        visible = set(bank.visible_ids(s, [r.candidate_id for r in rows], **_reach(s, current)))
        piped = set(workspace.job_candidate_ids(s, run.job_id))
        picked = [r for r in rows if r.candidate_id in visible
                  and r.candidate_id not in piped][: body.top or len(rows)]
        for m in picked:
            _apply(s, current, run.job_id, m, "accepted", None)
        _learn(s, tenant_id, run.job_id, [], len(picked))
    return MatchIds(match_ids=[m.id for m in picked])


def undo_accept(current: CurrentSession, run_id: UUID, body: MatchIds) -> MatchIds:
    """Take back a bulk accept (the 10-second undo): all or nothing."""
    tenant_id = _tenant(current, "pipeline.move")
    with tenant_session(tenant_id) as s:
        run = _run(s, current, run_id)
        rows = s.execute(text(
            _MATCH + " WHERE m.id = ANY(:ids) AND m.run_id = ANY(:runs)"
            " AND m.decision = 'accepted' FOR UPDATE"),
            {"ids": body.match_ids, "runs": _chain(s, run_id)}).all()
        visible = set(bank.visible_ids(s, [r.candidate_id for r in rows], **_reach(s, current)))
        for m in rows:
            if m.candidate_id in visible:
                _apply(s, current, run.job_id, m, "pending", None)
    return MatchIds(match_ids=[m.id for m in rows if m.candidate_id in visible])
