"""Resource-aware local model selection (E4B default; A4B gated).

Never auto-loads A4B under memory pressure. Enforces single-concurrency.
"""
from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass

from services.llm_platform.policies import LOCAL_E4B_MODEL

log = logging.getLogger("services.llm_platform.resource_gate")

_A4B_MARKERS = ("a4b", "26b")
_semaphore: asyncio.Semaphore | None = None


@dataclass
class ResourceDecision:
    model: str
    use_heavy: bool
    reason: str
    free_ram_mb: int | None = None
    free_vram_mb: int | None = None


def _truthy(name: str, default: str = "false") -> bool:
    return (os.getenv(name, default) or default).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def e4b_model() -> str:
    return (
        (os.getenv("LOCAL_LLM_MODEL_SIMPLE") or "").strip()
        or (os.getenv("LOCAL_LLM_MODEL") or "").strip()
        or (os.getenv("LOCAL_FAST_MODEL") or "").strip()
        or LOCAL_E4B_MODEL
    )


def a4b_model() -> str | None:
    raw = (
        (os.getenv("LOCAL_LLM_MODEL_DEEP") or "").strip()
        or (os.getenv("LOCAL_HEAVY_MODEL") or "").strip()
    )
    if not raw:
        return None
    low = raw.lower()
    if any(m in low for m in _A4B_MARKERS):
        return raw
    return raw  # non-A4B heavy still gated by enable_heavy


def is_a4b(model: str | None) -> bool:
    if not model:
        return False
    low = model.lower()
    return any(m in low for m in _A4B_MARKERS)


def _read_free_ram_mb() -> int | None:
    try:
        # Linux cgroup /proc — works in Docker
        meminfo = open("/proc/meminfo", encoding="utf-8").read()
        for line in meminfo.splitlines():
            if line.startswith("MemAvailable:"):
                kb = int(line.split()[1])
                return kb // 1024
    except Exception:
        return None
    return None


def _read_free_vram_mb() -> int | None:
    """Best-effort; None if unavailable (do not invent)."""
    try:
        import shutil
        import subprocess

        if not shutil.which("nvidia-smi"):
            return None
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.free",
                "--format=csv,noheader,nounits",
            ],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
        )
        vals = [int(x.strip()) for x in out.splitlines() if x.strip().isdigit()]
        return min(vals) if vals else None
    except Exception:
        return None


def _lm_studio_loaded_ids() -> list[str]:
    """Best-effort list of model ids currently served by LM Studio."""
    import json
    import urllib.request

    base = (
        (os.getenv("LOCAL_BASE_URL") or os.getenv("LOCAL_LLM_BASE_URL") or "")
        .strip()
        .rstrip("/")
    )
    if not base:
        return []
    try:
        with urllib.request.urlopen(f"{base}/models", timeout=5) as r:
            data = json.loads(r.read().decode())
        return [m.get("id") for m in (data.get("data") or []) if m.get("id")]
    except Exception:
        return []


def decide_local_model(*, want_heavy: bool = False) -> ResourceDecision:
    """Select E4B or A4B under owner gates. Default: E4B.

    Never auto-loads A4B under memory pressure. If A4B is already loaded by the
    operator, an explicit want_heavy request may use it without a new load.
    """
    simple = e4b_model()
    deep = a4b_model()
    enable_heavy = _truthy("LOCAL_LLM_ENABLE_HEAVY", "false")
    auto_load = _truthy("LOCAL_LLM_AUTO_LOAD_HEAVY", "false")
    resource_check = _truthy("LOCAL_LLM_RESOURCE_CHECK", "true")
    fallback = _truthy("LOCAL_LLM_FALLBACK_ENABLED", "true")
    min_ram = int(os.getenv("LOCAL_LLM_MIN_FREE_RAM_MB", "4096") or 4096)
    min_vram = int(os.getenv("LOCAL_LLM_MIN_FREE_VRAM_MB", "2048") or 2048)

    if not want_heavy or not enable_heavy or not deep:
        return ResourceDecision(simple, False, "e4b_default")

    ram = _read_free_ram_mb() if resource_check else None
    vram = _read_free_vram_mb() if resource_check else None
    loaded = _lm_studio_loaded_ids()
    already_loaded = any(
        deep.lower() in (m or "").lower() or (m or "").lower() in deep.lower()
        for m in loaded
    )

    if already_loaded and is_a4b(deep):
        # Operator already has A4B resident — not an automatic load under pressure
        return ResourceDecision(deep, True, "heavy_already_loaded", ram, vram)

    if resource_check:
        if ram is not None and ram < min_ram:
            reason = f"insufficient_ram:{ram}<{min_ram}"
            return ResourceDecision(simple, False, reason, ram, vram)
        if vram is not None and vram < min_vram:
            reason = f"insufficient_vram:{vram}<{min_vram}"
            return ResourceDecision(simple, False, reason, ram, vram)
        # If VRAM unknown and model is A4B and auto_load is false → refuse A4B
        if is_a4b(deep) and not auto_load and vram is None:
            return ResourceDecision(
                simple,
                False,
                "a4b_blocked_vram_unknown_auto_load_false",
                ram,
                vram,
            )

    if is_a4b(deep) and not auto_load:
        # Would require a new load while AUTO_LOAD_HEAVY=false
        return ResourceDecision(
            simple,
            False,
            "a4b_new_load_blocked_auto_load_false",
            ram,
            vram,
        )

    return ResourceDecision(deep, True, "heavy_allowed", ram, vram)


def local_concurrency_limit() -> int:
    try:
        n = int(os.getenv("LOCAL_LLM_MAX_CONCURRENT", "1") or 1)
    except ValueError:
        n = 1
    return max(1, min(n, 4))


def get_local_semaphore() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(local_concurrency_limit())
    return _semaphore
