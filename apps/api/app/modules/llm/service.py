"""The LLM gateway (ARCHITECTURE §8): the only code that calls an AI provider.

run(): response cache → pick the key (the workspace's own, else the platform's) → daily token
cap (platform key only: on its own key a workspace pays the provider itself) → provider call
→ schema check with one retry → call log row → cache. Prompts and outputs are never logged.
"""

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import httpx
import litellm
import yaml
from pydantic import BaseModel, ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core import crypto
from app.core.config import settings
from app.core.tenant import tenant_session
from app.modules.identity import service as identity
from app.modules.identity.service import CurrentSession, Forbidden, NotFound
from app.modules.llm import schemas
from app.modules.llm.schemas import KeyStatus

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
    def strip(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k != "title"}
        return [strip(v) for v in node] if isinstance(node, list) else node
    return dict(strip(model.model_json_schema()))


# --- Keys ----------------------------------------------------------------------------------

def _own_key(s: Session) -> str | None:
    row = s.execute(text("SELECT key_encrypted, key_id FROM llm.provider_keys"
                         " WHERE provider = 'anthropic'")).first()
    return crypto.decrypt("llm_key", row[0], row[1]) if row else None


def key_status(current: CurrentSession) -> KeyStatus:
    with tenant_session(_admin(current)) as s:
        row = s.execute(text("SELECT last4, updated_at, updated_by FROM llm.provider_keys"
                             " WHERE provider = 'anthropic'")).first()
        who = identity.names(s, [row[2]]).get(row[2]) if row else None
    return KeyStatus(own_key=row is not None, last4=row[0] if row else None,
                     updated_at=row[1] if row else None, updated_by_name=who,
                     platform_key=bool(settings.anthropic_api_key))


def reveal_key(current: CurrentSession) -> str:
    """The workspace's own key in full, for an admin checking it. Every reveal is audited."""
    tenant_id = _admin(current)
    with tenant_session(tenant_id) as s:
        key = _own_key(s)
        if key is None:
            raise NotFound
        identity.audit(s, current, "llm_key.revealed", "tenant", tenant_id,
                       {"provider": "anthropic"})
    return key


def _check_key(api_key: str) -> bool:
    """A free call (list models) that proves the key works before it is saved."""
    r = httpx.get("https://api.anthropic.com/v1/models", timeout=10,
                  headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"})
    return r.status_code == 200


def set_key(current: CurrentSession, api_key: str) -> KeyStatus:
    tenant_id = _admin(current)
    if not _check_key(api_key):
        raise identity.Conflict("invalid_key")
    blob, key_id = crypto.encrypt("llm_key", api_key)
    with tenant_session(tenant_id) as s:
        s.execute(text("""
            INSERT INTO llm.provider_keys (tenant_id, provider, key_encrypted, key_id, last4,
              updated_by)
            VALUES (:t, 'anthropic', :k, :kid, :l4, :u)
            ON CONFLICT (tenant_id, provider) DO UPDATE SET key_encrypted = EXCLUDED.key_encrypted,
              key_id = EXCLUDED.key_id, last4 = EXCLUDED.last4, updated_by = EXCLUDED.updated_by,
              updated_at = now()"""),
            {"t": tenant_id, "k": blob, "kid": key_id, "l4": api_key[-4:], "u": current.user_id})
        identity.audit(s, current, "llm_key.set", "tenant", tenant_id, {"provider": "anthropic"})
    return key_status(current)


def remove_key(current: CurrentSession) -> KeyStatus:
    tenant_id = _admin(current)
    with tenant_session(tenant_id) as s:
        s.execute(text("DELETE FROM llm.provider_keys WHERE provider = 'anthropic'"))
        identity.audit(s, current, "llm_key.removed", "tenant", tenant_id,
                       {"provider": "anthropic"})
    return key_status(current)


def _admin(current: CurrentSession) -> UUID:
    if current.tenant_id is None or not identity.has_permission(current, "integrations.manage"):
        raise Forbidden
    return current.tenant_id


# --- Budget --------------------------------------------------------------------------------

def _tokens_left(s: Session) -> int:
    limit = s.execute(text("SELECT limit_value FROM identity.quotas"
                           " WHERE metric = 'llm_tokens' AND period = 'day'")).scalar()
    used = s.execute(text("SELECT used FROM identity.usage_counters WHERE metric = 'llm_tokens'"
                          " AND period_start = current_date")).scalar()
    return int(limit if limit is not None else settings.llm_daily_tokens) - int(used or 0)


def _count(s: Session, tenant_id: UUID, tokens: int) -> None:
    s.execute(text("""
        INSERT INTO identity.usage_counters (tenant_id, metric, period_start, used)
        VALUES (:t, 'llm_tokens', current_date, :n)
        ON CONFLICT (tenant_id, metric, period_start)
        DO UPDATE SET used = identity.usage_counters.used + EXCLUDED.used"""),
        {"t": tenant_id, "n": tokens})


# --- Run -----------------------------------------------------------------------------------

def _log(s: Session, tenant_id: UUID, t: Task, key_source: str, *, cache_hit: bool,
         valid: bool, usage: dict[str, int] | None = None, cost: float = 0,
         latency_ms: int = 0) -> None:
    u = usage or {}
    s.execute(text("""
        INSERT INTO llm.llm_calls (tenant_id, task, prompt_version, provider, model, key_source,
          input_tokens, output_tokens, cached_tokens, cost_usd, latency_ms, cache_hit, valid)
        VALUES (:t, :task, :pv, :prov, :m, :ks, :i, :o, :c, :cost, :lat, :hit, :valid)"""),
        {"t": tenant_id, "task": t.name, "pv": t.prompt_version, "prov": t.provider,
         "m": t.model, "ks": key_source, "i": u.get("input", 0), "o": u.get("output", 0),
         "c": u.get("cached", 0), "cost": cost, "lat": latency_ms, "hit": cache_hit,
         "valid": valid})


def _call(t: Task, api_key: str, user_text: str) -> tuple[str | None, dict[str, int], float]:
    """One provider call. Returns (JSON text or None if unusable, token usage, cost in USD)."""
    resp = litellm.completion(
        model=f"{t.provider}/{t.model}", api_key=api_key, max_tokens=t.max_tokens, timeout=90,
        messages=[{"role": "system", "content": t.prompt}, {"role": "user", "content": user_text}],
        thinking={"type": t.thinking},
        # Sent as-is: current Claude models take effort and the output schema in output_config.
        extra_body={"output_config": {"effort": t.effort, "format": {
            "type": "json_schema", "schema": _wire_schema(t.schema)}}},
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
    key_hash = hashlib.sha256(
        "\x1f".join([t.name, t.model, t.prompt_version, scope, user_text]).encode()).digest()

    with tenant_session(tenant_id) as s:
        hit = s.execute(text("SELECT response FROM llm.llm_cache WHERE key_hash = :k"
                             " AND (expires_at IS NULL OR expires_at > now())"),
                        {"k": key_hash}).scalar()
        own = _own_key(s)
        key_source = "tenant" if own else "platform"
        if hit is not None:
            _log(s, tenant_id, t, key_source, cache_hit=True, valid=True)
            return t.schema.model_validate(hit)
        api_key = own or settings.anthropic_api_key
        if not api_key:
            raise LlmUnavailable("no_key")
        if not own and _tokens_left(s) <= 0:
            raise LlmUnavailable("budget")

    result: BaseModel | None = None
    for _ in range(2):  # one repair retry (ARCHITECTURE §8)
        started = time.monotonic()
        try:
            content, usage, cost = _call(t, api_key, user_text)
        except Exception as e:  # provider down, bad key, timeout: never leak the message
            raise LlmUnavailable("provider") from e
        try:
            result = t.schema.model_validate(json.loads(content)) if content else None
        except (ValueError, ValidationError):
            result = None
        with tenant_session(tenant_id) as s:
            _log(s, tenant_id, t, key_source, cache_hit=False, valid=result is not None,
                 usage=usage, cost=cost, latency_ms=int((time.monotonic() - started) * 1000))
            if not own:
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
             "task": t.name, "m": t.model, "r": result.model_dump_json(),
             "exp": datetime.now(UTC) + timedelta(days=t.cache_days)})
    return result
