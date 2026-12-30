"""The LLM gateway (ARCHITECTURE §8): the only code that calls an AI provider.

run(): response cache → pick the key (the workspace's own, else the platform's) → daily token
cap (platform key only: on its own key a workspace pays the provider itself) → provider call
→ schema check with one retry → call log row → cache. Prompts and outputs are never logged.
"""

import hashlib
import ipaddress
import json
import socket
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import litellm
import yaml
from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import crypto, events
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.identity import service as identity
from app.modules.identity.service import CurrentSession, Forbidden, NotFound
from app.modules.llm import schemas
from app.modules.llm.schemas import KeyIn, KeyStatus, Provider

_HERE = Path(__file__).parent
Reason = Literal["no_key", "budget", "provider", "invalid"]


class LlmUnavailable(Exception):
    """The task didn't run; callers fall back to their no-LLM path (rules only)."""

    def __init__(self, reason: Reason) -> None:
        super().__init__(reason)
        self.reason: Reason = reason


@dataclass(frozen=True)
class Task:
    name: str
    provider: str
    model: str
    prompt_version: str
    schema: type[BaseModel]
    max_tokens: int
    max_input_chars: int
    effort: str
    thinking: str
    cache_scope: Literal["tenant", "global"]
    cache_days: int

    @property
    def prompt(self) -> str:
        folder = self.name.replace(".", "_")
        return (_HERE / "prompts" / folder / f"{self.prompt_version}.md").read_text("utf-8")


@cache
def tasks() -> dict[str, Task]:
    raw = yaml.safe_load((_HERE / "tasks.yaml").read_text("utf-8"))
    return {name: Task(name=name, **{**cfg, "schema": getattr(schemas, cfg["schema"])})
            for name, cfg in raw.items()}


def _wire_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON schema for output_config.format, without the cosmetic `title` keys."""
    def strip(node: Any, fields: bool = False) -> Any:
        if isinstance(node, dict):  # a field may itself be named "title" (jd.parse)
            return {k: strip(v, k == "properties") for k, v in node.items()
                    if fields or k != "title"}
        return [strip(v) for v in node] if isinstance(node, list) else node
    return dict(strip(model.model_json_schema()))


# --- Keys ----------------------------------------------------------------------------------

@dataclass(frozen=True)
class Choice:
    """The provider a workspace call goes to. key is None only for a keyless own server."""
    provider: Provider
    key: str | None
    model: str | None  # None: the task config's model (Anthropic)
    base_url: str | None
    own: bool


def _choice(s: Session) -> Choice | None:
    """The workspace's own provider, else the platform's Anthropic key, else None."""
    row = s.execute(text("SELECT provider, key_encrypted, key_id, model, base_url"
                         " FROM llm.provider_keys")).first()
    if row:
        key = crypto.decrypt("llm_key", row.key_encrypted, row.key_id) if row.key_encrypted \
            else None
        return Choice(row.provider, key, row.model, row.base_url, own=True)
    if settings.anthropic_api_key:
        return Choice("anthropic", settings.anthropic_api_key, None, None, own=False)
    return None


def available(tenant_id: UUID) -> bool:
    """Whether AI tasks can run for this workspace (its own provider or the platform key)."""
    with tenant_session(tenant_id) as s:
        return _choice(s) is not None


def key_status(current: CurrentSession) -> KeyStatus:
    with tenant_session(_admin(current)) as s:
        row = s.execute(text(
            "SELECT provider, model, base_url, key_encrypted IS NOT NULL AS has_key, last4,"
            " updated_at, updated_by FROM llm.provider_keys")).first()
        who = identity.names(s, [row.updated_by]).get(row.updated_by) if row else None
    if not row:
        return KeyStatus(own_key=False, last4=None, updated_at=None,
                         platform_key=bool(settings.anthropic_api_key))
    return KeyStatus(own_key=True, provider=row.provider, model=row.model, base_url=row.base_url,
                     has_key=row.has_key, last4=row.last4, updated_at=row.updated_at,
                     updated_by_name=who, platform_key=bool(settings.anthropic_api_key))


_MODELS_URL = {"anthropic": "https://api.anthropic.com/v1/models",
               "openai": "https://api.openai.com/v1/models",
               "deepseek": "https://api.deepseek.com/models"}


def _public_url(url: str) -> bool:
    """A server address our API may call: not loopback, private or link-local (it would
    let a workspace reach our own network), except in local development."""
    if settings.llm_allow_private_urls:
        return True
    host = urlsplit(url).hostname
    if not host:
        return False
    try:
        addrs = {a[4][0] for a in socket.getaddrinfo(host, None)}
    except OSError:
        return False
    # shortcut: checked when saved, not per call (DNS could change later); pin the resolved
    # address per call if workspaces start using their own servers in production.
    return all(ipaddress.ip_address(str(a).split("%")[0]).is_global for a in addrs)


def _check_key(provider: Provider, api_key: str | None, base_url: str | None) -> bool:
    """A free call (list models) that proves the provider accepts this key before it's saved."""
    url = f"{base_url}/models" if provider == "openai_compatible" else _MODELS_URL[provider]
    headers = {"x-api-key": api_key or "", "anthropic-version": "2023-06-01"} \
        if provider == "anthropic" else ({"Authorization": f"Bearer {api_key}"} if api_key else {})
    try:
        r = httpx.get(url, timeout=10, headers=headers, follow_redirects=False)
    except httpx.HTTPError:
        return False
    return r.status_code == 200


def set_key(current: CurrentSession, body: KeyIn) -> KeyStatus:
    """Save the workspace's provider (replacing any other). Left-out key: keep the saved one."""
    tenant_id = _admin(current)
    if body.base_url and not _public_url(body.base_url):
        raise identity.Conflict("private_url")
    blob, key_id, last4, api_key = None, None, None, body.api_key
    if api_key is None:
        with tenant_session(tenant_id) as s:
            old = s.execute(text("SELECT provider, key_encrypted, key_id, last4"
                                 " FROM llm.provider_keys")).first()
        if old and old.provider == body.provider and old.key_encrypted:
            blob, key_id, last4 = old.key_encrypted, old.key_id, old.last4
            api_key = crypto.decrypt("llm_key", blob, key_id)
        elif body.provider != "openai_compatible":
            raise identity.Conflict("key_required")
    if not _check_key(body.provider, api_key, body.base_url):
        raise identity.Conflict("invalid_key")
    if api_key and blob is None:
        blob, key_id = crypto.encrypt("llm_key", api_key)
        last4 = api_key[-4:]
    with tenant_session(tenant_id) as s:
        s.execute(text("""
            INSERT INTO llm.provider_keys (tenant_id, provider, key_encrypted, key_id, last4,
              model, base_url, updated_by)
            VALUES (:t, :p, :k, :kid, :l4, :m, :b, :u)
            ON CONFLICT (tenant_id) DO UPDATE SET provider = EXCLUDED.provider,
              key_encrypted = EXCLUDED.key_encrypted, key_id = EXCLUDED.key_id,
              last4 = EXCLUDED.last4, model = EXCLUDED.model, base_url = EXCLUDED.base_url,
              updated_by = EXCLUDED.updated_by, updated_at = now()"""),
            {"t": tenant_id, "p": body.provider, "k": blob, "kid": key_id, "l4": last4,
             "m": body.model, "b": body.base_url, "u": current.user_id})
        identity.audit(s, current, "llm_key.set", "tenant", tenant_id, {"provider": body.provider})
    return key_status(current)


def reveal_key(current: CurrentSession) -> str:
    """The workspace's own key in full, for an admin checking it. Every reveal is audited."""
    tenant_id = _admin(current)
    with tenant_session(tenant_id) as s:
        c = _choice(s)
        if c is None or not c.own or c.key is None:
            raise NotFound
        identity.audit(s, current, "llm_key.revealed", "tenant", tenant_id,
                       {"provider": c.provider})
    return c.key


def remove_key(current: CurrentSession) -> KeyStatus:
    tenant_id = _admin(current)
    with tenant_session(tenant_id) as s:
        gone = s.execute(text("DELETE FROM llm.provider_keys RETURNING provider")).scalar()
        identity.audit(s, current, "llm_key.removed", "tenant", tenant_id,
                       {"provider": gone or ""})
    return key_status(current)


def _admin(current: CurrentSession) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, "integrations.manage"):
        raise Forbidden
    return current.tenant_id


# --- Budget --------------------------------------------------------------------------------

def _daily_limit(s: Session) -> int:
    limit = s.execute(text("SELECT limit_value FROM identity.quotas"
                           " WHERE metric = 'llm_tokens' AND period = 'day'")).scalar()
    return int(limit if limit is not None else settings.llm_daily_tokens)


def _tokens_left(s: Session) -> int:
    used = s.execute(text("SELECT used FROM identity.usage_counters WHERE metric = 'llm_tokens'"
                          " AND period_start = current_date")).scalar()
    return _daily_limit(s) - int(used or 0)


def _count(s: Session, tenant_id: UUID, tokens: int) -> None:
    used = int(s.execute(text("""
        INSERT INTO identity.usage_counters (tenant_id, metric, period_start, used)
        VALUES (:t, 'llm_tokens', current_date, :n)
        ON CONFLICT (tenant_id, metric, period_start)
        DO UPDATE SET used = identity.usage_counters.used + EXCLUDED.used RETURNING used"""),
        {"t": tenant_id, "n": tokens}).scalar_one())
    limit = _daily_limit(s)
    for percent in (100, 80):  # this call crossed the mark: say so once (PRD §5.7)
        if used - tokens < limit * percent / 100 <= used:
            events.emit(s, "llm.quota", percent=percent)
            break


# --- Run -----------------------------------------------------------------------------------

def _model(t: Task, c: Choice) -> str:
    return c.model or t.model


def _log(s: Session, tenant_id: UUID, t: Task, c: Choice, *, cache_hit: bool,
         valid: bool, usage: dict[str, int] | None = None, cost: float = 0,
         latency_ms: int = 0) -> None:
    u = usage or {}
    s.execute(text("""
        INSERT INTO llm.llm_calls (tenant_id, task, prompt_version, provider, model, key_source,
          input_tokens, output_tokens, cached_tokens, cost_usd, latency_ms, cache_hit, valid)
        VALUES (:t, :task, :pv, :prov, :m, :ks, :i, :o, :c, :cost, :lat, :hit, :valid)"""),
        {"t": tenant_id, "task": t.name, "pv": t.prompt_version, "prov": c.provider,
         "m": _model(t, c), "ks": "tenant" if c.own else "platform",
         "i": u.get("input", 0), "o": u.get("output", 0),
         "c": u.get("cached", 0), "cost": cost, "lat": latency_ms, "hit": cache_hit,
         "valid": valid})


def _call(t: Task, c: Choice, user_text: str) -> tuple[str | None, dict[str, int], float]:
    """One provider call. Returns (JSON text or None if unusable, token usage, cost in USD)."""
    if c.provider == "anthropic":
        resp = litellm.completion(
            model=f"anthropic/{t.model}", api_key=c.key, max_tokens=t.max_tokens, timeout=90,
            messages=[{"role": "system", "content": t.prompt},
                      {"role": "user", "content": user_text}],
            thinking={"type": t.thinking},
            # Sent as-is: current Claude models take effort and the output schema here.
            extra_body={"output_config": {"effort": t.effort, "format": {
                "type": "json_schema", "schema": _wire_schema(t.schema)}}},
        )
    else:
        # shortcut: one model for every task, JSON mode + the schema in the prompt (works on
        # OpenAI, DeepSeek and Ollama alike); not run through evals, so quality is unproven.
        system = (f"{t.prompt}\n\nReply with only one JSON object that matches this JSON"
                  f" Schema:\n{json.dumps(_wire_schema(t.schema))}")
        prefix = "deepseek" if c.provider == "deepseek" else "openai"
        resp = litellm.completion(
            model=f"{prefix}/{c.model}", api_key=c.key or "none", api_base=c.base_url,
            max_tokens=t.max_tokens, timeout=90, drop_params=True,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user_text}],
            response_format={"type": "json_object"},
        )
    usage = getattr(resp, "usage", None)
    tokens = {"input": getattr(usage, "prompt_tokens", 0) or 0,
              "output": getattr(usage, "completion_tokens", 0) or 0,
              "cached": getattr(usage, "cache_read_input_tokens", 0) or 0}
    try:
        cost = float(litellm.completion_cost(completion_response=resp))
    except Exception:  # unknown price: log tokens anyway
        cost = 0.0
    choice = resp.choices[0]
    # Refusals and schema_enforcement_failed come back as a non-"stop" finish: discard them.
    content = choice.message.content if choice.finish_reason == "stop" else None
    return content, tokens, cost


def run(tenant_id: UUID, task: str, data: str) -> BaseModel:
    """Run a task on text (already stripped of names and contacts by the caller). The tenant
    comes from the session or task payload, never from request input. The text is wrapped in
    a tag named after the task (<resume> for resume.structure): it is data, not instructions."""
    t = tasks()[task]
    tag = t.name.split(".")[0]
    user_text = f"<{tag}>\n{data[: t.max_input_chars]}\n</{tag}>"
    scope = str(tenant_id) if t.cache_scope == "tenant" else ""

    with tenant_session(tenant_id) as s:
        c = _choice(s)
        if c is None:
            raise LlmUnavailable("no_key")
        parts = [t.name, c.provider, _model(t, c), t.prompt_version, scope, user_text]
        key_hash = hashlib.sha256("\x1f".join(parts).encode()).digest()
        hit = s.execute(text("SELECT response FROM llm.llm_cache WHERE key_hash = :k"
                             " AND (expires_at IS NULL OR expires_at > now())"),
                        {"k": key_hash}).scalar()
        if hit is not None:
            _log(s, tenant_id, t, c, cache_hit=True, valid=True)
            return t.schema.model_validate(hit)
        if not c.own and _tokens_left(s) <= 0:
            raise LlmUnavailable("budget")

    result: BaseModel | None = None
    for _ in range(2):  # one repair retry (ARCHITECTURE §8)
        started = time.monotonic()
        try:
            content, usage, cost = _call(t, c, user_text)
        except Exception as e:  # provider down, bad key, timeout: never leak the message
            raise LlmUnavailable("provider") from e
        try:
            result = t.schema.model_validate(json.loads(content)) if content else None
        except (ValueError, ValidationError):
            result = None
        with tenant_session(tenant_id) as s:
            _log(s, tenant_id, t, c, cache_hit=False, valid=result is not None,
                 usage=usage, cost=cost, latency_ms=int((time.monotonic() - started) * 1000))
            if not c.own:
                _count(s, tenant_id, usage["input"] + usage["output"])
        if result is not None:
            break
    if result is None:
        raise LlmUnavailable("invalid")

    # shortcut: global-scope entries (tenant_id NULL) need the shared_writer role; add that
    # path with the first global task (query.synonym_expand).
    with tenant_session(tenant_id) as s:
        s.execute(text("""
            INSERT INTO llm.llm_cache (key_hash, tenant_id, task, model, response, expires_at)
            VALUES (:k, :t, :task, :m, CAST(:r AS jsonb), :exp)
            ON CONFLICT (key_hash) DO NOTHING"""),
            {"k": key_hash, "t": tenant_id if t.cache_scope == "tenant" else None,
             "task": t.name, "m": _model(t, c), "r": result.model_dump_json(),
             "exp": datetime.now(UTC) + timedelta(days=t.cache_days)})
    return result


def run_eval(task: str, data: str) -> tuple[BaseModel | None, dict[str, int]]:
    """The evals runner's call (SOURCING_AI_SPEC §11): the task exactly as production sends it,
    on the platform key, with no workspace, cache or budget. (result or None when the reply
    failed the schema after the retry, token usage)."""
    if not settings.anthropic_api_key:
        raise LlmUnavailable("no_key")
    t = tasks()[task]
    tag = t.name.split(".")[0]
    user_text = f"<{tag}>\n{data[: t.max_input_chars]}\n</{tag}>"
    c = Choice("anthropic", settings.anthropic_api_key, None, None, own=False)
    used = {"input": 0, "output": 0}
    for _ in range(2):  # the same one repair retry as run()
        try:
            content, usage, _cost = _call(t, c, user_text)
        except Exception as e:
            raise LlmUnavailable("provider") from e
        used = {k: used[k] + usage[k] for k in used}
        try:
            result = t.schema.model_validate(json.loads(content)) if content else None
        except (ValueError, ValidationError):
            result = None
        if result is not None:
            return result, used
    return None, used
