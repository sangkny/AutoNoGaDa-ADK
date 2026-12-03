"""B-8 — webhook idempotency + admin reconcile smoke (Mock 0)."""
from __future__ import annotations

import json
import uuid
from contextlib import contextmanager

import pytest
from httpx import AsyncClient

from saas.stripe_service import StripeConfig
from services.billing import adk_stripe


async def _admin_headers(client: AsyncClient) -> dict[str, str]:
    r = await client.post(
        "/api/v1/auth/token",
        data={"username": "admin", "password": "admin123"},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@contextmanager
def _stripe_enabled(*, skip_sig: bool = True):
    original = adk_stripe.config
    adk_stripe.config = StripeConfig(
        enabled=True,
        secret_key="sk_test_dummy",
        webhook_secret="whsec_test_dummy",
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
