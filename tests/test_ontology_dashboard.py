"""SOFTWARE Ontology 대시보드 /stats + health build meta."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient

from database import async_session_maker
from models.software import CodeTask, TaskReview


@pytest.mark.asyncio
async def test_health_exposes_build_meta(client: AsyncClient) -> None:
    r = await client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert "version" in body
    assert "commit_sha" in body
    assert "build_timestamp" in body
    assert body["commit_sha"]
    assert body["build_timestamp"]


@pytest.mark.asyncio
async def test_ontology_stats_empty_day(client: AsyncClient) -> None:
    r = await client.get("/api/v1/ontology/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["domain"] == "software"
    assert body["service"] == "autonogada-adk"
    assert body["today_validations"] >= 0
    assert 0.0 <= body["pass_rate"] <= 1.0
    assert isinstance(body["top_errors"], list)
    assert isinstance(body["domains_detail"], list)


@pytest.mark.asyncio
async def test_ontology_stats_counts_today_task(client: AsyncClient) -> None:
    tid = str(uuid.uuid4())
    async with async_session_maker() as db:
        task = CodeTask(
            id=tid,
            title=f"ont-dash-{tid[:8]}",
            description="ontology dashboard fixture",
            language="python",
            ontology_passed=False,
            created_at=datetime.now(timezone.utc),
        )
        db.add(task)
        db.add(
            TaskReview(
                task_id=tid,
                passed=False,
                feedback="naming violated SW-SEM-001 and SW-SEM-002",
            ),
        )
        await db.commit()

    r = await client.get("/api/v1/ontology/stats")
    assert r.status_code == 200
    body = r.json()
    assert body["today_validations"] >= 1
    codes = {e["code"] for e in body["top_errors"]}
    assert "SW-SEM-001" in codes or "SW-SEM-002" in codes or body["pass_rate"] < 1.0
