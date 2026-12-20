#!/usr/bin/env python3
"""In-process split-review quality benchmark (local LM Studio E4B only).

Run INSIDE the API container so it uses the same code path as the review API
(sanitize -> routed_dual_review LOCAL_ONLY -> dual_review_code) without HTTP/auth:

  docker exec autonogada-api-dev python scripts/run_chunk_quality_benchmark.py \
      --phase after --context std --out docs/benchmarks/chunk_quality_after_std.json

``--context-tokens N`` simulates a smaller loaded context window by patching only the
resolver result (the real model stays loaded with its real context). Works on both the
pre-fix and post-fix code (it only reads fields that exist in both). Never prints
tokens or passwords.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PACK = ROOT / "fixtures" / "golden_delivery_route_review_v1.json"


def _summarize(rows: list[dict]) -> dict:
    def ratio(sel, key):
        sub = [r for r in rows if sel(r)]
        if not sub:
            return None
        return round(sum(1 for r in sub if key(r)) / len(sub), 4)

    n = len(rows)
    decisive = lambda r: r["verdict"] in {"PASS", "FAIL"}  # noqa: E731
    return {
        "reviews": n,
        "chunk_count_mean": round(sum(r["chunk_count"] for r in rows) / n, 3) if n else None,
        "chunk_count_max": max((r["chunk_count"] for r in rows), default=None),
        "window_splits_total": sum(r["window_splits"] for r in rows),
        "chunk_conflicts_total": sum(r["chunk_conflicts"] for r in rows),
        "chunk_conflicts_resolved_total": sum(r.get("conflicts_resolved", 0) for r in rows),
        "label_match_rate": ratio(lambda r: True, lambda r: r["label_match"]),
        "normal_pass_ratio": ratio(
            lambda r: r["kind"] == "normal", lambda r: r["verdict"] == "PASS"
        ),
        "normal_unavailable_ratio": ratio(
            lambda r: r["kind"] == "normal", lambda r: not decisive(r)
        ),
        "bug_fail_ratio": ratio(
            lambda r: r["kind"] == "bug", lambda r: r["verdict"] == "FAIL"
        ),
        "bug_fail_ratio_blatant": ratio(
            lambda r: r["kind"] == "bug" and r.get("bug_class") == "blatant",
            lambda r: r["verdict"] == "FAIL",
        ),
        "bug_fail_ratio_subtle": ratio(
            lambda r: r["kind"] == "bug" and r.get("bug_class") == "subtle",
            lambda r: r["verdict"] == "FAIL",
        ),
        "bug_pass_count": sum(
            1 for r in rows if r["kind"] == "bug" and r["verdict"] == "PASS"
        ),
        "context_exceeded_count": sum(1 for r in rows if r["context_exceeded"]),
        "elapsed_s_mean": round(sum(r["elapsed_s"] for r in rows) / n, 2) if n else None,
    }


async def _run(args) -> int:
    from config import get_settings
    from services import review_context, review_llm
    from services.review_static import sanitize_code_for_llm_review

    pack = json.loads(PACK.read_text(encoding="utf-8"))
    cases = pack["cases"]
    if args.case_id:
        cases = [c for c in cases if c["id"] in set(args.case_id)]
    if args.kind:
        cases = [c for c in cases if c["kind"] == args.kind]
    settings = get_settings()
    base_max_tokens = int(settings.review_response_max_tokens)
    timeout_ms = int(settings.review_call_timeout_ms)
    try:  # post-fix policy (multi-file bundles get the 2048 floor); absent on pre-fix code
        from services.review_static import review_response_max_tokens as _policy
    except ImportError:
        _policy = None

    if args.context_tokens:
        sim = int(args.context_tokens)
        review_llm.resolve_review_context_tokens = (  # type: ignore[assignment]
            lambda model, base_url=None: (sim, "simulated")
        )

    window_calls = {"n": 0}
    orig_window = review_context._window_lines

    def counting_window(text, budget):
        out = orig_window(text, budget)
        if len(out) > 1:
            window_calls["n"] += 1
        return out

    review_context._window_lines = counting_window  # type: ignore[assignment]

    rows: list[dict] = []
    for rep in range(1, args.repeats + 1):
        for c in cases:
            ctx = pack["contexts"][f"{c['task']}:{args.context}"]
            code, _notes = sanitize_code_for_llm_review(c["code"], c["language"])
            window_calls["n"] = 0
            if args.max_tokens:
                max_tokens = int(args.max_tokens)
            elif _policy is not None:
                max_tokens = _policy(base_max_tokens, c["language"], code)
            else:
                max_tokens = base_max_tokens
            t0 = time.perf_counter()
            out = await review_llm.routed_dual_review(
                code,
                context=ctx,
                language=c["language"],
                max_tokens=max_tokens,
                timeout_ms=timeout_ms,
                db=None,
                policy="LOCAL_ONLY",
            )
            elapsed = time.perf_counter() - t0
            meta = dict(out.review_meta or {})
            chunk_rows = meta.get("chunks") or []
            n_chunks = int(meta.get("chunk_count") or 1)
            if n_chunks > 1:
                conflicts = sum(
                    1
                    for r in chunk_rows
                    if r.get("verdict_source") == "dual_conflict" or r.get("conflict_initial")
                )
            else:
                conflicts = int(
                    out.reconcile_note == "dual_conflict" or bool(meta.get("conflict_initial"))
                )
            reason = out.unavailable_reason or ""
            row = {
                "id": c["id"],
                "kind": c["kind"],
                "bug_class": (c.get("bug") or {}).get("class"),
                "repeat": rep,
                "expect_verdict": c["expect_verdict"],
                "verdict": out.verdict,
                "unavailable_reason": reason or None,
                "label_match": bool(
                    out.verdict in {"PASS", "FAIL"} and out.verdict == c["expect_verdict"]
                ),
                "chunk_count": n_chunks,
                "split": meta.get("split"),
                "window_splits": window_calls["n"],
                "chunk_conflicts": conflicts,
                "conflicts_resolved": sum(
                    1 for r in chunk_rows if r.get("conflict_resolved")
                ),
                "max_tokens": max_tokens,
                "context_exceeded": "CONTEXT_EXCEEDED" in reason,
                "context_trimmed": bool(meta.get("context_trimmed")),
                "elapsed_s": round(elapsed, 2),
                "verdict_source": out.reconcile_note,
                "chunk_rows": chunk_rows,
                "provider": out.provider,
            }
            rows.append(row)
            if out.provider != "local":
                print("STOP: non-local provider", out.provider, flush=True)
                return 2
            print(
                args.phase,
                args.context,
                rep,
                c["id"],
                out.verdict,
                f"chunks={n_chunks}",
                f"win={row['window_splits']}",
                f"conf={conflicts}",
                f"{elapsed:.1f}s",
                flush=True,
            )

    report = {
        "phase": args.phase,
        "context_variant": args.context,
        "simulated_context_tokens": args.context_tokens or None,
        "pack_id": pack["pack_id"],
        "source_sha": pack["source"]["sha"],
        "repeats": args.repeats,
        "cases": len(cases),
        "max_tokens_override": args.max_tokens or None,
        "summary": _summarize(rows),
        "rows": rows,
        "provider_constraint": "local LM Studio E4B only (in-process)",
    }
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = ROOT / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print("wrote", out_path)
    print("summary", json.dumps(report["summary"], ensure_ascii=False))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", default="before", choices=["before", "after"])
    ap.add_argument("--context", default="std", choices=["std", "long"])
    ap.add_argument("--context-tokens", type=int, default=0)
    ap.add_argument(
        "--max-tokens",
        type=int,
        default=0,
        help="0 = production policy; N = force (e.g. 1024 to isolate chunking from the token floor)",
    )
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--kind", default="", choices=["", "normal", "bug"])
    ap.add_argument("--case-id", action="append", default=[])
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
