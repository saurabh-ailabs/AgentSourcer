"""External sources for sourcing runs (PRD §9, SOURCING_AI_SPEC §4) and their workspace
settings. A workspace may add its own GitHub token (without one GitHub is searched with its
free limits) and a Brave Search API key for X-ray (without one X-ray is skipped). Keys are
checked with the provider and stored encrypted. Stack Exchange and ORCID need no key. Job
board accounts (Naukri, Indeed, Dice) can be saved too, ready for when their connectors are
built."""

import json
import logging
from uuid import UUID

import httpx
from sqlalchemy import text
from uuid_utils.compat import uuid7

from app.core import crypto
from app.core.tenant import tenant_session
from app.modules.bank.schemas import ExternalProfile
from app.modules.connectors import sources
from app.modules.connectors.schemas import (
    BoardAccountIn,
    BoardKey,
    KeyedSource,
    SearchQuery,
    SourceChoice,
    SourcesStatus,
    TokenIn,
    TokenStatus,
)
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, Forbidden

log = logging.getLogger(__name__)
KEYS = list(sources.SOURCES)
BOARDS = ["naukri", "indeed", "dice"]  # need the workspace's own account; no connector yet


def _admin(current: CurrentSession) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, "integrations.manage"):
        raise Forbidden
    return current.tenant_id


def status(current: CurrentSession) -> SourcesStatus:
    with tenant_session(_admin(current)) as s:
        rows = {r.connector_key: r for r in s.execute(text(
            "SELECT connector_key, last4, updated_by, updated_at FROM connectors.connector_configs"
            " WHERE tenant_id IS NOT NULL AND credentials_encrypted IS NOT NULL"))}
        names = identity.names(s, [r.updated_by for r in rows.values() if r.updated_by])

    def one(key: str) -> TokenStatus:
        r = rows.get(key)
        if r is None:
            return TokenStatus(has_token=False, last4=None, updated_by_name=None, updated_at=None)
        return TokenStatus(has_token=True, last4=r.last4, updated_by_name=names.get(r.updated_by),
                           updated_at=r.updated_at)
    return SourcesStatus(github=one("github"), xray=one("xray"), naukri=one("naukri"),
                         indeed=one("indeed"), dice=one("dice"))


def _token_works(key: KeyedSource, token: str) -> bool:
    """The provider accepts it. GitHub: the free rate-limit call (a token is only for higher
    limits on public data). Brave: one one-result search (uses one query of the plan)."""
    try:
        with sources.client() as c:
            if key == "github":
                r = c.get("https://api.github.com/rate_limit",
                          headers={"Authorization": f"Bearer {token}",
                                   "Accept": "application/vnd.github+json"})
                return r.status_code == 200 and r.json().get("resources", {}).get(
                    "core", {}).get("limit", 0) > 60
            r = c.get(sources.BRAVE_URL, params={"q": "software engineer", "count": 1},
                      headers={"X-Subscription-Token": token, "Accept": "application/json"})
            return r.status_code == 200
    except httpx.HTTPError:
        return False


def _save(current: CurrentSession, tenant_id: UUID, key: str, value: str, last4: str,
          action: str) -> None:
    blob, key_id = crypto.encrypt("connector_token", value)
    with tenant_session(tenant_id) as s:
        s.execute(text(
            "INSERT INTO connectors.connector_configs (id, tenant_id, connector_key,"
            " credentials_encrypted, key_id, last4, updated_by) VALUES (:id, :t, :c, :b,"
            " :k, :l4, :u) ON CONFLICT (tenant_id, connector_key) DO UPDATE SET"
            " credentials_encrypted = EXCLUDED.credentials_encrypted, key_id = EXCLUDED.key_id,"
            " last4 = EXCLUDED.last4, updated_by = EXCLUDED.updated_by, updated_at = now()"),
            {"id": uuid7(), "t": tenant_id, "c": key, "b": blob, "k": key_id,
             "l4": last4, "u": current.user_id})
        identity.audit(s, current, action, "tenant", tenant_id, {"connector": key})


def set_token(current: CurrentSession, key: KeyedSource, body: TokenIn) -> SourcesStatus:
    tenant_id = _admin(current)
    token = body.token.strip()
    if not _token_works(key, token):
        raise Conflict("invalid_token")
    _save(current, tenant_id, key, token, token[-4:], "connector_token.set")
    return status(current)


def set_account(current: CurrentSession, key: BoardKey, body: BoardAccountIn) -> SourcesStatus:
    """Saved encrypted, as one JSON value. shortcut: not checked with the board (no
    connector or API access yet); check it here when the board's connector is built."""
    tenant_id = _admin(current)
    secret = body.secret.strip()
    value = json.dumps({"account_id": body.account_id.strip(), "secret": secret})
    _save(current, tenant_id, key, value, secret[-4:], "connector_account.set")
    return status(current)


def remove_token(current: CurrentSession, key: KeyedSource | BoardKey) -> SourcesStatus:
    tenant_id = _admin(current)
    with tenant_session(tenant_id) as s:
        s.execute(text("DELETE FROM connectors.connector_configs WHERE tenant_id IS NOT NULL"
                       " AND connector_key = :c"), {"c": key})
        identity.audit(s, current, "connector_token.removed", "tenant", tenant_id,
                       {"connector": key})
    return status(current)


def _tokens(tenant_id: UUID) -> dict[str, str]:
    with tenant_session(tenant_id) as s:
        rows = s.execute(text(
            "SELECT connector_key, credentials_encrypted, key_id FROM connectors.connector_configs"
            " WHERE tenant_id IS NOT NULL AND credentials_encrypted IS NOT NULL"
            " AND connector_key = ANY(:k)"), {"k": KEYS}).all()
    return {r.connector_key: crypto.decrypt("connector_token", r.credentials_encrypted, r.key_id)
            for r in rows}


def choices(tenant_id: UUID, countries: list[str], title: str) -> list[SourceChoice]:
    """Every source, the ones suited to the job's countries and role first (PRD §9.3). A
    workspace's own rows for a region replace the global ones; a country with no rows falls
    back to '*'. Role boosts add to the region's list."""
    families = sources.role_families(title)
    with tenant_session(tenant_id) as s:
        rows = s.execute(text(
            "SELECT tenant_id, region_code, role_family, connector_key, position"
            " FROM connectors.region_connector_map WHERE region_code = ANY(:r)"
            " AND (role_family IS NULL OR role_family = ANY(:f))"),
            {"r": [*countries, "*"], "f": families}).all()
        keyed = set(s.execute(text(
            "SELECT connector_key FROM connectors.connector_configs WHERE tenant_id IS NOT NULL"
            " AND credentials_encrypted IS NOT NULL")).scalars())
    own = {(r.region_code, r.role_family) for r in rows if r.tenant_id}
    rows = [r for r in rows if r.tenant_id or (r.region_code, r.role_family) not in own]
    here = [c for c in countries if any(r.region_code == c and r.role_family is None
                                         for r in rows)] or ["*"]
    picked = sorted((r for r in rows if r.region_code in here
                     or (r.role_family and r.region_code == "*")),
                    key=lambda r: (r.role_family is not None, r.position))
    order = list(dict.fromkeys([r.connector_key for r in picked if r.connector_key in
                                KEYS + BOARDS]))

    def needs(key: str) -> str | None:
        if key in BOARDS:
            return "connector" if key in keyed else "account"
        return "key" if key == "xray" and key not in keyed else None
    return [SourceChoice.model_validate({"key": k, "recommended": k in order,
                                         "needs": needs(k)})
            for k in order + [k for k in KEYS + BOARDS if k not in order]]


def search(tenant_id: UUID, q: SearchQuery, want: int, keys: list[str] | None = None
           ) -> tuple[list[ExternalProfile], dict[str, int]]:
    """Ask each source in turn, cheapest first, until there are `want` people (§4.1 stopping
    rule). A source that fails or says stop is skipped for this run; the run carries on.
    Only the sources in `keys` (all when None), still cheapest first.
    Returns the people and how many each source gave.
    shortcut: sources run one after another, not in parallel, and results aren't cached;
    parallel calls and a query cache come when runs feel slow or limits are reached."""
    tokens = _tokens(tenant_id)
    found: list[ExternalProfile] = []
    counts: dict[str, int] = {}
    for key, fn in sources.SOURCES.items():
        if keys is not None and key not in keys:
            continue
        if len(found) >= want:
            break
        try:
            got = fn(q, want - len(found), tokens)
        except (sources.Limited, httpx.HTTPError) as e:
            log.info("connector %s skipped: %s", key, type(e).__name__)  # no personal data
            got = []
        counts[key] = len(got)
        found += got
    return found, counts
