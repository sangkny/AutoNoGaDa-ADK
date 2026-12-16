"""Run frozen E4B LLM-gate benchmark against live ADK (local LM Studio only).

Writes docs/benchmarks/e4b_llm_gate_latest.json — never fabricates scores.
Missing token/latency fields stay null (never coerced to 0).
Auth: developer/dev123 from tests; tokens are not printed.
"""
from __future__ import annotations

import hashlib
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from services.benchmark_classify import classify_review_outcome, label_match, summarize_rows
from services.evidence_automation import code_sha256, normalize_source_for_hash

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "fixtures" / "golden_review_labels_v1.json"
OUT = ROOT / "docs" / "benchmarks" / "e4b_llm_gate_latest.json"
BASE = "http://127.0.0.1:8000"  # inside container; host smoke uses 8002
E4B = "google/gemma-4-e4b"


def _token() -> str:
    data = urllib.parse.urlencode(
        {"username": "developer", "password": "dev123"}
    ).encode()
    req = urllib.request.Request(
        f"{BASE}/api/v1/auth/token", data=data, method="POST"
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())["access_token"]


def _review(
    tok: str, code: str, language: str
) -> tuple[dict | None, int, str, int | None]:
    payload = json.dumps({"code": code, "language": language}).encode()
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
            return body, int((time.perf_counter() - t0) * 1000), tok, None
    except urllib.error.HTTPError as e:
        return None, int((time.perf_counter() - t0) * 1000), tok, e.code


def main() -> None:
    pack = json.loads(PACK.read_text(encoding="utf-8"))
    cases = [c for c in pack["cases"] if c.get("language") == "python"]
    tok = _token()
    rows: list[dict] = []
    runtime_commit = None
    try:
        with urllib.request.urlopen(f"{BASE}/health", timeout=10) as hr:
            health = json.loads(hr.read().decode())
            runtime_commit = health.get("commit_sha") or health.get("version")
    except Exception:
        runtime_commit = None

    for c in cases:
        expect = bool(c.get("expect_passed"))
        expected_sha = code_sha256(c["code"])
        body, wall_ms, tok, err = _review(tok, c["code"], "python")
        if err == 401:
            tok = _token()
            body, wall_ms, tok, err = _review(tok, c["code"], "python")

        decision = classify_review_outcome(body, http_error=err)
        match = label_match(expect, decision)

        # Prefer server latency; fall back to wall clock; never invent 0 for LLM calls
        server_ms = (body or {}).get("latency_ms") if body else None
        if server_ms is None or (server_ms == 0 and decision not in {"STATIC_REJECT"}):
            latency = wall_ms if wall_ms > 0 else None
        else:
            latency = int(server_ms)

        tokens_est = (body or {}).get("tokens_estimated") if body else None
        tokens_in = (body or {}).get("tokens_input") if body else None
        tokens_out = (body or {}).get("tokens_output") if body else None
        tokens_source = (body or {}).get("tokens_source") if body else None
        # Treat literal 0 tokens on LLM-used path as missing
        if body and body.get("llm_used") and not tokens_est:
            tokens_est = None
            tokens_in = tokens_in or None
            tokens_out = tokens_out or None

        model = (body or {}).get("model") if body else None
        sha = (body or {}).get("code_sha256") if body else None
        sha_ok = bool(sha) and sha == expected_sha
        model_ok = model == E4B if model else False

        rows.append(
            {
                "id": c["id"],
                "expect_passed": expect,
                "decision": decision,
                "label_match": match,
                "passed": bool((body or {}).get("passed")) if body else False,
                "verdict": (body or {}).get("verdict") if body else None,
                "verdict_source": (body or {}).get("verdict_source") if body else None,
                "llm_used": bool((body or {}).get("llm_used")) if body else False,
                "model": model,
                "model_is_e4b": model_ok,
                "runtime_base_url": (body or {}).get("runtime_base_url")
                if body
                else None,
                "code_sha256": sha,
                "expected_code_sha256": expected_sha,
                "sha_match": sha_ok,
                "feedback_prefix": ((body or {}).get("feedback") or "")[:160]
                if body
                else "",
                "latency_ms": latency,
                "tokens_estimated": tokens_est,
                "tokens_input": tokens_in,
                "tokens_output": tokens_out,
                "tokens_source": tokens_source,
                "http_error": err,
                "static_errors": (body or {}).get("static_errors") if body else [],
            }
        )
        print(
            c["id"],
            decision,
            "expect",
            expect,
            "match",
            match,
            "sha_ok",
            sha_ok,
            "model",
            model,
            "ms",
            latency,
            "tok",
            tokens_est,
        )

    summary = summarize_rows(rows)
    sha_mismatches = [r["id"] for r in rows if r.get("sha_match") is False]
    non_e4b = [r["id"] for r in rows if r.get("model") and not r.get("model_is_e4b")]
    provider_n = sum(1 for r in rows if r.get("tokens_source") == "provider")
    estimated_n = sum(1 for r in rows if r.get("tokens_source") == "estimated")
    runtime_urls = sorted(
        {r.get("runtime_base_url") for r in rows if r.get("runtime_base_url")}
    )
    out = {
        "pack_id": pack.get("pack_id"),
        "pack_version": pack.get("version"),
        "frozen_case_count": len(cases),
        "runtime_commit": runtime_commit,
        "runtime_base_urls": runtime_urls,
        "model_policy": E4B,
        "model_observed": next((r["model"] for r in rows if r.get("model")), None),
        "sha_mismatches": sha_mismatches,
        "non_e4b_models": non_e4b,
        "tokens_source_provider_n": provider_n,
        "tokens_source_estimated_n": estimated_n,
        "review_mode": "dual_text_json_schema",
        **summary,
        "cases": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        "COVERAGE",
        summary["decision_coverage"],
        "COND_ACC",
        summary["conditional_accuracy"],
        "FA",
        summary["false_acceptance"],
        "FR",
        summary["false_rejection"],
        "UNAVAIL",
        summary["unavailable"],
        "→",
        OUT,
    )


if __name__ == "__main__":
    main()
