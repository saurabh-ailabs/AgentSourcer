"""The public sources (PRD §9.1, SOURCING_AI_SPEC §4.1): GitHub, Stack Exchange, ORCID, and
X-ray through the Brave Search API when the workspace added a key.

Official APIs only, each within its published limits: when a source says stop (rate limit,
backoff, quota), that source stops for the run. Nothing logs in, scrapes or works around a
limit (PRD §9.5). Public profile data only, never contact details: GitHub's Acceptable Use
Policy forbids using its user data to sell personal information to recruiters, so we keep the
profile page and the skill evidence, and recruiters reach people through their public pages.
"""

import logging
import re
from collections.abc import Callable
from typing import Any

import httpx

from app.modules.bank.schemas import ExternalProfile, ExternalSkill
from app.modules.connectors.schemas import QuerySkill, SearchQuery

transport: httpx.BaseTransport | None = None  # tests put a fake here
# httpx logs every URL at INFO, and ours name people (logins, user ids): no personal data in logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
TIMEOUT = 10.0
AGENT = "talent-sourcing/1.0"


class Limited(Exception):
    """The source asked us to stop (rate limit, backoff or quota)."""


def client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT, transport=transport, follow_redirects=False,
                        headers={"User-Agent": AGENT})


def _city_of(location: str | None, q: SearchQuery) -> int | None:
    """The brief's city named in a free-text location, if any."""
    text = (location or "").lower()
    return next((pid for pid, name in q.cities if name.lower() in text), None)


# --- GitHub ---------------------------------------------------------------------------------

# Brief skills GitHub knows as a repository language (it searches users by language).
GITHUB_LANGUAGES = {
    "python", "java", "javascript", "typescript", "go", "rust", "c++", "c#", "c", "ruby", "php",
    "kotlin", "swift", "scala", "r", "dart", "elixir", "haskell", "shell", "julia", "matlab",
    "perl", "lua", "objective-c", "clojure", "erlang", "groovy", "html", "css", "vue",
    "solidity", "jupyter notebook", "hcl", "f#", "ocaml", "zig", "powershell",
}


def _gh(c: httpx.Client, url: str, token: str | None, **params: Any) -> Any:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = c.get(url, params=params, headers=headers)
    if r.status_code in (403, 429):  # out of calls for now: GitHub says when to come back
        raise Limited
    r.raise_for_status()
    return r.json()


def github(q: SearchQuery, want: int, token: str | None) -> list[ExternalProfile]:
    """Users by language and city, then each user's profile and recent repositories for skill
    evidence. Without a token GitHub allows ~10 searches a minute and 60 calls an hour, so a
    run looks at fewer people (8 instead of 25)."""
    langs = [k for k in q.skills if k.label.lower() in GITHUB_LANGUAGES]
    if not langs:
        return []  # nothing GitHub can search by
    query = f"language:{_quote(langs[0].label)} repos:>2"
    if q.cities:
        query += f" location:{_quote(q.cities[0][1])}"
    cap = min(want, 25 if token else 8)
    out: list[ExternalProfile] = []
    with client() as c:
        found = _gh(c, "https://api.github.com/search/users", token, q=query,
                    per_page=cap, sort="followers")
        try:
            for item in found.get("items", [])[:cap]:
                login = item["login"]
                u = _gh(c, f"https://api.github.com/users/{login}", token)
                if u.get("type") != "User":
                    continue
                repos = _gh(c, f"https://api.github.com/users/{login}/repos", token,
                            sort="pushed", per_page=30)
                out.append(_github_profile(q, u, repos))
        except Limited:
            pass  # keep the people already read
    return out


def _quote(v: str) -> str:
    return f'"{v}"' if re.search(r"\s", v) else v


def _github_profile(q: SearchQuery, u: dict[str, Any], repos: list[dict[str, Any]]
                    ) -> ExternalProfile:
    own = [r for r in repos if not r.get("fork")]
    skills = []
    for k in q.skills:
        name = k.label.lower()
        n = sum(1 for r in own if (r.get("language") or "").lower() == name
                or name in [t.lower() for t in r.get("topics") or []])
        if n:
            skills.append(ExternalSkill(skill_id=k.skill_id, label=k.label,
                                        evidence=f"{n} public GitHub repositories in {k.label}"))
    blog = (u.get("blog") or "").strip()
    return ExternalProfile(
        connector_key="github", external_id=str(u["id"]), url=u["html_url"],
        full_name=(u.get("name") or u["login"]).strip(), headline=(u.get("bio") or None),
        current_company=(u.get("company") or "").lstrip("@").strip() or None,
        place_id=_city_of(u.get("location"), q), skills=skills,
        links=[blog if "//" in blog else f"https://{blog}"] if blog else [],
        raw={k: u.get(k) for k in ("login", "id", "name", "company", "location", "bio",
                                   "public_repos", "followers", "created_at", "updated_at")},
        can_share=True)


# --- Stack Exchange ---------------------------------------------------------------------------

def _se(c: httpx.Client, path: str, **params: Any) -> Any:
    r = c.get(f"https://api.stackexchange.com/2.3/{path}",
              params={"site": "stackoverflow", **params})
    if r.status_code in (400, 429, 502) and "throttle" in r.text.lower():
        raise Limited
    r.raise_for_status()
    data = r.json()
    if data.get("backoff") or data.get("quota_remaining", 1) <= 0:
        raise Limited  # it asks us to wait: stop for this run (and keep what came back)
    return data


def stackexchange(q: SearchQuery, want: int) -> list[ExternalProfile]:
    """Top Stack Overflow answerers for each must-have skill (its tag), kept when their
    profile names one of the brief's cities (or when the job has no city)."""
    musts = [k for k in q.skills if k.must][:3]
    if not musts:
        return []
    best: dict[int, tuple[dict[str, Any], list[tuple[QuerySkill, int]]]] = {}
    with client() as c:
        try:
            for k in musts:
                tag = re.sub(r"\s+", "-", k.label.strip().lower())
                data = _se(c, f"tags/{tag}/top-answerers/all_time", pagesize=50)
                for item in data.get("items", []):
                    uid = item["user"].get("user_id")
                    if uid is None:
                        continue
                    best.setdefault(uid, (item["user"], []))[1].append((k, item.get("score", 0)))
            if best:
                ids = ";".join(str(x) for x in list(best)[:100])
                for u in _se(c, f"users/{ids}", pagesize=100).get("items", []):
                    if u["user_id"] in best:
                        best[u["user_id"]] = (u, best[u["user_id"]][1])
        except (Limited, httpx.HTTPStatusError):
            pass
    out = []
    for u, tags in best.values():
        place = _city_of(u.get("location"), q)
        if q.cities and place is None:
            continue
        out.append(ExternalProfile(
            connector_key="stackexchange", external_id=str(u["user_id"]), url=u["link"],
            full_name=_unescape(u.get("display_name") or ""), place_id=place,
            skills=[ExternalSkill(skill_id=k.skill_id, label=k.label,
                                  evidence=f"Top {k.label} answerer on Stack Overflow"
                                           f" (answer score {score})") for k, score in tags],
            links=[u["website_url"]] if u.get("website_url") else [],
            raw={k: u.get(k) for k in ("user_id", "display_name", "location", "reputation",
                                       "creation_date", "last_access_date")},
            can_share=True))
    return [x for x in out if x.full_name][:want]


def _unescape(v: str) -> str:
    return v.replace("&#39;", "'").replace("&amp;", "&").replace("&quot;", '"')


# --- ORCID ----------------------------------------------------------------------------------

RESEARCH = re.compile(r"\b(research|researcher|scientist|professor|postdoc|post-doctoral|"
                      r"phd|lecturer|academic|fellow)\b", re.IGNORECASE)
TECH = re.compile(r"\b(engineer|engineering|developer|programmer|software|devops|sre|data|"
                  r"machine learning|ml|ai|qa|tester|architect|full[- ]?stack|front[- ]?end|"
                  r"back[- ]?end|mobile|android|ios|cloud|security|it)\b", re.IGNORECASE)
DESIGN = re.compile(r"\b(designer|design|ux|ui|illustrator|animator)\b", re.IGNORECASE)


def role_families(title: str) -> list[str]:
    """Role families for the role-aware source boosts (§9.3), from the title's words."""
    return [f for f, rx in (("tech", TECH), ("research", RESEARCH), ("design", DESIGN))
            if rx.search(title)]


def orcid(q: SearchQuery, want: int) -> list[ExternalProfile]:
    """Researchers by keyword, for research roles only (§9.3 role-aware sources)."""
    musts = [k for k in q.skills if k.must][:2]
    if not RESEARCH.search(q.title) or not musts:
        return []
    terms = " AND ".join(f'keyword:"{k.label}"' for k in musts)
    with client() as c:
        r = c.get("https://pub.orcid.org/v3.0/expanded-search/",
                  params={"q": terms, "rows": min(want, 50)},
                  headers={"Accept": "application/json"})
        if r.status_code in (429, 503):
            return []
        r.raise_for_status()
        rows = r.json().get("expanded-result") or []
    out = []
    for x in rows:
        name = " ".join(p for p in (x.get("given-names"), x.get("family-names")) if p).strip()
        if not name:
            continue
        places = x.get("institution-name") or []
        out.append(ExternalProfile(
            connector_key="orcid", external_id=x["orcid-id"],
            url=f"https://orcid.org/{x['orcid-id']}", full_name=name,
            headline=", ".join(places[:2]) or None, current_company=places[0] if places else None,
            skills=[ExternalSkill(skill_id=k.skill_id, label=k.label,
                                  evidence=f"ORCID keyword {k.label}") for k in musts],
            raw={"orcid": x["orcid-id"], "institutions": places[:5]}, can_share=True))
    return out


# --- X-ray (search API: Brave) ------------------------------------------------------------

BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
XRAY_QUERIES = 3  # per run: each query uses one of the workspace's paid search credits


def xray_queries(q: SearchQuery) -> list[str]:
    """Public LinkedIn profiles for the title, must-haves and city (§4.1), then variants that
    drop one must-have each."""
    musts = [k.label for k in q.skills if k.must][:3]
    city = f' "{q.cities[0][1]}"' if q.cities else ""
    base = f'site:linkedin.com/in "{q.title}"'
    out = [base + "".join(f' "{m}"' for m in musts) + city]
    for drop in musts[:XRAY_QUERIES - 1]:
        out.append(base + "".join(f' "{m}"' for m in musts if m != drop) + city)
    return list(dict.fromkeys(out))[:XRAY_QUERIES]


def xray(q: SearchQuery, want: int, key: str) -> list[ExternalProfile]:
    """Profile pages found through the search API, kept to what the result shows: the
    page's title and snippet (PRD §9.6). Never opens the page itself."""
    out: dict[str, ExternalProfile] = {}
    with client() as c:
        for query in xray_queries(q):
            if len(out) >= want:
                break
            params: dict[str, Any] = {"q": query, "count": 20}
            if q.country_code:  # the search API's own region setting (§9.3)
                params["country"] = q.country_code
            r = c.get(BRAVE_URL, params=params,
                      headers={"X-Subscription-Token": key, "Accept": "application/json"})
            if r.status_code in (402, 429):
                break  # out of credits or calls for now: stop for this run
            r.raise_for_status()
            for item in (r.json().get("web") or {}).get("results", []):
                x = _xray_profile(q, item)
                if x and x.external_id not in out:
                    out[x.external_id] = x
    return list(out.values())[:want]


_LINKEDIN = re.compile(r"^https://(?:[a-z]{2,3}\.)?linkedin\.com/in/([^/?#]+)/?$")
_TAGS = re.compile(r"<[^>]+>")


def _xray_profile(q: SearchQuery, item: dict[str, Any]) -> ExternalProfile | None:
    m = _LINKEDIN.match(item.get("url") or "")
    title = _unescape(_TAGS.sub("", item.get("title") or ""))
    snippet = _unescape(_TAGS.sub("", item.get("description") or ""))
    parts = [p.strip() for p in re.split(r" [-–|] ", title) if p.strip()]
    if not m or not parts or parts[0].lower() == "linkedin":
        return None
    rest = [p for p in parts[1:] if p.lower() != "linkedin"]
    text = f"{title} {snippet}".lower()
    return ExternalProfile(
        connector_key="xray", external_id=m.group(1).lower(), url=item["url"],
        full_name=parts[0][:200], headline=" · ".join(rest) or None,
        current_title=rest[0] if rest else None,
        current_company=rest[1] if len(rest) > 1 else None,
        place_id=_city_of(text, q),
        skills=[ExternalSkill(skill_id=k.skill_id, label=k.label,
                              evidence=f"Search result for the profile mentions {k.label}")
                for k in q.skills if k.label.lower() in text],
        raw={"title": title, "snippet": snippet},
        can_share=False,  # a search snippet of a LinkedIn page: never to the common bank
        retention_days=90)


# Cheapest first (§4.1); X-ray last, as it spends the workspace's search credits. Each
# takes (query, how many wanted, the workspace's keys).
SOURCES: dict[str, Callable[[SearchQuery, int, dict[str, str]], list[ExternalProfile]]] = {
    "github": lambda q, want, keys: github(q, want, keys.get("github")),
    "stackexchange": lambda q, want, _keys: stackexchange(q, want),
    "orcid": lambda q, want, _keys: orcid(q, want),
    "xray": lambda q, want, keys: xray(q, want, keys["xray"]) if "xray" in keys else [],
}
