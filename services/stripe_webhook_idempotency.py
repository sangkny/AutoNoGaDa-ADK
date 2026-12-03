"""B-8 — Stripe webhook idempotency + sidecar reconciliation helpers."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.billing import BillingPlan, BillingSubscription, StripeSubscription
from models.stripe_webhook import StripeWebhookEvent


async def find_processed_event(
    db: AsyncSession, event_id: str,
) -> StripeWebhookEvent | None:
    if not event_id:
        return None
    return await db.get(StripeWebhookEvent, event_id)


async def claim_event_for_processing(
    db: AsyncSession,
    *,
    event_id: str,
    event_type: str,
) -> StripeWebhookEvent | None:
    """Insert processing marker. Returns existing row if already claimed (duplicate).

    Concurrent deliveries: first flush wins; losers see IntegrityError → duplicate.
    """
    if not event_id:
        return None
    existing = await db.get(StripeWebhookEvent, event_id)
    if existing is not None:
        return existing
    row = StripeWebhookEvent(
        id=event_id,
        event_type=event_type or "",
        action="processing",
        detail=None,
        received_at=datetime.now(timezone.utc),
    )
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError:
        again = await db.get(StripeWebhookEvent, event_id)
        return again
    return None


async def finalize_event(
    db: AsyncSession,
    *,
    event_id: str,
    event_type: str,
    action: str,
    detail: str | None = None,
) -> StripeWebhookEvent:
    row = await db.get(StripeWebhookEvent, event_id)
    if row is None:
        row = StripeWebhookEvent(
            id=event_id,
            event_type=event_type or "",
            action=action or "received",
            detail=detail,
            received_at=datetime.now(timezone.utc),
        )
        db.add(row)
    else:
        row.event_type = event_type or row.event_type
        row.action = action or row.action
        if detail is not None:
            row.detail = detail
    await db.flush()
    return row


async def record_processed_event(
    db: AsyncSession,
    *,
    event_id: str,
    event_type: str,
    action: str,
    detail: str | None = None,
) -> StripeWebhookEvent:
    """Backward-compatible helper used by older call sites / tests."""
    return await finalize_event(
        db,
        event_id=event_id,
        event_type=event_type,
        action=action,
        detail=detail,
    )


async def build_sidecar_reconciliation(
    db: AsyncSession, *, limit: int = 50,
) -> dict[str, Any]:
    """Compare recent Stripe sidecars with parent billing subscriptions."""
    sides = (
        (
            await db.execute(
                select(StripeSubscription)
                .order_by(StripeSubscription.id.desc())
                .limit(limit),
            )
        )
        .scalars()
        .all()
    )
    mismatches: list[dict[str, Any]] = []
    ok = 0
    for side in sides:
        billing = await db.get(BillingSubscription, side.subscription_id)
        if billing is None:
            mismatches.append(
                {
                    "subscription_id": side.subscription_id,
                    "stripe_subscription_id": side.stripe_subscription_id,
                    "issue": "missing_billing_subscription",
                    "stripe_status": side.stripe_status,
                },
            )
            continue
        if (side.stripe_status or "").lower() in {"canceled", "cancelled"}:
            plan = await db.get(BillingPlan, billing.plan_id)
            plan_code = plan.code if plan is not None else None
            if getattr(billing, "status", None) == "active" and plan_code not in (
                None,
                "free",
            ):
                mismatches.append(
                    {
                        "subscription_id": side.subscription_id,
                        "stripe_subscription_id": side.stripe_subscription_id,
                        "issue": "canceled_sidecar_active_paid_billing",
                        "stripe_status": side.stripe_status,
                        "billing_status": billing.status,
                        "plan_hint": plan_code,
                    },
                )
                continue
        if not side.stripe_customer_id or not side.stripe_subscription_id:
            mismatches.append(
                {
                    "subscription_id": side.subscription_id,
                    "stripe_subscription_id": side.stripe_subscription_id,
                    "issue": "incomplete_sidecar_ids",
                    "stripe_status": side.stripe_status,
                },
            )
            continue
        ok += 1

    recent_events = (
        (
            await db.execute(
                select(StripeWebhookEvent)
                .order_by(StripeWebhookEvent.received_at.desc())
                .limit(20),
            )
        )
        .scalars()
        .all()
    )
    return {
        "checked": len(sides),
        "ok": ok,
        "mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "recent_events": [
            {
                "id": e.id,
                "type": e.event_type,
                "action": e.action,
                "received_at": e.received_at.isoformat() if e.received_at else None,
            }
            for e in recent_events
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
