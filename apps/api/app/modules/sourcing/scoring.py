"""Deterministic scoring (SOURCING_AI_SPEC §7.1, §7.4): hard filters, the feature score, the
grounding check and the final score. Pure functions, no database or LLM. Protected attributes
are never inputs here (§7.8): only skills, titles, experience, location and recency."""

import math
import re
from datetime import date

from app.modules.bank.schemas import PoolProfile
from app.modules.llm.schemas import Ranked
from app.modules.sourcing.schemas import Brief, BriefSkill, CoverageItem, CoverageStatus, Features
from app.modules.taxonomy.schemas import Coords

WEIGHTS = {"must_have": 0.30, "title": 0.15, "experience": 0.15, "semantic": 0.15,
           "nice_to_have": 0.10, "location": 0.10, "recency": 0.05}
NEUTRAL = 0.5  # an unknown feature value (§7.1.2)


def norm(value: str | None) -> str:
    return " ".join((value or "").lower().split())


def _grams(value: str) -> set[str]:
    out: set[str] = set()
    for w in re.findall(r"\w+", value.lower()):
        padded = f"  {w} "
        out |= {padded[i:i + 3] for i in range(len(padded) - 2)}
    return out


def similarity(a: str, b: str) -> float:
    """Trigram similarity like pg_trgm's: shared trigrams / all trigrams."""
    x, y = _grams(a), _grams(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def _km(a: Coords, b: Coords) -> float:
    la1, la2 = math.radians(a.lat), math.radians(b.lat)
    d = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin(
        math.radians(b.lon - a.lon) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(d))


def _text(p: PoolProfile) -> str:
    """The profile's own words where a skill name can appear."""
    parts = [p.current_title, p.headline] + [f"{e.title} {e.description or ''}"
                                             for e in p.experiences]
    return " " + norm(" ".join(x for x in parts if x)) + " "


def _has_word(haystack: str, word: str) -> bool:
    w = norm(word)
    return bool(w) and re.search(rf"(?<!\w){re.escape(w)}(?!\w)", haystack) is not None


def skill_match(k: BriefSkill, p: PoolProfile, text: str) -> tuple[float, str | None]:
    """1.0 for the skill or one of its names (with the words that show it), 0.6 for a
    related skill, 0.0 when missing."""
    names = [k.label, *k.synonyms]
    for ps in p.skills:
        if (k.skill_id is not None and ps.skill_id == k.skill_id) or any(
                norm(ps.label) == norm(n) for n in names):
            return 1.0, ps.evidence or ps.label
    for n in names:
        if _has_word(text, n):
            return 1.0, n
    if any(ps.skill_id in k.related for ps in p.skills):
        return 0.6, None
    return 0.0, None


def _skills(skills: list[BriefSkill], p: PoolProfile, text: str) -> float | None:
    if not skills:
        return None
    return sum(skill_match(k, p, text)[0] for k in skills) / len(skills)


def _years(p: PoolProfile) -> float | None:
    return None if p.months is None else p.months / 12


def hard_filtered(b: Brief, p: PoolProfile, coords: dict[int, Coords]) -> bool:
    """Drop the candidate (§7.1.1). Unknown values never fail a hard filter."""
    years = _years(p)
    if years is not None:
        if b.experience_min is not None and years < b.experience_min - 1:
            return True
        if b.experience_max is not None and years > b.experience_max + 4:
            return True
    company = norm(p.current_company)
    if company and any(norm(x) == company for x in b.excluded_companies):
        return True
    if b.work_mode in ("onsite", "hybrid") and b.locations and p.place_id in coords:
        here = coords[p.place_id]
        near = [coords[x.place_id] for x in b.locations if x.place_id in coords]
        radius = {x.place_id: x.radius_km for x in b.locations}
        if near and not any(
                x.place_id == p.place_id or (x.place_id in coords and _km(
                    here, coords[x.place_id]) <= radius[x.place_id]) for x in b.locations):
            return True
    return False


def features(b: Brief, p: PoolProfile, coords: dict[int, Coords]) -> Features:
    text = _text(p)
    # title: same title or an alternative name 1.0, else trigram closeness of the best role
    titles = [norm(t) for t in (p.current_title, *(e.title for e in p.experiences[:2])) if t]
    wanted = [norm(t) for t in (b.title, *b.alternatives) if t]
    title = None
    if titles and wanted:
        title = 1.0 if any(t in wanted for t in titles) else max(
            similarity(t, w) for t in titles for w in wanted)
    # experience: inside the range 1.0, −0.2 per year outside it
    years, experience = _years(p), None
    if years is not None and (b.experience_min is not None or b.experience_max is not None):
        lo = b.experience_min if b.experience_min is not None else 0
        hi = b.experience_max if b.experience_max is not None else 99
        off = lo - years if years < lo else years - hi if years > hi else 0
        experience = max(0.0, 1 - 0.2 * off)
    # location: same city 1.0, within radius 0.8, same country and remote/hybrid 0.6, else 0.3
    location = None
    if b.locations and p.place_id is not None:
        if any(x.place_id == p.place_id for x in b.locations):
            location = 1.0
        elif p.place_id in coords and any(
                x.place_id in coords and _km(coords[p.place_id], coords[x.place_id])
                <= x.radius_km for x in b.locations):
            location = 0.8
        elif b.work_mode in ("remote", "hybrid") and any(
                x.place_id in coords and coords[x.place_id].country_code == p.country_code
                for x in b.locations):
            location = 0.6
        else:
            location = 0.3
    elif b.work_mode == "remote" and not b.locations:
        location = 1.0
    return Features(must_have=_skills(b.must_have, p, text), title=title, experience=experience,
                    semantic=None,  # embeddings arrive with the chosen model (§9.4)
                    nice_to_have=_skills(b.nice_to_have, p, text), location=location,
                    recency=_recency(b, p))


def _recency(b: Brief, p: PoolProfile) -> float | None:
    """1.0 when the matching title or a must-have is in the current or latest role; 0.5 in a
    role of the last 3 years; 0.2 older."""
    if not p.experiences:
        return None
    wanted = [b.title, *b.alternatives]
    skills = [n for k in b.must_have for n in (k.label, *k.synonyms)]

    def fits(title: str, description: str | None) -> bool:
        words = " " + norm(f"{title} {description or ''}") + " "
        return any(similarity(norm(title), norm(w)) >= 0.5 for w in wanted) or any(
            _has_word(words, n) for n in skills)

    latest = p.experiences[0]
    if fits(latest.title, latest.description):
        return 1.0
    cutoff = date.today().replace(year=date.today().year - 3)
    for e in p.experiences[1:]:
        if fits(e.title, e.description):
            return 0.5 if e.is_current or (e.end is not None and e.end >= cutoff) else 0.2
    return 0.2


def feature_score(f: Features, weights: dict[str, float] = WEIGHTS) -> float:
    values = f.model_dump()
    return sum(w * (values[k] if values[k] is not None else NEUTRAL) for k, w in weights.items())


def rule_coverage(b: Brief, p: PoolProfile) -> list[CoverageItem]:
    """Must-have coverage from the rules alone (no AI): present with the words that show it,
    partial for a related skill, else missing."""
    text, out = _text(p), []
    for k in b.must_have:
        value, evidence = skill_match(k, p, text)
        status: CoverageStatus = ("present" if value == 1.0 else "partial" if value > 0
                                  else "missing")
        out.append(CoverageItem(skill=k.label, status=status, evidence=evidence))
    return out


# --- After the LLM (§7.4) -----------------------------------------------------------------

def grounded(evidence: str, profile_text: str) -> bool:
    """The quote is in the profile: exactly (case and spaces aside) or nearly (trigram
    similarity ≥ 0.9 with a stretch of the same length)."""
    e = norm(evidence)
    if not e:
        return False
    if e in profile_text:
        return True
    words, n = profile_text.split(), len(e.split())
    return any(similarity(e, " ".join(words[i:i + n])) >= 0.9
               for i in range(max(1, len(words) - n + 1)))


def checked(r: Ranked, b: Brief, profile_text: str) -> tuple[int, list[CoverageItem],
                                                             list[str], list[str]]:
    """Grounding check + coverage guard: (llm score, coverage, reasons, concerns).
    Unverifiable evidence is marked unverified and reasons naming that skill are dropped;
    below 50% verified must-have coverage the score is capped at 60."""
    coverage, doubtful = [], []
    for c in r.coverage:
        status: CoverageStatus = c.status
        if c.status != "missing" and not (c.evidence and grounded(c.evidence, profile_text)):
            status = "unverified"
            doubtful.append(norm(c.skill))
        coverage.append(CoverageItem(skill=c.skill, status=status,
                                     evidence=c.evidence if status != "missing" else None))
    reasons = [x for x in r.reasons if not any(d and d in norm(x) for d in doubtful)]
    must = {norm(k.label) for k in b.must_have}
    verified = sum(1 for c in coverage if norm(c.skill) in must and c.status in (
        "present", "partial"))
    score = r.score
    if must and verified / len(must) < 0.5:
        score = min(score, 60)
    return score, coverage, reasons[:3], r.concerns[:3]


def final(feature: float, llm: int | None) -> int:
    """§7.4: 40% rules, 60% AI; rules alone when the AI didn't run."""
    if llm is None:
        return round(100 * feature)
    return round(0.4 * 100 * feature + 0.6 * llm)


# --- Learning from decisions (§7.6, no LLM) ------------------------------------------------

# Which feature a reject reason points at. "other" points at none.
REASON_FEATURES = {"too_junior": ["experience"], "too_senior": ["experience"],
                   "missing_skill": ["must_have"], "wrong_location": ["location"],
                   "wrong_background": ["title", "semantic"]}
LOW, HIGH = 0.02, 0.50
LEARN_EVERY = 5  # decisions between two comparisons of accepted and rejected candidates


def bounded(weights: dict[str, float]) -> dict[str, float]:
    """Each weight within [LOW, HIGH], summing to 1 (a few rounds: renormalising can push a
    clamped weight back out)."""
    w = dict(weights)
    for _ in range(10):
        total = sum(w.values())
        w = {k: v / total for k, v in w.items()}
        if all(LOW - 1e-9 <= v <= HIGH + 1e-9 for v in w.values()):
            break
        w = {k: min(HIGH, max(LOW, v)) for k, v in w.items()}
    return {k: round(v, 4) for k, v in w.items()}


def after_reject(weights: dict[str, float], reason: str | None) -> dict[str, float]:
    """A reject reason makes its feature count 15% more."""
    keys = REASON_FEATURES.get(reason or "", [])
    if not keys:
        return weights
    return bounded({k: v * (1.15 if k in keys else 1) for k, v in weights.items()})


def after_batch(weights: dict[str, float], accepted: list[Features],
                rejected: list[Features]) -> dict[str, float]:
    """Move weights 10% toward the features where accepted candidates score higher than
    rejected ones. Needs both groups."""
    if not accepted or not rejected:
        return weights

    def mean(group: list[Features], k: str) -> float:
        values = [getattr(f, k) for f in group]
        return sum(v if v is not None else NEUTRAL for v in values) / len(values)

    gaps = {k: max(0.0, mean(accepted, k) - mean(rejected, k)) for k in weights}
    total = sum(gaps.values())
    if total == 0:
        return weights
    return bounded({k: 0.9 * v + 0.1 * gaps[k] / total for k, v in weights.items()})
