#!/usr/bin/env python3
"""Measure ``estimate_review_tokens`` against LM Studio ``usage.prompt_tokens``.

Run inside the API container (local LM Studio only, E4B, max_tokens=1):

  docker exec autonogada-api-dev python scripts/measure_token_estimate.py \
      --out docs/benchmarks/token_estimate_calibration.json

For each sample the review prompt is built with the real ``_text_messages``; the
content cost is ``prompt_tokens(sample) - prompt_tokens(empty body)`` so the fixed
chat-template/instruction overhead is isolated. ``ratio = estimate / actual``;
ratio > 1 means over-estimation (conservative). No secrets are printed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MODEL = "google/gemma-4-e4b"
MAX_SAMPLE_EST = 5200  # keep each probe well inside an 8192 loaded context


def _base() -> str:
    return os.getenv("LOCAL_BASE_URL", "http://127.0.0.1:1234/v1").rstrip("/")


def prompt_tokens(messages: list[dict]) -> int:
    body = json.dumps(
        {
            "model": MODEL,
            "messages": messages,
            "max_tokens": 1,
            "temperature": 0,
            "stream": False,
        }
    ).encode()
    req = urllib.request.Request(
        f"{_base()}/chat/completions",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as r:
        data = json.loads(r.read().decode())
    return int((data.get("usage") or {}).get("prompt_tokens"))


def _windows(text: str, est_fn, limit: int, max_windows: int) -> list[str]:
    if est_fn(text) <= limit:
        return [text]
    out: list[str] = []
    buf: list[str] = []
    for ln in text.splitlines():
        cand = "\n".join(buf + [ln])
        if buf and est_fn(cand) > limit:
            out.append("\n".join(buf))
            buf = [ln]
            if len(out) >= max_windows:
                return out
        else:
            buf.append(ln)
    if buf and len(out) < max_windows:
        out.append("\n".join(buf))
    return out


def collect_samples(est_fn) -> list[dict]:
    samples: list[dict] = []
    src = ROOT / "fixtures" / "delivery_route_src"
    for rel, cls, lang in [
        ("delivery_route/excel_io.py", "python_ko_comments", "python"),
        ("delivery_route/optimizer.py", "python_ko_comments", "python"),
        ("tests/test_excel.py", "python_ko_comments", "python"),
        ("tests/test_optimizer.py", "python_ko_comments", "python"),
        ("api/openapi.yaml", "yaml_ascii", "yaml"),
        ("docs/architecture.md", "markdown_ko", "markdown"),
    ]:
        text = (src / rel).read_text(encoding="utf-8")
        for i, w in enumerate(_windows(text, est_fn, MAX_SAMPLE_EST, 2), start=1):
            samples.append({"id": f"{rel}#{i}", "class": cls, "language": lang, "text": w})
    pack = json.loads(
        (ROOT / "fixtures" / "golden_yaml_md_review_v1.json").read_text(encoding="utf-8")
    )
    for c in pack["cases"]:
        text = c["code"]
        if len(text) < 1500:
            continue
        has_ko = any(ord(ch) > 0x2000 for ch in text)
        cls = {
            ("yaml", True): "yaml_ko",
            ("yaml", False): "yaml_ascii",
            ("markdown", True): "markdown_ko",
            ("markdown", False): "markdown_en",
        }.get((c["language"], has_ko))
        if cls is None:
            continue
        for i, w in enumerate(_windows(text, est_fn, MAX_SAMPLE_EST, 1), start=1):
            samples.append(
                {"id": f"golden:{c['id']}#{i}", "class": cls, "language": c["language"], "text": w}
            )
    return samples


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    from services.review_context import estimate_review_tokens
    from services.review_llm import _text_messages

    base_cache: dict[str, int] = {}
    rows: list[dict] = []
    for s in collect_samples(estimate_review_tokens):
        lang = s["language"]
        if lang not in base_cache:
            base_cache[lang] = prompt_tokens(_text_messages("", None, lang))
        total = prompt_tokens(_text_messages(s["text"], None, lang))
        actual = max(1, total - base_cache[lang])
        est = estimate_review_tokens(s["text"])
        ascii_n = sum(1 for ch in s["text"] if ord(ch) < 128)
        rows.append(
            {
                "id": s["id"],
                "class": s["class"],
                "chars": len(s["text"]),
                "ascii_chars": ascii_n,
                "nonascii_chars": len(s["text"]) - ascii_n,
                "estimated": est,
                "actual_content_tokens": actual,
                "prompt_tokens_total": total,
                "ratio_est_over_actual": round(est / actual, 3),
            }
        )
        print(rows[-1]["id"], rows[-1]["class"], est, actual, rows[-1]["ratio_est_over_actual"], flush=True)

    by_class: dict[str, dict] = {}
    for r in rows:
        d = by_class.setdefault(r["class"], {"n": 0, "est": 0, "actual": 0, "ratios": []})
        d["n"] += 1
        d["est"] += r["estimated"]
        d["actual"] += r["actual_content_tokens"]
        d["ratios"].append(r["ratio_est_over_actual"])
    summary = {
        k: {
            "samples": v["n"],
            "ratio_total": round(v["est"] / v["actual"], 3),
            "ratio_min": min(v["ratios"]),
            "ratio_max": max(v["ratios"]),
        }
        for k, v in by_class.items()
    }
    # Least squares: actual = a*ascii + b*nonascii (chars per token = 1/a, 1/b).
    import itertools  # noqa: F401

    sxx = sum(r["ascii_chars"] ** 2 for r in rows)
    syy = sum(r["nonascii_chars"] ** 2 for r in rows)
    sxy = sum(r["ascii_chars"] * r["nonascii_chars"] for r in rows)
    bx = sum(r["ascii_chars"] * r["actual_content_tokens"] for r in rows)
    by = sum(r["nonascii_chars"] * r["actual_content_tokens"] for r in rows)
    det = sxx * syy - sxy * sxy
    fit = None
    if det:
        a = (bx * syy - by * sxy) / det
        b = (by * sxx - bx * sxy) / det
        fit = {
            "tokens_per_ascii_char": round(a, 4),
            "tokens_per_nonascii_char": round(b, 4),
            "ascii_chars_per_token": round(1 / a, 3) if a > 0 else None,
        }
    report = {
        "model": MODEL,
        "method": "usage.prompt_tokens(sample) - usage.prompt_tokens(empty body), max_tokens=1",
        "samples": rows,
        "summary_by_class": summary,
        "least_squares_fit": fit,
        "current_estimator": "ascii (n+2)//3 + 1 per non-ascii char",
    }
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print("summary", json.dumps(summary, ensure_ascii=False))
    print("fit", json.dumps(fit))
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
