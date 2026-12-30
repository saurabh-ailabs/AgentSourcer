"""What sourcing reads from the bank (SOURCING_AI_SPEC §5, §8.1): the shortlist of profiles
for a brief, and the compact summary, the only profile text the LLM (and later the embedder)
ever sees. Used through bank.service."""

import re
from datetime import date
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.bank.schemas import PoolEducation, PoolExperience, PoolProfile, PoolSkill
from app.modules.taxonomy import service as taxonomy

K_BANK = 200  # profiles passed on to the pre-score (§5)


def sourcing_pool(s: Session, *, skill_ids: list[UUID], terms: list[str],
                  exclude: list[UUID], shared: bool = False,
                  limit: int = K_BANK) -> list[PoolProfile]:
    """Workspace candidates with any sign of a fit: a brief skill (or a related one), or a
    title or skill term in their title, headline or work history. Best signals first.
    shared: also common-bank profiles the workspace doesn't hold yet (candidate_id None).
    shortcut: SQL only (skills, ILIKE, trigram); the keyword index and embeddings join the
    rank here once a workspace has ~50k candidates or the embedding model is chosen (§5)."""
    words = [w for w in {t.strip().lower() for t in terms} if len(w) >= 2][:40]
    likes = [f"%{w.replace('%', '').replace('_', '')}%" for w in words]
    rows = s.execute(text("""
        WITH skill_hits AS (
          SELECT ps.profile_id, count(DISTINCT ps.skill_id) AS n
          FROM bank.profile_skills ps WHERE ps.skill_id = ANY(:skills) GROUP BY ps.profile_id
        ), text_hits AS (
          SELECT p.id AS profile_id, count(*) AS n FROM bank.profiles p
          CROSS JOIN unnest(CAST(:likes AS text[])) AS w(pat)
          WHERE p.current_title ILIKE w.pat OR p.headline ILIKE w.pat
             OR EXISTS (SELECT 1 FROM bank.profile_experiences e
                        WHERE e.profile_id = p.id AND e.title ILIKE w.pat)
          GROUP BY p.id
        )
        SELECT c.id AS candidate_id, c.profile_id, c.notice_period_days,
               coalesce(sh.n, 0) AS sn, coalesce(th.n, 0) AS tn, c.created_at
        FROM bank.candidates c
        LEFT JOIN skill_hits sh ON sh.profile_id = c.profile_id
        LEFT JOIN text_hits th ON th.profile_id = c.profile_id
        WHERE (sh.n IS NOT NULL OR th.n IS NOT NULL) AND NOT (c.id = ANY(:exclude))
        UNION ALL
        SELECT NULL, p.id, NULL, coalesce(sh.n, 0), coalesce(th.n, 0), p.created_at
        FROM bank.profiles p
        LEFT JOIN skill_hits sh ON sh.profile_id = p.id
        LEFT JOIN text_hits th ON th.profile_id = p.id
        WHERE :shared AND p.tenant_id IS NULL AND (sh.n IS NOT NULL OR th.n IS NOT NULL)
          AND NOT EXISTS (SELECT 1 FROM bank.candidates c WHERE c.profile_id = p.id)
        ORDER BY sn DESC, tn DESC, created_at DESC
        LIMIT :lim"""), {"skills": skill_ids, "likes": likes, "exclude": exclude,
                         "shared": shared, "lim": limit}).all()
    return profiles(s, {r.profile_id: (r.candidate_id, r.notice_period_days) for r in rows})


def profiles(s: Session, ids: dict[UUID, tuple[UUID | None, int | None]]
             ) -> list[PoolProfile]:
    """Full profiles for scoring: {profile_id: (candidate_id, notice days)}, kept in order."""
    if not ids:
        return []
    keys = list(ids)
    base = {r.id: r for r in s.execute(text(
        "SELECT id, full_name, headline, current_title, current_company, location_place_id,"
        " country_code, total_experience_months, updated_at FROM bank.profiles"
        " WHERE id = ANY(:ids)"), {"ids": keys})}
    skills: dict[UUID, list[PoolSkill]] = {k: [] for k in keys}
    for r in s.execute(text("SELECT profile_id, skill_id, raw_label, evidence"
                            " FROM bank.profile_skills WHERE profile_id = ANY(:ids)"),
                       {"ids": keys}):
        skills[r.profile_id].append(PoolSkill(skill_id=r.skill_id, label=r.raw_label,
                                              evidence=r.evidence))
    jobs: dict[UUID, list[PoolExperience]] = {k: [] for k in keys}
    for r in s.execute(text("SELECT profile_id, title, company_name, start_date, end_date,"
                            " is_current, description FROM bank.profile_experiences"
                            " WHERE profile_id = ANY(:ids) ORDER BY profile_id, position"),
                       {"ids": keys}):
        jobs[r.profile_id].append(PoolExperience(
            title=r.title, company=r.company_name, start=r.start_date, end=r.end_date,
            is_current=r.is_current, description=r.description))
    schools: dict[UUID, list[PoolEducation]] = {k: [] for k in keys}
    for r in s.execute(text("SELECT profile_id, degree, field FROM bank.profile_educations"
                            " WHERE profile_id = ANY(:ids)"), {"ids": keys}):
        schools[r.profile_id].append(PoolEducation(degree=r.degree, field=r.field))
    out = []
    for k in keys:
        p = base.get(k)
        if p is None:
            continue
        out.append(PoolProfile(
            profile_id=k, candidate_id=ids[k][0], notice_days=ids[k][1], full_name=p.full_name,
            headline=p.headline, current_title=p.current_title,
            current_company=p.current_company, place_id=p.location_place_id,
            country_code=p.country_code, months=p.total_experience_months,
            skills=skills[k], experiences=jobs[k], education=schools[k],
            updated_at=p.updated_at))
    return out


# --- Summary builder (§8.1) -----------------------------------------------------------------

_CONTACT = re.compile(r"\S+@\S+|https?://\S+|www\.\S+|\+?\d[\d\s().-]{7,}\d")
_YEAR = re.compile(r"\b(19[4-9]\d|20[0-4]\d)\b")
_AGE = re.compile(r"\b(\d{2})\s*(years?|yrs?)[\s-]*old\b|\baged?\s*:?\s*\d{2}\b"
                  r"|\b(date of birth|d\.?o\.?b\.?|born)\b[^.;\n]*", re.I)
_ATTR = re.compile(
    r"\b(male|female|man|woman|men|women|boy|girl|gentleman|lady|mr|mrs|ms|miss|husband|wife"
    r"|mother|father|son|daughter|married|unmarried|single|divorced|widowed|pregnant"
    r"|hindu|muslim|christian|sikh|jain|buddhist|jewish|catholic|parsi"
    r"|disabled|disability|handicapped|caste|religion|nationality|citizen of)\b\.?", re.I)
_PRONOUN = {"he": "they", "she": "they", "him": "them", "his": "their", "her": "their",
            "hers": "theirs", "himself": "themselves", "herself": "themselves"}
_PRONOUNS = re.compile(r"\b(" + "|".join(_PRONOUN) + r")\b", re.I)


def scrub(value: str | None, name: str) -> str:
    """Free text with contacts, dates, ages, gender words, protected attributes and the
    person's own name taken out; he/she become they."""
    if not value:
        return ""
    out = _CONTACT.sub(" ", value)
    for token in sorted({t for t in re.split(r"\W+", name) if len(t) >= 2}, key=len,
                        reverse=True):
        out = re.sub(rf"\b{re.escape(token)}\b", "the candidate", out, flags=re.I)
    out = _AGE.sub(" ", out)
    out = _YEAR.sub(" ", out)
    out = _ATTR.sub(" ", out)
    out = _PRONOUNS.sub(lambda m: _PRONOUN[m.group(1).lower()], out)
    return " ".join(out.split())


def _months(start: date | None, end: date | None, current: bool) -> int | None:
    if start is None:
        return None
    stop = date.today() if current or end is None else end
    return max(0, (stop.year - start.year) * 12 + stop.month - start.month)


def summary_compact(p: PoolProfile) -> str:
    """The compact summary (150–300 tokens): titles, companies, durations in months, skills
    with evidence, degree and field, city. No name, contacts, dates, institutions, ages,
    gender words or other protected attributes (§8.1)."""
    n = p.full_name
    lines = []
    if p.current_title or p.current_company:
        lines.append("Current: " + " at ".join(x for x in (scrub(p.current_title, n),
                                                            scrub(p.current_company, n)) if x))
    if p.headline:
        lines.append(f"Headline: {scrub(p.headline, n)[:160]}")
    if p.months is not None:
        lines.append(f"Experience: {round(p.months / 12, 1)} years in total")
    for e in p.experiences[:6]:
        m = _months(e.start, e.end, e.is_current)
        role = f"- {scrub(e.title, n)} at {scrub(e.company, n)}"
        role += f", {m} months" if m is not None else ""
        role += " (current)" if e.is_current else ""
        if e.description:
            role += f": {scrub(e.description, n)[:200]}"
        lines.append(role)
    skills = []
    for k in p.skills[:25]:
        evidence = scrub(k.evidence, n)[:100]
        skills.append(f"{scrub(k.label, n)} ({evidence})" if evidence else scrub(k.label, n))
    if skills:
        lines.append("Skills: " + "; ".join(skills))
    for ed in p.education[:3]:
        degree = " in ".join(x for x in (scrub(ed.degree, n), scrub(ed.field, n)) if x)
        if degree:
            lines.append(f"Education: {degree}")
    if p.place_id is not None:
        place = taxonomy.get_places([p.place_id]).get(p.place_id)
        if place is not None:
            lines.append(f"Location: {place.name}, {place.country_code}")
    return "\n".join(lines)


def profile_text(p: PoolProfile) -> str:
    """Everything a quote may come from, for the grounding check (§7.4), lower-cased."""
    parts = [p.headline, p.current_title, p.current_company, summary_compact(p)]
    for e in p.experiences:
        parts += [e.title, e.company, e.description]
    for k in p.skills:
        parts += [k.label, k.evidence]
    for ed in p.education:
        parts += [ed.degree, ed.field]
    return " ".join(" ".join(x.lower().split()) for x in parts if x)
