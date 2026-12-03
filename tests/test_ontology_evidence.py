"""Ontology evidence packaging — DB rows only."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient

from database import async_session_maker
from models.adk_kb import EMBED_DIM, AdkCodeExecution
from models.software import CodeTask, TaskReview


@pytest.mark.asyncio
async def test_ontology_evidence_empty_ok(client: AsyncClient) -> None:
    r = await client.get("/api/v1/ontology/evidence?limit=5")
    assert r.status_code == 200
    body = r.json()
    assert body["service"] == "autonogada-adk"
    assert body["limit"] == 5
    assert body["count"] == len(body["items"])
    assert "note" in body


@pytest.mark.asyncio
async def test_ontology_evidence_includes_fixture_rows(client: AsyncClient) -> None:
    tid = str(uuid.uuid4())
    eid = str(uuid.uuid4())
    async with async_session_maker() as db:
        db.add(
            CodeTask(
                id=tid,
                title=f"evidence-{tid[:8]}",
                description="evidence packaging fixture",
                language="python",
                ontology_passed=True,
                created_at=datetime.now(timezone.utc),
            ),
        )
        db.add(
            AdkCodeExecution(
                id=eid,
                task_text=f"evidence-exec-{eid[:8]}",
                language="python",
                success=True,
                ontology_passed=True,
                embedding=[0.0] * EMBED_DIM,
                created_at=datetime.now(timezone.utc),
            ),
        )
        await db.commit()

    r = await client.get("/api/v1/ontology/evidence?limit=50")
    assert r.status_code == 200
    body = r.json()
    ids = {i["id"] for i in body["items"]}
    assert tid in ids
    assert eid in ids
    sources = {i["source"] for i in body["items"] if i["id"] in {tid, eid}}
    assert sources == {"code_task", "code_execution"}


@pytest.mark.asyncio
async def test_ontology_evidence_attaches_latest_review_feedback(
    client: AsyncClient,
) -> None:
    tid = str(uuid.uuid4())
    marker = f"SW-SEM-001 enrich-{tid[:8]}"
    async with async_session_maker() as db:
        db.add(
            CodeTask(
                id=tid,
                title=f"enrich-{tid[:8]}",
                description="review feedback enrichment",
                language="python",
                ontology_passed=False,
                created_at=datetime.now(timezone.utc),
            ),
        )
        db.add(
            TaskReview(
                task_id=tid,
                passed=False,
                feedback=f"older feedback {tid[:6]}",
                created_at=datetime(2020, 1, 1, tzinfo=timezone.utc),
            ),
        )
        db.add(
            TaskReview(
                task_id=tid,
                passed=False,
                feedback=marker,
                created_at=datetime.now(timezone.utc),
            ),
        )
        await db.commit()

    r = await client.get("/api/v1/ontology/evidence?limit=50")
    assert r.status_code == 200
    row = next(i for i in r.json()["items"] if i["id"] == tid)
    assert row["source"] == "code_task"
    assert row["review_feedback"] == marker
    assert row["review_passed"] is False
