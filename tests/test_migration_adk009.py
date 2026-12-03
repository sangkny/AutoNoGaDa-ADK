"""adk009 migration path checks — existing DB upgrade + downgrade round-trip."""
from __future__ import annotations

import subprocess

import pytest
from sqlalchemy import text

from database import engine


def _alembic(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["alembic", *args],
        cwd="/app",
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.asyncio
async def test_adk009_table_exists_on_current_head() -> None:
    async with engine.connect() as conn:
        row = await conn.execute(
            text(
                "SELECT to_regclass('public.stripe_webhook_events') IS NOT NULL",
            ),
        )
        assert row.scalar() is True


def test_adk009_downgrade_upgrade_roundtrip() -> None:
    """Existing-database path: head → adk008 → head again."""
    cur = _alembic("current")
    assert cur.returncode == 0, cur.stderr
    assert "adk009_stripe_webhook_events" in (cur.stdout + cur.stderr)

    down = _alembic("downgrade", "adk008_stripe_r2")
    assert down.returncode == 0, down.stderr + down.stdout

    mid = _alembic("current")
    assert "adk008_stripe_r2" in (mid.stdout + mid.stderr)

    up = _alembic("upgrade", "head")
    assert up.returncode == 0, up.stderr + up.stdout

    final = _alembic("current")
    assert "adk009_stripe_webhook_events" in (final.stdout + final.stderr)
