"""Comparative multi-provider benchmark (frozen + held-out).

Uses only configured providers. Never fabricates credits or scores.
Local E4B always included. External providers only when keys + allow flag set.
Writes docs/benchmarks/multi_provider_latest.json
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from pathlib import Path

from services.benchmark_classify import classify_review_outcome, label_match, summarize_rows
from services.evidence_automation import code_sha256

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "fixtures" / "golden_review_labels_v1.json"
HELD = ROOT / "fixtures" / "heldout_review_labels_v1.json"
OUT = ROOT / "docs" / "benchmarks" / "multi_provider_latest.json"
BASE = os.getenv("ADK_BENCH_BASE", "http://127.0.0.1:8000")


def _token() -> str:
    data = urllib.parse.urlencode(
        {"username": "developer", "password": "dev123"}
    ).encode()
    req = urllib.request.Request(f"{BASE}/api/v1/auth/token", data=data, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())["access_token"]


def _review(tok: str, code: str) -> tuple[dict | None, int, int | None]:
    payload = json.dumps({"code": code, "language": "python"}).encode()
    req = urllib.request.Request(
        f"{BASE}/api/v1/pipeline/review",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {tok}",
            "Content-Type": "application/json",
        },
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            body = json.loads(r.read().decode())
            return body, int((time.perf_counter() - t0) * 1000), None
    except urllib.error.HTTPError as e:
        return None, int((time.perf_counter() - t0) * 1000), e.code


def _run_pack(tok: str, cases: list[dict], pack_name: str) -> dict:
    rows = []
    for c in cases:
        expect = bool(c.get("expect_passed"))
        body, wall_ms, err = _review(tok, c["code"])
        if err == 401:
            tok = _token()
            body, wall_ms, err = _review(tok, c["code"])
        decision = classify_review_outcome(body, http_error=err)
        match = label_match(expect, decision)
        rows.append(
            {
                "id": c["id"],
                "pack": pack_name,
                "expect_passed": expect,
                "decision": decision,
                "label_match": match,
                "provider": (body or {}).get("provider"),
                "model": (body or {}).get("model"),
                "routing_policy": (body or {}).get("routing_policy"),
                "latency_ms": (body or {}).get("latency_ms") or wall_ms,
                "tokens_estimated": (body or {}).get("tokens_estimated"),
                "tokens_source": (body or {}).get("tokens_source"),
                "code_sha256": (body or {}).get("code_sha256"),
                "sha_match": ((body or {}).get("code_sha256") == code_sha256(c["code"]))
                if body
                else False,
                "deferred": bool((body or {}).get("deferred")) if body else False,
            }
        )
        print(pack_name, c["id"], decision, (body or {}).get("provider"), (body or {}).get("model"))
    summary = summarize_rows(rows)
    return {"pack": pack_name, "summary": summary, "cases": rows}


def main() -> None:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    frozen = [c for c in pack["cases"] if c.get("language") == "python"]
    heldout = []
    if HELD.exists():
        held = json.loads(HELD.read_text(encoding="utf-8"))
        heldout = [c for c in held.get("cases", []) if c.get("language") == "python"]

    tok = _token()
    # Live discovery snapshot (null credits stay null)
    discovery = None
    try:
        req = urllib.request.Request(
            f"{BASE}/api/v1/llm/discovery/live",
            headers={"Authorization": f"Bearer {tok}"},
        )
        with urllib.request.urlopen(req, timeout=60) as r:
            discovery = json.loads(r.read().decode())
    except Exception as exc:
        discovery = {"error": str(exc)}

    frozen_out = _run_pack(tok, frozen, "frozen_v1")
    held_out = _run_pack(tok, heldout, "heldout_v1") if heldout else None

    out = {
        "routing_policy": os.getenv("ADK_ROUTING_POLICY", "CREDIT_FIRST"),
        "review_allow_external": os.getenv("ADK_REVIEW_ALLOW_EXTERNAL", "0"),
        "discovery": discovery,
        "frozen": frozen_out,
        "heldout": held_out,
        "notes": [
            "No automatic purchases or top-ups.",
            "credit_balance null means unknown — not zero.",
            "Local Gemma 4 E4B is the always-on fallback; A4B is never auto-loaded.",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        "FROZEN_COVERAGE",
        frozen_out["summary"].get("decision_coverage"),
        "FA",
        frozen_out["summary"].get("false_acceptance"),
        "→",
        OUT,
    )


if __name__ == "__main__":
    main()
