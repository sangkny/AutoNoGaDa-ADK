"""B-8 — webhook idempotency + admin reconcile (duplicates, auth, ledger)."""
from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import contextmanager

import pytest
from httpx import AsyncClient

from database import async_session_maker
from models.billing import BillingPlan, BillingSubscription, StripeSubscription
from models.stripe_webhook import StripeWebhookEvent
from saas.stripe_service import StripeConfig
from services.billing import adk_stripe
from sqlalchemy import select


async def _admin_headers(client: AsyncClient) -> dict[str, str]:
    r = await client.post(
        "/api/v1/auth/token",
        data={"username": "admin", "password": "admin123"},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@contextmanager
def _stripe_enabled(*, skip_sig: bool = True, secret: str = "whsec_test_dummy"):
    original = adk_stripe.config
    adk_stripe.config = StripeConfig(
        enabled=True,
        secret_key="sk_test_dummy",
        webhook_secret=secret,
        public_key="pk_test_dummy",
        skip_signature_verification=skip_sig,
    )
    try:
        yield
    finally:
        adk_stripe.config = original


@pytest.mark.asyncio
async def test_webhook_duplicate_event_id_is_idempotent(client: AsyncClient) -> None:
    event_id = f"evt_{uuid.uuid4().hex}"
    payload = {
        "id": event_id,
        "type": "coupon.created",
        "data": {"object": {}},
    }
    body = json.dumps(payload).encode()
    with _stripe_enabled():
        r1 = await client.post(
            "/api/v1/billing/stripe/webhook",
            content=body,
            headers={"content-type": "application/json"},
        )
        r2 = await client.post(
            "/api/v1/billing/stripe/webhook",
            content=body,
            headers={"content-type": "application/json"},
        )
    assert r1.status_code == 200
    assert r1.json()["action"] == "ignored"
    assert r2.status_code == 200
    assert r2.json()["action"] == "duplicate"
    assert r2.json()["type"] == "coupon.created"


@pytest.mark.asyncio
async def test_webhook_retry_after_success_stays_duplicate(client: AsyncClient) -> None:
    event_id = f"evt_retry_{uuid.uuid4().hex}"
    payload = {"id": event_id, "type": "coupon.created", "data": {"object": {}}}
    body = json.dumps(payload).encode()
    with _stripe_enabled():
        for _ in range(3):
            r = await client.post(
                "/api/v1/billing/stripe/webhook",
                content=body,
                headers={"content-type": "application/json"},
            )
            assert r.status_code == 200
    # Ledger should have exactly one row
    async with async_session_maker() as db:
        row = await db.get(StripeWebhookEvent, event_id)
        assert row is not None
        assert row.action in {"ignored", "duplicate", "processing", "received"}


@pytest.mark.asyncio
async def test_webhook_concurrent_same_event_id(client: AsyncClient) -> None:
    event_id = f"evt_conc_{uuid.uuid4().hex}"
    payload = {"id": event_id, "type": "coupon.created", "data": {"object": {}}}
    body = json.dumps(payload).encode()

    async def _post() -> dict:
        r = await client.post(
            "/api/v1/billing/stripe/webhook",
            content=body,
            headers={"content-type": "application/json"},
        )
        return {"status": r.status_code, **r.json()}

    with _stripe_enabled():
        results = await asyncio.gather(_post(), _post(), _post())
    assert all(x["status"] == 200 for x in results)
    actions = [x["action"] for x in results]
    assert actions.count("ignored") + actions.count("duplicate") == 3
    assert actions.count("ignored") <= 1


@pytest.mark.asyncio
async def test_webhook_invalid_json_400_with_enabled(client: AsyncClient) -> None:
    with _stripe_enabled():
        r = await client.post(
            "/api/v1/billing/stripe/webhook",
            content=b"not-json-at-all",
            headers={"content-type": "application/json"},
        )
    assert r.status_code == 400


@pytest.mark.asyncio
async def test_webhook_signature_path_without_sdk(client: AsyncClient) -> None:
    """When skip_signature_verification=False and stripe SDK missing → 400 or 503."""
    payload = {"id": f"evt_{uuid.uuid4().hex}", "type": "coupon.created", "data": {}}
    with _stripe_enabled(skip_sig=False):
        r = await client.post(
            "/api/v1/billing/stripe/webhook",
            content=json.dumps(payload).encode(),
            headers={
                "content-type": "application/json",
                "stripe-signature": "t=1,v1=deadbeef",
            },
        )
    # Local image may lack `stripe` package; either rejected signature (400)
    # or SDK-unavailable safeguard (503). Never 200.
    assert r.status_code in (400, 503)


@pytest.mark.asyncio
async def test_webhook_disabled_remains_503(client: AsyncClient) -> None:
    r = await client.post(
        "/api/v1/billing/stripe/webhook",
        content=b"{}",
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 503


@pytest.mark.asyncio
async def test_admin_reconcile_smoke(client: AsyncClient) -> None:
    hdr = await _admin_headers(client)
    r = await client.get("/api/v1/billing/stripe/admin/reconcile", headers=hdr)
    assert r.status_code == 200
    body = r.json()
    assert "checked" in body
    assert "mismatch_count" in body
    assert "recent_events" in body
    assert isinstance(body["recent_events"], list)


@pytest.mark.asyncio
async def test_admin_reconcile_forbidden_for_developer(client: AsyncClient) -> None:
    tok = await client.post(
        "/api/v1/auth/token",
        data={"username": "developer", "password": "dev123"},
    )
    assert tok.status_code == 200
    hdr = {"Authorization": f"Bearer {tok.json()['access_token']}"}
    r = await client.get("/api/v1/billing/stripe/admin/reconcile", headers=hdr)
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_admin_reconcile_detects_incomplete_sidecar(client: AsyncClient) -> None:
    user_id = f"u_inc_{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as db:
        plan = await db.scalar(select(BillingPlan).where(BillingPlan.code == "free"))
        assert plan is not None
        sub = BillingSubscription(
            id=str(uuid.uuid4()),
            user_id=user_id,
            plan_id=plan.id,
            status="active",
        )
        db.add(sub)
        await db.flush()
        side = StripeSubscription(
            id=str(uuid.uuid4()),
            subscription_id=sub.id,
            stripe_customer_id="pending",
            stripe_subscription_id=f"sub_pending_{uuid.uuid4().hex[:12]}",
            stripe_status="incomplete",
        )
        db.add(side)
        await db.flush()
        # Empty customer remains NOT NULL but flags incomplete ledger state.
        # Keep unique stripe_subscription_id (table unique constraint).
        side.stripe_customer_id = ""
        await db.commit()

    hdr = await _admin_headers(client)
    r = await client.get("/api/v1/billing/stripe/admin/reconcile", headers=hdr)
    assert r.status_code == 200
    issues = {m["issue"] for m in r.json()["mismatches"]}
    assert "incomplete_sidecar_ids" in issues


@pytest.mark.asyncio
async def test_admin_reconcile_detects_canceled_vs_paid(client: AsyncClient) -> None:
    user_id = f"u_b8_{uuid.uuid4().hex[:8]}"
    async with async_session_maker() as db:
        plan = await db.scalar(select(BillingPlan).where(BillingPlan.code == "dev"))
        assert plan is not None
        sub = BillingSubscription(
            id=str(uuid.uuid4()),
            user_id=user_id,
            plan_id=plan.id,
            status="active",
        )
        db.add(sub)
        await db.flush()
        db.add(
            StripeSubscription(
                id=str(uuid.uuid4()),
                subscription_id=sub.id,
                stripe_customer_id=f"cus_{uuid.uuid4().hex[:10]}",
                stripe_subscription_id=f"sub_{uuid.uuid4().hex[:10]}",
                stripe_status="canceled",
            ),
        )
        await db.commit()

    hdr = await _admin_headers(client)
    r = await client.get("/api/v1/billing/stripe/admin/reconcile", headers=hdr)
    assert r.status_code == 200
    issues = {m["issue"] for m in r.json()["mismatches"]}
    assert "canceled_sidecar_active_paid_billing" in issues
