#!/usr/bin/env python3
"""PR #4 pre-merge acceptance harness.

Never prints API keys. Never spends without confirmed OPERATOR_ALLOWANCE.
Writes docs/benchmarks/pr4_acceptance_latest.json
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "benchmarks" / "pr4_acceptance_latest.json"
PACK = ROOT / "fixtures" / "golden_review_labels_v1.json"
HELD = ROOT / "fixtures" / "heldout_review_labels_v1.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def gemini_capacity_report() -> dict:
    from services.llm_platform.env_bootstrap import bootstrap_llm_env
    from services.llm_platform.discovery import discover_google, discovery_as_dict
    from services.llm_platform.credit_policy import (
        commercial_allowed,
        has_confirmed_commercial_capacity,
        require_confirmed_credit,
    )

    boot = bootstrap_llm_env()
    d = discover_google()
    row = type(
        "R",
        (),
        {
            "balance_source": d.balance_source,
            "free_allowance_remaining": d.free_allowance_remaining,
            "credit_balance": d.credit_balance,
        },
    )()
    ok, reason = commercial_allowed(row, provider="google")
    confirmed = has_confirmed_commercial_capacity(row)
    return {
        "bootstrap_ok": boot.ok,
        "credential_ok": d.credential_ok,
        "selected_model": d.selected_model,
        "models": d.models,
        "balance_source": d.balance_source,
        "free_allowance_remaining": d.free_allowance_remaining,
        "require_confirmed_credit": require_confirmed_credit(),
        "allow_paid": (os.getenv("ADK_GOOGLE_ALLOW_PAID") or "0").strip(),
        "commercial_allowed": ok,
        "commercial_block_reason": reason,
        "confirmed_capacity": confirmed,
        "flash_pro_inference": (
            "RUNNABLE"
            if ok and confirmed and d.credential_ok
            else "NOT_RUN"
        ),
        "not_run_blocker": None
        if ok and confirmed
        else (
            reason
            or "ADK_GOOGLE_FREE_ALLOWANCE unset — MANUAL_CHECK_REQUIRED ≠ free"
        ),
        "discovery": discovery_as_dict(d),
        "note": "No chat completions issued unless commercial_allowed+confirmed",
    }


async def _one_chat(model: str, code: str, *, want_heavy: bool) -> dict:
    from services.llm_platform.chat_adapter import chat_via_provider
    from services.llm_platform.resource_gate import decide_local_model

    decision = decide_local_model(want_heavy=want_heavy)
    if want_heavy and not decision.use_heavy:
        return {
            "ok": False,
            "skipped": True,
            "reason": decision.reason,
            "model": decision.model,
            "free_ram_mb": decision.free_ram_mb,
            "free_vram_mb": decision.free_vram_mb,
        }
    t0 = time.perf_counter()
    try:
        out = await chat_via_provider(
            "local",
            system="Reply with a single line VERDICT: PASS or VERDICT: FAIL only.",
            user=f"Review this Python code:\n```python\n{code}\n```",
            model_id=decision.model if want_heavy else model,
            max_tokens=1024,
            temperature=0.1,
            want_heavy=want_heavy,
        )
        ms = int((time.perf_counter() - t0) * 1000)
        text = (out.content or "").upper()
        verdict = (
            "PASS"
            if "VERDICT: PASS" in text
            else ("FAIL" if "VERDICT: FAIL" in text else "UNAVAILABLE")
        )
        return {
            "ok": True,
            "model": out.model,
            "latency_ms": ms,
            "input_tokens": out.input_tokens,
            "output_tokens": out.output_tokens,
            "verdict": verdict,
            "resource_reason": decision.reason,
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}"[:300],
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }


async def a4b_e4b_benchmark() -> dict:
    from services.llm_platform.env_bootstrap import bootstrap_llm_env
    from services.llm_platform.resource_gate import decide_local_model, e4b_model

    bootstrap_llm_env()
    gate = decide_local_model(want_heavy=True)
    held = json.loads(HELD.read_text(encoding="utf-8")) if HELD.exists() else {"cases": []}
    cases = [c for c in held.get("cases", []) if c.get("language") == "python"]
    frozen = json.loads(PACK.read_text(encoding="utf-8"))
    frozen_cases = [
        c for c in frozen.get("cases", []) if c.get("language") == "python"
    ][:8]  # bounded sample of frozen for wall-clock; held-out full

    report = {
        "gate": {
            "use_heavy": gate.use_heavy,
            "reason": gate.reason,
            "model": gate.model,
            "free_ram_mb": gate.free_ram_mb,
            "free_vram_mb": gate.free_vram_mb,
        },
        "e4b_model": e4b_model(),
        "status": "RUN" if gate.use_heavy else "NOT_RUN",
        "heldout": [],
        "frozen_sample": [],
    }
    if not gate.use_heavy:
        report["blocker"] = gate.reason
        report["note"] = (
            "A4B not used — insufficient free VRAM for new load or auto_load false "
            "and model not already resident"
        )
        return report

    for pack_name, pack_cases, key in (
        ("heldout_v1", cases, "heldout"),
        ("frozen_v1_sample", frozen_cases, "frozen_sample"),
    ):
        rows = []
        for c in pack_cases:
            e4b = await _one_chat(e4b_model(), c["code"], want_heavy=False)
            a4b = await _one_chat(gate.model, c["code"], want_heavy=True)
            rows.append(
                {
                    "id": c["id"],
                    "pack": pack_name,
                    "expect_passed": c.get("expect_passed"),
                    "e4b": e4b,
                    "a4b": a4b,
                }
            )
            print(pack_name, c["id"], "e4b", e4b.get("verdict"), "a4b", a4b.get("verdict"))
        report[key] = rows
    return report


def lm_studio_actual_config() -> dict:
    """Observe actual LM Studio runtime — do not claim unused .env context flags."""
    import json
    import urllib.request

    from services.llm_platform.env_bootstrap import bootstrap_llm_env

    bootstrap_llm_env()
    base = (
        os.getenv("LOCAL_BASE_URL") or os.getenv("LOCAL_LLM_BASE_URL") or ""
    ).rstrip("/")
    out: dict = {
        "base_url_configured": bool(base),
        "models": [],
        "env_context_flags": {
            "LOCAL_LLM_SIMPLE_CONTEXT": os.getenv("LOCAL_LLM_SIMPLE_CONTEXT"),
            "LOCAL_LLM_DEEP_CONTEXT": os.getenv("LOCAL_LLM_DEEP_CONTEXT"),
            "LOCAL_LLM_REASONING_ENABLED": os.getenv("LOCAL_LLM_REASONING_ENABLED"),
            "effective_in_adk": False,
            "note": "UNUSED by LocalProvider — LM Studio UI/server owns context/reasoning",
        },
    }
    if not base:
        out["ok"] = False
        out["error"] = "LOCAL_BASE_URL unset"
        return out
    try:
        with urllib.request.urlopen(f"{base}/models", timeout=8) as r:
            data = json.loads(r.read().decode())
        out["models"] = [m.get("id") for m in data.get("data") or []]
        out["ok"] = True
        out["a4b_listed"] = any("a4b" in (m or "").lower() for m in out["models"])
        out["e4b_listed"] = any("e4b" in (m or "").lower() for m in out["models"])
    except Exception as exc:
        out["ok"] = False
        out["error"] = f"{type(exc).__name__}: {exc}"[:200]
    return out


def main() -> int:
    import sys

    sys.path.insert(0, str(ROOT))
    # Prefer shared-libraries on host if present
    sl = ROOT.parent / "shared-libraries"
    if sl.is_dir():
        sys.path.insert(0, str(sl))

    report = {
        "generated_at": _now(),
        "pr": 4,
        "commit_hint": "31778f0+",
        "gemini": gemini_capacity_report(),
        "lm_studio": lm_studio_actual_config(),
        "a4b_vs_e4b": None,
        "gemini_flash_pro_bench": {
            "status": "NOT_RUN",
            "blocker": None,
        },
    }

    g = report["gemini"]
    report["gemini_flash_pro_bench"]["blocker"] = g.get("not_run_blocker")
    report["gemini_flash_pro_bench"]["status"] = g.get("flash_pro_inference")
    # Explicitly do not call Gemini chat without confirmed capacity
    if g.get("flash_pro_inference") == "RUNNABLE":
        report["gemini_flash_pro_bench"]["note"] = (
            "Capacity confirmed — Flash/Pro pack must be owner-triggered with "
            "bounded FREE_ALLOWANCE; this harness still skips auto spend."
        )
        report["gemini_flash_pro_bench"]["status"] = "NOT_RUN_OWNER_GATE"
        report["gemini_flash_pro_bench"]["blocker"] = (
            "Harness refuses automatic paid/free-allowance consumption; "
            "set ADK_ACCEPTANCE_RUN_GEMINI=1 with FREE_ALLOWANCE to enable"
        )
        if (os.getenv("ADK_ACCEPTANCE_RUN_GEMINI") or "").strip() in {
            "1",
            "true",
            "yes",
        }:
            report["gemini_flash_pro_bench"]["status"] = "AUTHORIZED_BUT_NOT_IMPLEMENTED_CHAT"
            report["gemini_flash_pro_bench"]["blocker"] = (
                "Chat bench path reserved — use operator FREE_ALLOWANCE decrements via router"
            )

    report["a4b_vs_e4b"] = asyncio.run(a4b_e4b_benchmark())

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("wrote", OUT)
    print(
        "gemini_inference",
        report["gemini_flash_pro_bench"]["status"],
        "a4b",
        report["a4b_vs_e4b"].get("status"),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
