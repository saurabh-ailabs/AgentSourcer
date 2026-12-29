"""External sources for sourcing runs (PRD §9, SOURCING_AI_SPEC §4) and their workspace
settings. Today: a workspace may add its own GitHub token (encrypted); without one GitHub is
searched with its free limits. Stack Exchange and ORCID need no key."""

import logging
from uuid import UUID

import httpx
from sqlalchemy import text
from uuid_utils.compat import uuid7

from app.core import crypto
from app.core.tenant import tenant_session
from app.modules.bank.schemas import ExternalProfile
from app.modules.connectors import sources
from app.modules.connectors.schemas import GithubStatus, SearchQuery, SourcesStatus, TokenIn
from app.modules.identity import service as identity
from app.modules.identity.service import Conflict, CurrentSession, Forbidden

log = logging.getLogger(__name__)
KEYS = list(sources.SOURCES)


def _admin(current: CurrentSession) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, "integrations.manage"):
        raise Forbidden
    return current.tenant_id


def status(current: CurrentSession) -> SourcesStatus:
    with tenant_session(_admin(current)) as s:
        row = s.execute(text(
            "SELECT credentials_encrypted IS NOT NULL AS has_token, last4, updated_by,"
            " updated_at FROM connectors.connector_configs"
            " WHERE tenant_id IS NOT NULL AND connector_key = 'github'")).first()
        who = identity.names(s, [row.updated_by]).get(row.updated_by) if row and \
            row.updated_by else None
    if not row or not row.has_token:
        return SourcesStatus(github=GithubStatus(has_token=False, last4=None,
                                                 updated_by_name=None, updated_at=None))
    return SourcesStatus(github=GithubStatus(has_token=True, last4=row.last4,
                                             updated_by_name=who, updated_at=row.updated_at))


def _token_works(token: str) -> bool:
    """GitHub accepts it: the rate-limit call is free and works with a token that has no
    permissions (a token is only for higher limits on public data)."""
    try:
        with sources.client() as c:
            r = c.get("https://api.github.com/rate_limit",
                      headers={"Authorization": f"Bearer {token}",
                               "Accept": "application/vnd.github+json"})
    except httpx.HTTPError:
        return False
    return r.status_code == 200 and r.json().get("resources", {}).get("core", {}).get(
        "limit", 0) > 60


def set_github_token(current: CurrentSession, body: TokenIn) -> SourcesStatus:
    tenant_id = _admin(current)
    token = body.token.strip()
    if not _token_works(token):
        raise Conflict("invalid_token")
    blob, key_id = crypto.encrypt("connector_token", token)
    with tenant_session(tenant_id) as s:
        s.execute(text(
            "INSERT INTO connectors.connector_configs (id, tenant_id, connector_key,"
            " credentials_encrypted, key_id, last4, updated_by) VALUES (:id, :t, 'github', :b,"
            " :k, :l4, :u) ON CONFLICT (tenant_id, connector_key) DO UPDATE SET"
            " credentials_encrypted = EXCLUDED.credentials_encrypted, key_id = EXCLUDED.key_id,"
            " last4 = EXCLUDED.last4, updated_by = EXCLUDED.updated_by, updated_at = now()"),
            {"id": uuid7(), "t": tenant_id, "b": blob, "k": key_id, "l4": token[-4:],
             "u": current.user_id})
        identity.audit(s, current, "connector_token.set", "tenant", tenant_id,
                       {"connector": "github"})
    return status(current)


def remove_github_token(current: CurrentSession) -> SourcesStatus:
    tenant_id = _admin(current)
    with tenant_session(tenant_id) as s:
        s.execute(text("DELETE FROM connectors.connector_configs WHERE tenant_id IS NOT NULL"
                       " AND connector_key = 'github'"))
        identity.audit(s, current, "connector_token.removed", "tenant", tenant_id,
                       {"connector": "github"})
    return status(current)


def _github_token(tenant_id: UUID) -> str | None:
    with tenant_session(tenant_id) as s:
        row = s.execute(text(
            "SELECT credentials_encrypted, key_id FROM connectors.connector_configs"
            " WHERE tenant_id IS NOT NULL AND connector_key = 'github'")).first()
    if not row or row.credentials_encrypted is None:
        return None
    return crypto.decrypt("connector_token", row.credentials_encrypted, row.key_id)


def search(tenant_id: UUID, q: SearchQuery, want: int
           ) -> tuple[list[ExternalProfile], dict[str, int]]:
    """Ask each source in turn, cheapest first, until there are `want` people (§4.1 stopping
    rule). A source that fails or says stop is skipped for this run; the run carries on.
    Returns the people and how many each source gave.
    shortcut: sources run one after another, not in parallel, and results aren't cached;
    parallel calls and a query cache come when runs feel slow or limits are reached."""
    token = _github_token(tenant_id)
    found: list[ExternalProfile] = []
    counts: dict[str, int] = {}
    for key, fn in sources.SOURCES.items():
        if len(found) >= want:
            break
        try:
            got = fn(q, want - len(found), token)
        except (sources.Limited, httpx.HTTPError) as e:
            log.info("connector %s skipped: %s", key, type(e).__name__)  # no personal data
            got = []
        counts[key] = len(got)
        found += got
    return found, counts
