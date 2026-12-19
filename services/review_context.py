"""Context-budget planning for long review inputs.

Uses only confirmed LM Studio loaded context length, else an explicit config
value. Does not invent a context size. Split merge is fail-closed.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from typing import Any

from services.review_static import normalize_review_language

PROMPT_OVERHEAD_TOKENS = 900
CONTEXT_SAFETY_TOKENS = 4096
MIN_CHUNK_BUDGET = 256

_FILE_MARK_RE = re.compile(r"^# --- file: (.+?) ---[ \t]*$", re.MULTILINE)
_MD_HEADING_RE = re.compile(r"^#{1,3} .+$", re.MULTILINE)
_YAML_TOP_RE = re.compile(r"^[A-Za-z0-9_./-][^:\n]*:.*$", re.MULTILINE)

_CONTEXT_ERROR_MARKERS = (
    "context size has been exceeded",
    "context length exceeded",
    "context_length_exceeded",
    "maximum context length",
    "too many tokens",
    "n_ctx",
)


def is_context_exceeded_error(text: str | None) -> bool:
    blob = (text or "").lower()
    return any(m in blob for m in _CONTEXT_ERROR_MARKERS)


def estimate_review_tokens(text: str | None) -> int:
    """Conservative token estimate: ASCII ~3 chars/token, otherwise 1 char/token."""
    raw = text or ""
    ascii_n = sum(1 for ch in raw if ord(ch) < 128)
    other = len(raw) - ascii_n
    return max(0, (ascii_n + 2) // 3 + other)


def lm_studio_root(base_url: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    if base.endswith("/v1"):
        base = base[:-3]
    return base.rstrip("/")


def probe_loaded_context_length(
    model: str, *, base_url: str | None = None, timeout_s: float = 5.0
) -> tuple[int | None, str]:
    """Return loaded context length from LM Studio /api/v0/models when present."""
    root = lm_studio_root(
        base_url
        or os.getenv("LOCAL_BASE_URL", "http://127.0.0.1:1234/v1")
    )
    if not root:
        return None, "unknown"
    try:
        with urllib.request.urlopen(f"{root}/api/v0/models", timeout=timeout_s) as r:
            data = json.loads(r.read().decode())
    except Exception:
        return None, "unknown"
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return None, "unknown"
    want = (model or "").strip()
    for row in rows:
        if not isinstance(row, dict):
            continue
        mid = str(row.get("id") or "")
        if mid != want:
            continue
        state = str(row.get("state") or "").lower()
        loaded = row.get("loaded_context_length")
        if state == "loaded" and isinstance(loaded, int) and loaded > 0:
            return loaded, "lm_studio_loaded_context_length"
        return None, "unknown"
    return None, "unknown"


def config_review_context_tokens() -> int | None:
    raw = (os.getenv("LOCAL_LLM_REVIEW_CONTEXT_TOKENS") or "").strip()
    if not raw:
        try:
            from config import get_settings

            val = getattr(get_settings(), "local_llm_review_context_tokens", None)
            if isinstance(val, int) and val > 0:
                return val
        except Exception:
            return None
        return None
    try:
        n = int(raw)
    except ValueError:
        return None
    return n if n > 0 else None


def resolve_review_context_tokens(
    model: str, *, base_url: str | None = None
) -> tuple[int | None, str]:
    loaded, src = probe_loaded_context_length(model, base_url=base_url)
    if loaded:
        return loaded, src
    cfg = config_review_context_tokens()
    if cfg:
        return cfg, "config"
    return None, "unknown"


def input_token_budget(context_tokens: int, max_tokens: int) -> int:
    budget = (
        int(context_tokens)
        - int(max_tokens)
        - PROMPT_OVERHEAD_TOKENS
        - CONTEXT_SAFETY_TOKENS
    )
    return max(MIN_CHUNK_BUDGET, budget)


def _split_by_file_markers(code: str) -> list[tuple[str, str]]:
    matches = list(_FILE_MARK_RE.finditer(code or ""))
    if len(matches) < 2:
        return [("document", code or "")]
    chunks: list[tuple[str, str]] = []
    for i, m in enumerate(matches):
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(code)
        name = m.group(1).strip() or f"file_{i+1}"
        chunks.append((name, code[start:end].strip() + "\n"))
    return chunks


def _chunk_language(name: str, parent: str) -> str:
    lower = name.lower()
    if lower.endswith((".yaml", ".yml")):
        return "yaml"
    if lower.endswith((".md", ".markdown")):
        return "markdown"
    return parent


def _yaml_header(code: str) -> str:
    lines = (code or "").splitlines()
    header: list[str] = []
    for ln in lines:
        if ln.startswith("paths:") or ln.startswith("services:"):
            header.append(ln)
            break
        header.append(ln)
        if len(header) >= 40:
            break
    return "\n".join(header).strip()


def _split_markdown_sections(code: str) -> list[str]:
    matches = list(_MD_HEADING_RE.finditer(code or ""))
    if len(matches) < 2:
        return [code or ""]
    parts: list[str] = []
    if matches[0].start() > 0:
        pre = code[: matches[0].start()].strip()
        if pre:
            parts.append(pre)
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(code)
        parts.append(code[m.start() : end].strip())
    return [p for p in parts if p]


def _split_yaml_sections(code: str) -> list[str]:
    lines = (code or "").splitlines()
    if not lines:
        return [""]
    header = _yaml_header(code)
    # Prefer OpenAPI path items, else top-level keys.
    starts = [
        i
        for i, ln in enumerate(lines)
        if ln.startswith("  /") or (ln and not ln.startswith(" ") and ln.endswith(":"))
    ]
    if len(starts) < 2:
        return [code or ""]
    parts: list[str] = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else len(lines)
        body = "\n".join(lines[start:end]).strip()
        if not body:
            continue
        if i == 0:
            parts.append("\n".join(lines[:end]).strip())
        else:
            parts.append(f"{header}\n{body}" if header else body)
    return parts or [code or ""]


def _pack_parts(parts: list[str], budget: int) -> list[str]:
    packed: list[str] = []
    buf = ""
    for part in parts:
        candidate = part if not buf else f"{buf}\n\n{part}"
        if estimate_review_tokens(candidate) <= budget:
            buf = candidate
            continue
        if buf:
            packed.append(buf)
        if estimate_review_tokens(part) <= budget:
            buf = part
        else:
            packed.extend(_window_lines(part, budget))
            buf = ""
    if buf:
        packed.append(buf)
    return packed or [""]


def _window_lines(text: str, budget: int) -> list[str]:
    lines = (text or "").splitlines()
    out: list[str] = []
    buf: list[str] = []
    for ln in lines:
        cand = "\n".join(buf + [ln])
        if buf and estimate_review_tokens(cand) > budget:
            out.append("\n".join(buf))
            buf = [ln]
        else:
            buf.append(ln)
    if buf:
        out.append("\n".join(buf))
    return out or [text or ""]


def _split_one_document(code: str, language: str, budget: int) -> list[str]:
    if estimate_review_tokens(code) <= budget:
        return [code]
    kind = normalize_review_language(language)
    if kind == "markdown":
        parts = _split_markdown_sections(code)
    elif kind == "yaml":
        parts = _split_yaml_sections(code)
    else:
        parts = _split_markdown_sections(code)
        if len(parts) < 2:
            parts = _split_yaml_sections(code)
    packed = _pack_parts(parts, budget)
    if len(packed) == 1 and estimate_review_tokens(packed[0]) > budget:
        return _window_lines(code, budget)
    return packed


def plan_review_chunks(
    code: str,
    *,
    language: str | None,
    context: str | None,
    budget_tokens: int,
) -> list[dict[str, Any]]:
    """Split by file markers, then by in-file sections, to fit the token budget."""
    parent = normalize_review_language(language)
    ctx_tokens = estimate_review_tokens(context)
    body_budget = max(MIN_CHUNK_BUDGET, budget_tokens - ctx_tokens)
    files = _split_by_file_markers(code)
    chunks: list[dict[str, Any]] = []
    split_mode = "none"
    if len(files) > 1:
        split_mode = "file"
    for name, body in files:
        lang = _chunk_language(name, parent)
        pieces = _split_one_document(body, lang, body_budget)
        if len(pieces) > 1:
            split_mode = "section" if split_mode == "none" else "file+section"
        for i, piece in enumerate(pieces, start=1):
            chunk_id = name if len(pieces) == 1 else f"{name}#{i}"
            chunks.append(
                {
                    "id": chunk_id,
                    "language": lang,
                    "text": piece,
                    "tokens_estimated": estimate_review_tokens(piece) + ctx_tokens,
                }
            )
    if not chunks:
        chunks = [
            {
                "id": "document",
                "language": parent,
                "text": code or "",
                "tokens_estimated": estimate_review_tokens(code) + ctx_tokens,
            }
        ]
    if len(chunks) == 1:
        split_mode = "none"
    for ch in chunks:
        ch["split"] = split_mode
    return chunks


def merge_chunk_verdicts(
    chunk_rows: list[dict[str, Any]],
) -> tuple[str | None, str | None, str]:
    """All PASS → PASS; any FAIL → FAIL; any undecidable → UNAVAILABLE."""
    if not chunk_rows:
        return None, "LLM_UNAVAILABLE: no review chunks", "chunk_none"
    if any(r.get("unavailable") or r.get("verdict") not in {"PASS", "FAIL"} for r in chunk_rows):
        return (
            None,
            "LLM_UNAVAILABLE: one or more review chunks had no decisive verdict",
            "chunk_unavailable",
        )
    if any(r.get("verdict") == "FAIL" for r in chunk_rows):
        return "FAIL", None, "chunk_any_fail"
    if all(r.get("verdict") == "PASS" for r in chunk_rows):
        return "PASS", None, "chunk_all_pass"
    return None, "LLM_UNAVAILABLE: chunk merge produced no verdict", "chunk_none"


