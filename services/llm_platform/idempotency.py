"""Idempotency-Key support for review/correct (in-process + optional Redis later).

Never stores API keys or full confidential payloads when ADK_LOG_SENSITIVE_PAYLOADS=false.
"""
from __future__ import annotations

import hashlib
import logging
import os
import time
from dataclasses import dataclass
from typing import Any

log = logging.getLogger("services.llm_platform.idempotency")

_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_TTL_S = 3600.0
_MAX_ENTRIES = 2048


def enabled() -> bool:
    return (os.getenv("ADK_IDEMPOTENCY_ENABLED", "true") or "true").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def fingerprint(key: str, body_sha: str) -> str:
    raw = f"{key}:{body_sha}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def body_sha256(payload: bytes | str) -> str:
    if isinstance(payload, str):
        payload = payload.encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass
class IdempotencyHit:
    found: bool
    response: dict[str, Any] | None = None
    conflict: bool = False


def lookup(key: str | None, body_sha: str) -> IdempotencyHit:
    if not enabled() or not key:
        return IdempotencyHit(found=False)
    _evict()
    fp = fingerprint(key.strip(), body_sha)
    entry = _CACHE.get(fp)
    if entry is None:
        # Same Idempotency-Key with different body → conflict
        for k, (_exp, stored) in list(_CACHE.items()):
            if stored.get("_idem_key") == key.strip() and stored.get("_body_sha") != body_sha:
                return IdempotencyHit(found=False, conflict=True)
        return IdempotencyHit(found=False)
    exp, stored = entry
    if exp < time.time():
        _CACHE.pop(fp, None)
        return IdempotencyHit(found=False)
    return IdempotencyHit(found=True, response=stored.get("response"))


def store(key: str | None, body_sha: str, response: dict[str, Any]) -> None:
    if not enabled() or not key:
        return
    _evict()
    fp = fingerprint(key.strip(), body_sha)
    payload = {
        "_idem_key": key.strip(),
        "_body_sha": body_sha,
        "response": response,
    }
    _CACHE[fp] = (time.time() + _TTL_S, payload)


def _evict() -> None:
    now = time.time()
    dead = [k for k, (exp, _) in _CACHE.items() if exp < now]
    for k in dead:
        _CACHE.pop(k, None)
    if len(_CACHE) > _MAX_ENTRIES:
        # Drop oldest
        ordered = sorted(_CACHE.items(), key=lambda kv: kv[1][0])
        for k, _ in ordered[: len(_CACHE) - _MAX_ENTRIES]:
            _CACHE.pop(k, None)


def clear_for_tests() -> None:
    _CACHE.clear()
