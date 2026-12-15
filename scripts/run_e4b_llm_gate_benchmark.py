"""Run E4B LLM-gate benchmark against live ADK (local LM Studio only).

Writes docs/benchmarks/e4b_llm_gate_latest.json — never fabricates scores.
Auth: developer/dev123 from tests; tokens are not printed.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "fixtures" / "golden_review_labels_v1.json"
OUT = ROOT / "docs" / "benchmarks" / "e4b_llm_gate_latest.json"
BASE = "http://127.0.0.1:8000"


def _token() -> str:
    data = urllib.parse.urlencode(
        {"username": "developer", "password": "dev123"}
    ).encode()
    req = urllib.request.Request(
        f"{BASE}/api/v1/auth/token", data=data, method="POST"
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())["access_token"]


def _review(tok: str, code: str, language: str) -> tuple[dict | None, int, str, int | None]:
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
    rows = []
    fa = fr = unavail = 0
    for c in cases:
        expect = bool(c.get("expect_passed"))
        body, ms, tok, err = _review(tok, c["code"], "python")
        if err == 401:
            tok = _token()
            body, ms, tok, err = _review(tok, c["code"], "python")
        fb = (body or {}).get("feedback") or ""
        passed = bool((body or {}).get("passed")) if body else False
        unavailable = fb.startswith("LLM_UNAVAILABLE:")
        if unavailable:
            unavail += 1
        if expect and (unavailable or not passed):
            correct = False
            if not unavailable and not passed:
                fr += 1  # false rejection
            # unavailable on expect-PASS counted as miss (not FA)
        elif (not expect) and passed:
            correct = False
            fa += 1  # false acceptance
        elif expect and passed:
            correct = True
        else:
            correct = True  # expect fail and not passed
        rows.append(
            {
                "id": c["id"],
                "expect_passed": expect,
                "passed": passed,
                "verdict": (body or {}).get("verdict"),
                "llm_used": (body or {}).get("llm_used"),
                "model": (body or {}).get("model"),
                "code_sha256": (body or {}).get("code_sha256"),
                "feedback_prefix": fb[:160],
                "latency_ms": ms if body else ms,
                "tokens_estimated": (body or {}).get("tokens_estimated"),
                "tokens_input": (body or {}).get("tokens_input"),
                "tokens_output": (body or {}).get("tokens_output"),
                "correct": correct,
                "unavailable": unavailable,
                "http_error": err,
            }
        )
        print(
            c["id"],
            "expect",
            expect,
            "passed",
            passed,
            "correct",
            correct,
            "ms",
            ms,
            "unavail",
            unavailable,
        )

    n = len(rows)
    correct_n = sum(1 for r in rows if r["correct"])
    out = {
        "pack_id": pack.get("pack_id"),
        "pack_version": pack.get("version"),
        "model_observed": next(
            (r["model"] for r in rows if r.get("model")), None
        ),
        "labeled_cases": n,
        "correct_cases": correct_n,
        "accuracy": round(correct_n / n, 4) if n else None,
        "false_acceptance": fa,
        "false_rejection": fr,
        "unavailable": unavail,
        "latency_ms_mean": int(sum(r["latency_ms"] for r in rows) / n) if n else 0,
        "tokens_estimated_total": sum(int(r.get("tokens_estimated") or 0) for r in rows),
        "misses": [r["id"] for r in rows if not r["correct"]],
        "cases": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        "ACCURACY",
        out["accuracy"],
        "FA",
        fa,
        "FR",
        fr,
        "UNAVAIL",
        unavail,
        "→",
        OUT,
    )


if __name__ == "__main__":
    main()
