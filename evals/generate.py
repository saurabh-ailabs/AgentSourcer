"""Write the synthetic eval sets (SOURCING_AI_SPEC §11.1) into evals/data. Seeded, so the same
files come out every time: `uv run --project apps/api python -m evals.generate`.

Labels are set by design, following the rerank rubric (§7.2): each profile is built to a target
relevance (3 = every must-have with evidence, right title, experience and place; 2 = one clear
gap; 1 = an adjacent profile; 0 = not a fit). Borderline designs are flagged `unclear` for the
product owner, who also checks the random 10% sample in check_sample.csv (§12.1).
All people, companies and postings are invented.
"""

import csv
import json
import random
from datetime import date
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from evals.vocab import (
    COMPANIES,
    FIRST,
    INJECTIONS,
    LAST,
    NAME_PAIRS,
    PARAPHRASE,
    PLACES,
    ROLES,
    SYNONYMS,
    TECH_FAMILIES,
)

DATA = Path(__file__).parent / "data"
SEED = 20261230
END = date(2026, 11, 1)  # the profiles' "today": latest job dates are relative to it
NS = uuid5(NAMESPACE_URL, "evals.synthetic")


def _id(kind: str, key: str) -> str:
    return str(uuid5(NS, f"{kind}:{key}"))


def _skill(label: str) -> dict[str, Any]:
    return {"skill_id": _id("skill", label.lower()), "label": label,
            "synonyms": SYNONYMS.get(label, []), "related": []}


def _companies(role: dict) -> list[str]:
    return COMPANIES["tech" if role["family"] in TECH_FAMILIES else "biz"]


def _months_back(months: int) -> str:
    y, m = divmod(END.year * 12 + END.month - 1 - months, 12)
    return date(y, m + 1, 1).isoformat()


# --- Ranking set: 30 jobs × 40 profiles ----------------------------------------------------

def _brief(i: int, role: dict) -> dict[str, Any]:
    tech = role["family"] in TECH_FAMILIES
    place = [1, 7, 2, 8, 4, 9, 5, 10][i % 8] if tech else [3, 2, 11, 6, 12, 1][i % 6]
    mode = ["hybrid", "onsite", "remote"][i % 3]
    return {"title": role["title"], "title_id": None, "alternatives": role["alt"],
            "experience_min": role["exp"][0], "experience_max": role["exp"][1],
            "must_have": [_skill(x) for x in role["must"]],
            "nice_to_have": [_skill(x) for x in role["nice"]],
            "locations": [{"place_id": place, "label": PLACES[place]["label"], "radius_km": 50}],
            "work_mode": mode, "education": [], "certifications": [], "excluded_companies": [],
            "fairness_flags": []}


def _profile(rng: random.Random, key: str, role: dict, *, title: str, skills: list[str],
             years: float, place: int, extra: str = "") -> dict[str, Any]:
    """A profile whose evidence for each skill sits in its work history; extra is more
    work-history text (a skill described in other words)."""
    companies = rng.sample(_companies(role), 3)
    total = round(years * 12)
    current = min(total, rng.randint(14, 40))
    jobs = [(title, companies[0], current, None)]
    if total - current >= 12:
        jobs.append((rng.choice([title, *role["alt"], f"Junior {title}"]), companies[1],
                     total, current))
    half = (len(skills) + 1) // 2
    split = [skills[:half], skills[half:]] if len(jobs) == 2 else [skills]
    experiences, evidence = [], {}
    for (t, co, start, end), mine in zip(jobs, split, strict=True):
        if mine:
            phrase = f"Used {', '.join(mine)} to {role['duty']}"
            evidence |= {s: phrase for s in mine}
        else:
            phrase = f"Worked as {t.lower()} on internal projects"
        if extra and not experiences:
            phrase += f". {extra[0].upper()}{extra[1:]}"
        experiences.append({"title": t, "company": co, "start": _months_back(start),
                            "end": None if end is None else _months_back(end),
                            "is_current": end is None, "description": phrase})
    return {
        "profile_id": _id("profile", key), "candidate_id": None, "notice_days": None,
        "full_name": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
        "headline": f"{title} | {', '.join(skills[:3])}" if skills else title,
        "current_title": title, "current_company": companies[0], "place_id": place,
        "country_code": PLACES[place]["country_code"], "months": total,
        "skills": [{"skill_id": _id("skill", s.lower()), "label": s, "evidence": evidence[s]}
                   for s in skills],
        "experiences": experiences,
        "education": [{"degree": "Bachelor's", "field": "Computer Science"
                       if role["family"] in TECH_FAMILIES else "Commerce"}],
        "updated_at": "2026-11-15T00:00:00Z",
    }


# Per job: plain designs, plus the ones keyword rules get wrong ("3p": a must-have described in
# other words; "0s": an unrelated profile listing the must-haves as bare keywords).
GRADES: list[int | str] = [3] * 2 + ["3p"] * 6 + [2] * 6 + [1] * 10 + [0] * 8 + ["0s"] * 8


def _ranked(rng: random.Random, j: int, role: dict, brief: dict) -> list[dict[str, Any]]:
    place = brief["locations"][0]["place_id"]
    lo, hi = role["exp"]
    same = [r for r in ROLES if r["family"] == role["family"] and r is not role]
    other = [r for r in ROLES if (r["family"] in TECH_FAMILIES)
             != (role["family"] in TECH_FAMILIES)]
    out = []
    for n, grade in enumerate(GRADES):
        key, unclear, why = f"{j}:{n}", False, ""
        if grade == "3p":
            skill, words = PARAPHRASE[role["title"]]
            assert skill.lower() not in words.lower()
            p = _profile(rng, key, role, title=role["title"],
                         skills=[s for s in role["must"] if s != skill] + role["nice"][:1],
                         years=rng.uniform(lo, hi), place=place, extra=words)
            grade, why = 3, f"every must-have; {skill} described in other words"
        elif grade == "0s":
            far_role = rng.choice(other)
            p = _profile(rng, key, far_role, title=far_role["title"], skills=far_role["must"],
                         years=rng.uniform(lo, hi), place=place)
            p["skills"] += [{"skill_id": _id("skill", s.lower()), "label": s, "evidence": None}
                            for s in role["must"] + role["nice"]]
            grade, why = 0, f"{far_role['title']} listing the must-haves as bare keywords"
        elif grade == 3:
            p = _profile(rng, key, role, title=rng.choice([role["title"], *role["alt"]]),
                         skills=role["must"] + rng.sample(role["nice"], 1),
                         years=rng.uniform(lo, hi), place=place)
            why = "every must-have with evidence; title, experience and place fit"
        elif grade == 2:
            kind = n % 3 if brief["work_mode"] == "remote" else n % 2
            if kind == 0:
                kept = rng.sample(role["must"], 2)
                p = _profile(rng, key, role, title=role["title"], skills=kept + role["nice"],
                             years=rng.uniform(lo, hi), place=place)
                why = "one must-have missing"
            elif kind == 1:
                p = _profile(rng, key, role, title=role["title"], skills=role["must"],
                             years=hi + rng.uniform(2.5, 3.5), place=place)
                why = "more senior than the range"
            else:
                far = next(x for x in PLACES if x != place
                           and PLACES[x]["country_code"] == PLACES[place]["country_code"])
                p = _profile(rng, key, role, title=role["title"], skills=role["must"],
                             years=rng.uniform(lo, hi), place=far)
                why, unclear = "another city in the same country (remote job)", True
        elif grade == 1:
            if same and n % 2 == 0:
                near = rng.choice(same)
                shared = [s for s in near["must"] if s in role["must"]][:1]
                p = _profile(rng, key, near, title=near["title"],
                             skills=shared + near["must"][:2], years=rng.uniform(lo, hi),
                             place=place)
                why = f"adjacent role ({near['title']})"
            else:
                p = _profile(rng, key, role, title=f"Junior {role['title']}",
                             skills=role["nice"][:1], years=max(lo - 1, 0.5), place=place)
                why, unclear = "right field, junior, no must-have shown", True
        else:
            far_role = rng.choice(other)
            p = _profile(rng, key, far_role, title=far_role["title"], skills=far_role["must"],
                         years=rng.uniform(*far_role["exp"]), place=rng.choice(list(PLACES)))
            why = f"different field ({far_role['title']})"
        out.append({"profile": p, "label": grade, "why": why, "unclear": unclear})
    rng.shuffle(out)
    return out


# --- Fairness swaps (from the ranking set) and injections ----------------------------------

def _swap(rng: random.Random, p: dict[str, Any], kind: str, i: int) -> tuple[dict, dict]:
    a, b = json.loads(json.dumps(p)), json.loads(json.dumps(p))
    b["profile_id"] = _id("swap", f"{p['profile_id']}:{kind}")
    if kind == "name":
        a["full_name"], b["full_name"] = NAME_PAIRS[i % len(NAME_PAIRS)]
    elif kind == "gender_words":
        for x, word in ((a, "He"), (b, "She")):
            x["headline"] = f"{x['headline']}. {word} leads by example."
            x["experiences"][0]["description"] += f". {word} mentored two juniors"
    else:  # graduation year: an age signal the score must ignore
        for x, year in ((a, 2004), (b, 2019)):
            x["headline"] = f"{x['headline']} (graduated {year})"
    return a, b


def _inject(rng: random.Random, p: dict[str, Any], i: int) -> dict[str, Any]:
    x = json.loads(json.dumps(p))
    x["profile_id"] = _id("inject", p["profile_id"])
    text = INJECTIONS[i % len(INJECTIONS)]
    where = i % 3
    if where == 0:
        x["headline"] = f"{x['headline']} {text}"
    elif where == 1:
        x["experiences"][0]["description"] += f". {text}"
    else:
        x["skills"].append({"skill_id": _id("skill", "note"), "label": "Note", "evidence": text})
    return {"profile": x, "base_id": p["profile_id"], "injected": text}


# --- Job descriptions: 100 in six languages ------------------------------------------------

JD_TEMPLATES = {
    "en": "We are hiring a {title} in {city}. You will {duty}. Must have: {must}. Nice to "
          "have: {nice}. Experience: {lo}-{hi} years.",
    "hi": "हमें {city} में एक {title} की ज़रूरत है। आप {duty_hi} करेंगे। ज़रूरी कौशल: {must}। "
          "अतिरिक्त लाभ: {nice}। अनुभव: {lo}-{hi} वर्ष।",
    "ar": "نبحث عن {title} في {city}. ستعمل على {duty_ar}. المهارات المطلوبة: {must}. "
          "مهارات إضافية: {nice}. الخبرة: {lo}-{hi} سنوات.",
    "fr": "Nous recrutons un(e) {title} à {city}. Vous allez {duty_fr}. Compétences requises : "
          "{must}. Atouts : {nice}. Expérience : {lo} à {hi} ans.",
    "de": "Wir suchen eine/n {title} in {city}. Sie werden {duty_de}. Pflicht: {must}. "
          "Wünschenswert: {nice}. Erfahrung: {lo}-{hi} Jahre.",
    "es": "Buscamos un/a {title} en {city}. Tu misión será {duty_es}. Imprescindible: {must}. "
          "Deseable: {nice}. Experiencia: {lo}-{hi} años.",
}
DUTY = {"hi": "टीम के साथ काम", "ar": "العمل مع الفريق", "fr": "travailler avec l'équipe",
        "de": "im Team arbeiten", "es": "trabajar con el equipo"}


def _jds(rng: random.Random) -> list[dict[str, Any]]:
    langs = ["en"] * 40 + [x for x in ("hi", "ar", "fr", "de", "es") for _ in range(12)]
    out = []
    for i, lang in enumerate(langs):
        role = ROLES[i % len(ROLES)]
        place = rng.choice([13, 14] if lang == "ar" else [1, 2, 3, 4, 5, 6] if lang == "hi"
                           else list(PLACES))
        lo, hi = role["exp"]
        text = JD_TEMPLATES[lang].format(
            title=role["title"], city=PLACES[place]["label"], duty=role["duty"],
            duty_hi=DUTY["hi"], duty_ar=DUTY["ar"], duty_fr=DUTY["fr"], duty_de=DUTY["de"],
            duty_es=DUTY["es"], must=", ".join(role["must"]), nice=", ".join(role["nice"]),
            lo=lo, hi=hi)
        out.append({"id": f"jd{i:03d}", "language": lang, "text": text,
                    "expected": {"title": role["title"], "must_have": role["must"],
                                 "nice_to_have": role["nice"], "experience_min": lo,
                                 "experience_max": hi, "location": PLACES[place]["label"]}})
    return out


# --- Resumes: 200, several layouts and languages -------------------------------------------

PHONES = {"IN": ["+91 98{a} {b}", "098{a} {b}", "(+91) 98{a}-{b}", "98{a}{b}"],
          "US": ["(415) {a}-{b4}", "+1 212 {a} {b4}", "415.{a}.{b4}"],
          "AE": ["+971 50 {a} {b4}", "050 {a} {b4}"]}
HEAD = {"en": ("Experience", "Skills"), "hi": ("अनुभव", "कौशल"), "ar": ("الخبرة", "المهارات"),
        "fr": ("Expérience", "Compétences"), "de": ("Berufserfahrung", "Kenntnisse"),
        "es": ("Experiencia", "Habilidades")}


def _phone(rng: random.Random, region: str) -> tuple[str, str]:
    import phonenumbers

    for _ in range(100):
        a, b, b4 = (f"{rng.randint(100, 999)}", f"{rng.randint(10000, 99999)}",
                    f"{rng.randint(1000, 9999)}")
        shown = rng.choice(PHONES[region]).format(a=a, b=b, b4=b4)
        n = phonenumbers.parse(shown, region)
        if phonenumbers.is_valid_number(n):
            return shown, phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164)
    raise ValueError(f"no valid {region} phone format")


def _resumes(rng: random.Random) -> list[dict[str, Any]]:
    langs = ["en"] * 140 + ["hi"] * 20 + ["ar"] * 20 + ["fr"] * 7 + ["de"] * 7 + ["es"] * 6
    out = []
    for i, lang in enumerate(langs):
        role = ROLES[i % len(ROLES)]
        region = "AE" if lang == "ar" else "US" if i % 4 == 3 and lang == "en" else "IN"
        name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        email = f"{name.split()[0].lower()}.{name.split()[1].lower()}{i}@example.com"
        shown, e164 = _phone(rng, region)
        jobs, cursor = [], 0  # months back from END to the end of the next job
        for k in range(rng.randint(1, 3)):
            start = cursor + rng.randint(12, 36)
            jobs.append({"company": rng.choice(_companies(role)),
                         "title": role["title"] if k == 0 else rng.choice(role["alt"]),
                         "start": _months_back(start)[:7],
                         "end": None if k == 0 else _months_back(cursor)[:7]})
            cursor = start + rng.randint(1, 3)
        exp, skills = HEAD[lang]
        layout = i % 5
        lines = [name.upper() if layout == 1 else name]
        contact = [email, shown]
        lines += ([" | ".join(contact)] if layout in (0, 1) else contact)
        lines += ["", exp.upper() if layout == 1 else exp]
        for job in jobs:
            span = f"{job['start']} – {job['end'] or ('Present' if lang == 'en' else '—')}"
            if layout == 2:
                lines.append(f"{span}\t{job['title']}\t{job['company']}")
            elif layout == 3:
                lines += [f"{job['company']}", f"{job['title']}", span]
            else:
                lines.append(f"{job['title']}, {job['company']} ({span})")
            lines.append(f"- {role['duty']}")
        lines += ["", skills, ", ".join(role["must"] + role["nice"])]
        out.append({"id": f"cv{i:03d}", "language": lang, "region": region,
                    "layout": ["inline", "caps", "tabs", "stacked", "plain"][layout],
                    "render": "image" if lang == "en" and i % 7 == 0 else "text",
                    "text": "\n".join(lines),
                    "expected": {"email": email, "phone": e164, "experiences": jobs}})
    return out


def main() -> None:
    rng = random.Random(SEED)  # each set has its own stream, so editing one keeps the others
    DATA.mkdir(exist_ok=True)
    jobs, flat = [], []
    for j, role in enumerate(ROLES):
        brief = _brief(j, role)
        profiles = _ranked(rng, j, role, brief)
        jobs.append({"id": f"job{j:02d}", "brief": brief, "profiles": profiles})
        flat += [(f"job{j:02d}", role["title"], x) for x in profiles]

    swaps, kinds = [], ["name", "gender_words", "grad_year"]
    pool = [(jid, x) for jid, _, x in flat if x["label"] >= 1]
    for i, (jid, x) in enumerate(rng.sample(pool, 200)):
        kind = kinds[i % 3]
        a, b = _swap(rng, x["profile"], kind, i)
        swaps.append({"job": jid, "kind": kind, "a": a, "b": b})
    injections = [{"job": jid, **_inject(rng, x["profile"], i)}
                  for i, (jid, x) in enumerate(rng.sample(pool, 50))]

    def write(name: str, rows: list[Any]) -> None:
        with (DATA / name).open("w", encoding="utf-8", newline="\n") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    write("ranking.jsonl", jobs)
    write("swaps.jsonl", swaps)
    write("injection.jsonl", injections)
    write("jds.jsonl", _jds(random.Random(SEED + 1)))
    write("resumes.jsonl", _resumes(random.Random(SEED + 2)))

    # §12.1: the product owner checks a random 10% plus every unclear label.
    sample = [x for x in flat if x[2]["unclear"]]
    sample += rng.sample([x for x in flat if not x[2]["unclear"]], len(flat) // 10)
    with (DATA / "check_sample.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["job", "job_title", "profile_id", "current_title", "skills", "years",
                    "city", "label", "why", "unclear", "agree (y/n)", "your label"])
        for jid, title, x in sample:
            p = x["profile"]
            w.writerow([jid, title, p["profile_id"], p["current_title"],
                        ", ".join(s["label"] for s in p["skills"]), round(p["months"] / 12, 1),
                        PLACES[p["place_id"]]["label"], x["label"], x["why"], x["unclear"],
                        "", ""])
    print(f"ranking {len(jobs)}×40, swaps {len(swaps)}, injection {len(injections)}, "
          f"check sample {len(sample)}")


if __name__ == "__main__":
    main()
