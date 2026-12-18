"""Credit-aware multi-provider router reusing shared-libraries providers."""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from services.llm_platform.chat_adapter import ChatOutcome, chat_via_provider
from services.llm_platform.credit_policy import (
    commercial_allowed,
    has_confirmed_commercial_capacity,
)
from services.llm_platform.discovery import discover_all, discovery_as_dict
from services.llm_platform.errors import ClassifiedError, classify_provider_error
from services.llm_platform.policies import (
    LOCAL_E4B_MODEL,
    PROVIDER_CREDIT_PRIORITY,
    PROVIDER_QUALITY,
    RoutingPolicy,
    SUPPORTED_REVIEW_PROVIDERS,
)
from services.llm_platform.resource_gate import decide_local_model, e4b_model
from services.llm_platform import status_store

log = logging.getLogger("services.llm_platform.router")


@dataclass
class RouteCandidate:
    provider: str
    model: str
    reason: str


@dataclass
class RoutedChatResult:
    ok: bool
    outcome: ChatOutcome | None = None
    provider: str | None = None
    model: str | None = None
    attempts: list[dict[str, Any]] = field(default_factory=list)
    deferred: bool = False
    blocked_reason: str | None = None
    error: str | None = None
    policy: str = RoutingPolicy.CREDIT_FIRST.value


class CreditAwareRouter:
    """Select providers under policy; circuit-break; fall back to local E4B."""

    def __init__(
        self,
        *,
        policy: RoutingPolicy = RoutingPolicy.CREDIT_FIRST,
        max_retries: int = 2,
        allow_external: bool = False,
    ) -> None:
        self.policy = policy
        self.max_retries = max(0, min(int(max_retries), 5))
        self.allow_external = allow_external

    async def refresh_discovery(self, db: AsyncSession) -> list[dict[str, Any]]:
        existing = {
            r.provider: r for r in await status_store.list_statuses(db)
        }
        out = []
        for d in discover_all():
            await status_store.upsert_from_discovery(db, d)
            prev = existing.get(d.provider)
            out.append(
                discovery_as_dict(
                    d,
                    last_success_at=getattr(prev, "last_success_at", None)
                    if prev
                    else None,
                    last_success_model=None,
                )
            )
        return out

    async def candidates(self, db: AsyncSession) -> list[RouteCandidate]:
        rows = {r.provider: r for r in await status_store.list_statuses(db)}
        # Ensure discovery rows exist at least once
        if not rows:
            await self.refresh_discovery(db)
            rows = {r.provider: r for r in await status_store.list_statuses(db)}

        available: list[str] = []
        confirmed_commercial: list[str] = []
        for name in SUPPORTED_REVIEW_PROVIDERS:
            if name != "local" and not self.allow_external:
                continue
            if self.policy == RoutingPolicy.LOCAL_ONLY and name != "local":
                continue
            row = rows.get(name)
            if name != "local" and row is not None:
                if row.billing_restricted and (
                    row.free_allowance_remaining is not None
                    and row.free_allowance_remaining <= 0
                ):
                    continue
                if not status_store.is_available(row):
                    continue
                ok, reason = commercial_allowed(row, provider=name)
                if not ok:
                    log.info("skip provider=%s reason=%s", name, reason)
                    continue
                if has_confirmed_commercial_capacity(row):
                    confirmed_commercial.append(name)
            elif name != "local" and row is None:
                # Not discovered — skip external until probed
                continue
            available.append(name)

        if "local" not in available and self.policy != RoutingPolicy.LOCAL_ONLY:
            # Always keep local E4B as last-resort candidate
            available.append("local")
        if self.policy == RoutingPolicy.LOCAL_ONLY:
            available = ["local"]
            confirmed_commercial = []

        ranked = self._rank(available, confirmed_commercial=confirmed_commercial)
        local_model = e4b_model()
        # Review path never auto-selects A4B; resource gate only for explicit heavy
        _ = decide_local_model(want_heavy=False)
        return [
            RouteCandidate(
                provider=p,
                model=local_model if p == "local" else self._default_model(p),
                reason=(
                    f"{self.policy.value}:confirmed_commercial"
                    if p in confirmed_commercial
                    else self.policy.value
                ),
            )
            for p in ranked
        ]

    def _rank(
        self,
        providers: list[str],
        *,
        confirmed_commercial: list[str] | None = None,
    ) -> list[str]:
        confirmed = set(confirmed_commercial or [])
        if self.policy == RoutingPolicy.QUALITY_FIRST:
            return sorted(
                providers,
                key=lambda p: PROVIDER_QUALITY.get(p, 0),
                reverse=True,
            )
        if self.policy in {RoutingPolicy.CREDIT_FIRST, RoutingPolicy.CONSENSUS}:
            # Prefer confirmed authorized commercial capacity BEFORE local fallback.
            # Without confirmed capacity, keep local-first free path.
            def _credit_key(p: str) -> tuple[int, int]:
                if p in confirmed:
                    return (2, PROVIDER_CREDIT_PRIORITY.get(p, 0))
                if p == "local":
                    return (1, PROVIDER_CREDIT_PRIORITY.get(p, 0))
                return (0, PROVIDER_CREDIT_PRIORITY.get(p, 0))

            return sorted(providers, key=_credit_key, reverse=True)
        return ["local"] if "local" in providers else providers

    @staticmethod
    def _default_model(provider: str) -> str:
        from services.llm_platform.chat_adapter import default_model_for

        try:
            return default_model_for(provider)
        except Exception:
            return LOCAL_E4B_MODEL

    async def chat(
        self,
        db: AsyncSession,
        *,
        system: str,
        user: str,
        max_tokens: int = 1024,
        temperature: float = 0.1,
        response_format: dict[str, Any] | None = None,
    ) -> RoutedChatResult:
        cands = await self.candidates(db)
        if not cands:
            return RoutedChatResult(
                ok=False,
                deferred=True,
                blocked_reason="no_available_providers",
                error="No providers available; defer until quota recovers",
                policy=self.policy.value,
            )

        attempts: list[dict[str, Any]] = []
        last_err: str | None = None
        last_reason: str | None = None

        # CONSENSUS: try up to 2 providers in parallel when external allowed
        if self.policy == RoutingPolicy.CONSENSUS and len(cands) >= 2:
            return await self._consensus_chat(
                db,
                cands[:2],
                system=system,
                user=user,
                max_tokens=max_tokens,
                temperature=temperature,
                response_format=response_format,
            )

        for cand in cands:
            for attempt in range(self.max_retries + 1):
                try:
                    outcome = await chat_via_provider(
                        cand.provider,
                        system=system,
                        user=user,
                        model_id=cand.model,
                        max_tokens=max_tokens,
                        temperature=temperature,
                        response_format=response_format
                        if cand.provider in {"local", "openai"}
                        else None,
                    )
                    await status_store.record_success(db, cand.provider)
                    if cand.provider != "local":
                        await status_store.consume_free_allowance(db, cand.provider, 1.0)
                    attempts.append(
                        {
                            "provider": cand.provider,
                            "model": outcome.model,
                            "ok": True,
                            "attempt": attempt,
                            "latency_ms": outcome.latency_ms,
                        }
                    )
                    return RoutedChatResult(
                        ok=True,
                        outcome=outcome,
                        provider=cand.provider,
                        model=outcome.model,
                        attempts=attempts,
                        policy=self.policy.value,
                    )
                except Exception as exc:
                    classified = classify_provider_error(exc)
                    await status_store.record_failure(db, cand.provider, classified)
                    last_err = classified.message
                    last_reason = classified.kind.value
                    attempts.append(
                        {
                            "provider": cand.provider,
                            "model": cand.model,
                            "ok": False,
                            "attempt": attempt,
                            "error_kind": classified.kind.value,
                            "error": classified.message[:240],
                        }
                    )
                    # Auth / credit / daily quota → skip remaining retries on this provider
                    if classified.kind.value in {
                        "authentication",
                        "credit_exhausted",
                        "daily_quota",
                    }:
                        break
                    if attempt < self.max_retries and classified.retry_after_s:
                        await asyncio.sleep(min(classified.retry_after_s, 5))
                    elif attempt < self.max_retries:
                        await asyncio.sleep(min(2 ** attempt, 4))

        # Exhausted — suggest defer when blocked on quota/credits
        deferred = last_reason in {"credit_exhausted", "daily_quota", "rate_limit"}
        return RoutedChatResult(
            ok=False,
            attempts=attempts,
            deferred=deferred,
            blocked_reason=last_reason,
            error=last_err or "all providers failed",
            policy=self.policy.value,
        )

    async def _consensus_chat(
        self,
        db: AsyncSession,
        cands: list[RouteCandidate],
        *,
        system: str,
        user: str,
        max_tokens: int,
        temperature: float,
        response_format: dict[str, Any] | None,
    ) -> RoutedChatResult:
        async def _one(c: RouteCandidate) -> tuple[RouteCandidate, ChatOutcome | ClassifiedError]:
            try:
                out = await chat_via_provider(
                    c.provider,
                    system=system,
                    user=user,
                    model_id=c.model,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    response_format=response_format
                    if c.provider in {"local", "openai"}
                    else None,
                )
                return c, out
            except Exception as exc:
                return c, classify_provider_error(exc)

        pairs = await asyncio.gather(*[_one(c) for c in cands])
        attempts: list[dict[str, Any]] = []
        successes: list[tuple[RouteCandidate, ChatOutcome]] = []
        for c, result in pairs:
            if isinstance(result, ChatOutcome):
                await status_store.record_success(db, c.provider)
                successes.append((c, result))
                attempts.append(
                    {"provider": c.provider, "model": result.model, "ok": True}
                )
            else:
                await status_store.record_failure(db, c.provider, result)
                attempts.append(
                    {
                        "provider": c.provider,
                        "ok": False,
                        "error_kind": result.kind.value,
                        "error": result.message[:240],
                    }
                )

        if not successes:
            return RoutedChatResult(
                ok=False,
                attempts=attempts,
                deferred=True,
                blocked_reason="consensus_all_failed",
                error="CONSENSUS: all providers failed",
                policy=self.policy.value,
            )
        # Prefer first success by credit rank order already in cands
        c, outcome = successes[0]
        return RoutedChatResult(
            ok=True,
            outcome=outcome,
            provider=c.provider,
            model=outcome.model,
            attempts=attempts,
            policy=self.policy.value,
        )
