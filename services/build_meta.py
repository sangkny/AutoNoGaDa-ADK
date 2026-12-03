"""빌드·커밋 메타데이터 (API health / ops 노출용)."""
from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from config import get_settings

_ROOT = Path(__file__).resolve().parents[1]


def _git_sha() -> str:
    env = (os.environ.get("GIT_COMMIT_SHA") or os.environ.get("COMMIT_SHA") or "").strip()
    if env:
        return env
    try:
        out = subprocess.check_output(
            ["git", "-C", str(_ROOT), "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            timeout=2,
            text=True,
        ).strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def _build_timestamp() -> str:
    env = (
        os.environ.get("BUILD_TIMESTAMP")
        or os.environ.get("BUILD_TIME")
        or os.environ.get("SOURCE_DATE_EPOCH")
        or ""
    ).strip()
    if env:
        if env.isdigit():
            try:
                return datetime.fromtimestamp(int(env), tz=timezone.utc).isoformat()
            except (OverflowError, OSError, ValueError):
                return env
        return env
    try:
        # Prefer committer date of HEAD when available
        out = subprocess.check_output(
            ["git", "-C", str(_ROOT), "show", "-s", "--format=%cI", "HEAD"],
            stderr=subprocess.DEVNULL,
            timeout=2,
            text=True,
        ).strip()
        if out:
            return out
    except Exception:
        pass
    return datetime.now(timezone.utc).isoformat()


@lru_cache
def get_build_meta() -> dict[str, str]:
    settings = get_settings()
    return {
        "version": settings.version,
        "commit_sha": _git_sha(),
        "build_timestamp": _build_timestamp(),
        "service": settings.service_name,
    }
