"""Context-budget planning for long review inputs.

Uses only confirmed LM Studio loaded context length, else an explicit config
value. Does not invent a context size. Split merge is fail-closed.

Chunk planning (quality fix, PR fix/review-chunk-quality):
- whole files are packed together up to the budget (order preserved) so a bundle
  that fits is reviewed in ONE chunk;
- an oversized Python file is cut only at top-level def/class boundaries (ast, with a
  blank-line fallback); every part carries a short FILE OVERVIEW; a line window is the
  last resort for a single function larger than the budget;
- an oversized context is trimmed (head + tail) to 25% of the budget and flagged.
"""
from __future__ import annotations

import ast
import json
import math
import os
import re
import urllib.request
from typing import Any

from services.review_static import normalize_review_language

# Measured fixed chat-template + instruction cost is ~365-427 tokens
# (docs/benchmarks/token_estimate_calibration.json); 900 keeps >2x margin.
PROMPT_OVERHEAD_TOKENS = 900
# Safety margin = 12.5% of the loaded context, at least 1024 tokens.
# 32768 -> 4096 (the previous fixed margin); 8192 -> 1024 instead of 4096.
CONTEXT_SAFETY_RATIO = 0.125
CONTEXT_SAFETY_MIN_TOKENS = 1024
CONTEXT_SAFETY_TOKENS = 4096  # legacy fixed margin (value at a 32768 window)
MIN_CHUNK_BUDGET = 256
# Review context (task prompt) may use at most this share of the input budget.
CONTEXT_MAX_BUDGET_RATIO = 0.25
CONTEXT_MIN_TOKENS = 64
CONTEXT_TRIM_MARKER = "\n[... context trimmed by ADK: middle omitted ...]\n"
PART_HEADER_TOKENS = 40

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

_DEF_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

NOTICE_FRAGMENT = (
    "This chunk contains only PART of a file; the FILE OVERVIEW lists the imports and "
    "top-level names of the whole file. Do not FAIL because a function, class, import, "
    "constant or test is defined in another part or another chunk, or because the part "
    "starts or ends between definitions."
)
NOTICE_BUNDLE = (
    "This chunk holds whole files from a larger multi-file bundle; the other files are "
    "reviewed in other chunks. Do not FAIL because something is defined in a file that is "
    "not in this chunk."
)
NOTICE_DOCUMENT = (
    "Judge only this fragment's well-formedness and local completeness. "
    "Do not FAIL solely because document-level keys live in another chunk."
)


def is_context_exceeded_error(text: str | None) -> bool:
    blob = (text or "").lower()
    return any(m in blob for m in _CONTEXT_ERROR_MARKERS)


def estimate_scale() -> float:
    """Calibration factor for the token estimator (default 1.0 = uncalibrated)."""
    raw = (os.getenv("LOCAL_LLM_REVIEW_TOKEN_ESTIMATE_SCALE") or "").strip()
    val: float | None = None
    if raw:
        try:
            val = float(raw)
        except ValueError:
            val = None
    else:
        try:
            from config import get_settings

            cfg = getattr(get_settings(), "local_llm_review_token_estimate_scale", None)
            val = float(cfg) if cfg is not None else None
        except Exception:
            val = None
    if val is None or not (0.5 <= val <= 3.0):
        return 1.0
    return val


def estimate_review_tokens(text: str | None) -> int:
    """Conservative token estimate: ASCII ~3 chars/token, otherwise 1 char/token.

    Measured against LM Studio ``usage.prompt_tokens`` (see
    docs/benchmarks/token_estimate_calibration.json): the estimate is 1.00-1.10x the
    real count for Python and 1.27-1.38x for YAML / Korean Markdown, with one sample
    below 1.0, so it is kept uncalibrated by default (scale 1.0).
    """
    raw = text or ""
    ascii_n = len(raw) if raw.isascii() else len(raw.encode("ascii", "ignore"))
    other = len(raw) - ascii_n
    base = (ascii_n + 2) // 3 + other
    scale = estimate_scale()
    if scale == 1.0:
        return max(0, base)
    return max(0, math.ceil(base * scale))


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


def context_safety_tokens(context_tokens: int) -> int:
    return max(
        CONTEXT_SAFETY_MIN_TOKENS, int(int(context_tokens) * CONTEXT_SAFETY_RATIO)
    )


def input_token_budget(context_tokens: int, max_tokens: int) -> int:
    budget = (
        int(context_tokens)
        - int(max_tokens)
        - PROMPT_OVERHEAD_TOKENS
        - context_safety_tokens(context_tokens)
    )
    return max(MIN_CHUNK_BUDGET, budget)


# --------------------------------------------------------------------------- context


def context_token_limit(budget_tokens: int) -> int:
    return max(CONTEXT_MIN_TOKENS, int(int(budget_tokens) * CONTEXT_MAX_BUDGET_RATIO))


def _take_tokens(text: str, tokens: int, *, from_end: bool) -> str:
    scale = estimate_scale()
    acc = 0.0
    seq = reversed(text) if from_end else iter(text)
    kept = 0
    for ch in seq:
        acc += (1 / 3 if ord(ch) < 128 else 1.0) * scale
        if acc > tokens:
            break
        kept += 1
    if kept <= 0:
        return ""
    return text[-kept:] if from_end else text[:kept]


def trim_review_context(
    context: str | None, budget_tokens: int
) -> tuple[str | None, bool]:
    """Trim an oversized context to 25% of the input budget, keeping head and tail.

    Returns ``(context, trimmed)``. Trimming is always reported by the caller
    (``review_meta.context_trimmed``); the code under review is never trimmed here.
    """
    if not context:
        return context, False
    limit = context_token_limit(budget_tokens)
    if estimate_review_tokens(context) <= limit:
        return context, False
    marker = CONTEXT_TRIM_MARKER
    keep = max(8, limit - estimate_review_tokens(marker))
    out = context
    for _ in range(24):
        head_t = max(4, int(keep * 0.6))
        tail_t = max(4, keep - head_t)
        head = _take_tokens(context, head_t, from_end=False)
        tail = _take_tokens(context, tail_t, from_end=True)
        nl = head.rfind("\n")
        if nl > len(head) - 200 and nl > 0:
            head = head[:nl]
        nl = tail.find("\n")
        if 0 <= nl < 200:
            tail = tail[nl + 1 :]
        out = head + marker + tail
        if estimate_review_tokens(out) <= limit:
            break
        keep = max(8, int(keep * 0.9))
    return out, True


# --------------------------------------------------------------------------- split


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
        body = "\n".join(lines[start:end]).rstrip()
        if not body.strip():
            continue
        if i == 0:
            parts.append("\n".join(lines[:end]).rstrip())
        else:
            parts.append(f"{header}\n{body}" if header else body)
    return parts or [code or ""]


def _split_yaml_bodies(code: str) -> tuple[str, list[str]] | None:
    """Return (document header, section bodies) or None when there are no sections.

    Body 0 is the document start through the first section (already carries the header);
    later bodies are bare sections, so a chunk can carry the header exactly once.
    """
    lines = (code or "").splitlines()
    starts = [
        i
        for i, ln in enumerate(lines)
        if ln.startswith("  /") or (ln and not ln.startswith(" ") and ln.endswith(":"))
    ]
    if len(starts) < 2:
        return None
    bodies: list[str] = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else len(lines)
        # rstrip only: the first line must keep its indentation (e.g. "  /path:").
        body = "\n".join(lines[start:end]).rstrip()
        if not body.strip():
            continue
        bodies.append("\n".join(lines[:end]).rstrip() if i == 0 else body)
    return _yaml_header(code), bodies


def _pack_yaml_bodies(
    header: str, bodies: list[str], budget: int, stats: dict[str, int] | None
) -> list[str]:
    """Pack YAML sections; each chunk starts with the header once (never repeated inside)."""
    head_tokens = estimate_review_tokens(header) + 1 if header else 0
    out: list[str] = []
    cur: list[str] = []
    cur_tokens = 0

    def flush() -> None:
        nonlocal cur, cur_tokens
        if cur:
            out.append("\n".join(cur))
        cur, cur_tokens = [], 0

    for idx, body in enumerate(bodies):
        t = estimate_review_tokens(body) + 1
        lead = head_tokens if (idx != 0 and not cur) else 0
        if cur and cur_tokens + t > budget:
            flush()
            lead = head_tokens if idx != 0 else 0
        if lead + t > budget:  # a single section larger than the budget
            flush()
            for piece in _windowed(body, max(MIN_CHUNK_BUDGET // 2, budget - lead), stats):
                out.append(f"{header}\n{piece}" if header and idx != 0 else piece)
            continue
        if not cur and idx != 0 and header:
            cur = [header]
            cur_tokens = head_tokens
        cur.append(body)
        cur_tokens += t
    flush()
    return out or [""]


def _windowed(text: str, budget: int, stats: dict[str, int] | None) -> list[str]:
    out = _window_lines(text, budget)
    if stats is not None and len(out) > 1:
        stats["window_splits"] = stats.get("window_splits", 0) + 1
    return out


def _pack_parts(
    parts: list[str], budget: int, stats: dict[str, int] | None = None
) -> list[str]:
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
            packed.extend(_windowed(part, budget, stats))
            buf = ""
    if buf:
        packed.append(buf)
    return packed or [""]


def _window_lines(text: str, budget: int) -> list[str]:
    """Last-resort split on line windows (single-pass, incremental estimate)."""
    lines = (text or "").splitlines()
    out: list[str] = []
    buf: list[str] = []
    buf_tokens = 0
    for ln in lines:
        t = estimate_review_tokens(ln) + 1
        if buf and buf_tokens + t > budget:
            out.append("\n".join(buf))
            buf = [ln]
            buf_tokens = t
        else:
            buf.append(ln)
            buf_tokens += t
    if buf:
        out.append("\n".join(buf))
    return out or [text or ""]


def _split_one_document(
    code: str, language: str, budget: int, stats: dict[str, int] | None = None
) -> list[str]:
    if estimate_review_tokens(code) <= budget:
        return [code]
    kind = normalize_review_language(language)
    if kind == "yaml":
        split = _split_yaml_bodies(code)
        if split is None:
            return _windowed(code, budget, stats)
        return _pack_yaml_bodies(split[0], split[1], budget, stats)
    if kind == "markdown":
        parts = _split_markdown_sections(code)
    else:
        parts = _split_markdown_sections(code)
        if len(parts) < 2:
            parts = _split_yaml_sections(code)
    packed = _pack_parts(parts, budget, stats)
    if len(packed) == 1 and estimate_review_tokens(packed[0]) > budget:
        return _windowed(code, budget, stats)
    return packed


# --------------------------------------------------------------------------- python


def _node_start(node: ast.AST, lines: list[str]) -> int:
    """0-based first line of a def/class, including decorators and leading comments."""
    start = int(node.lineno)  # type: ignore[attr-defined]
    for d in getattr(node, "decorator_list", []) or []:
        start = min(start, int(d.lineno))
    idx = start - 1
    while idx > 0 and lines[idx - 1].lstrip().startswith("#"):
        idx -= 1
    return idx


def _python_cuts(
    code: str, max_unit_tokens: int
) -> tuple[list[int], dict[int, str]] | None:
    """Return (cut line indexes, class-header prefix per method cut) or None if unparsable."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return None
    lines = code.splitlines()
    cuts: set[int] = set()
    prefixes: dict[int, str] = {}
    for node in tree.body:
        if not isinstance(node, _DEF_NODES):
            continue
        cuts.add(_node_start(node, lines))
        if isinstance(node, ast.ClassDef):
            end = int(getattr(node, "end_lineno", node.lineno))
            span = "\n".join(lines[node.lineno - 1 : end])
            if estimate_review_tokens(span) > max_unit_tokens:
                header = f"class {node.name}:  # (continued: methods of this class follow)"
                for sub in node.body:
                    if isinstance(sub, _DEF_NODES):
                        idx = _node_start(sub, lines)
                        cuts.add(idx)
                        prefixes[idx] = header
    return sorted(c for c in cuts if c > 0), prefixes


def _blank_line_cuts(code: str) -> list[int]:
    lines = code.splitlines()
    cuts = []
    for i in range(1, len(lines)):
        cur = lines[i]
        if (
            cur.strip()
            and lines[i - 1].strip() == ""
            and not cur[0].isspace()
            and not cur.lstrip().startswith((")", "]", "}"))
        ):
            cuts.append(i)
    return cuts


def _sig_text(node: ast.AST, lines: list[str]) -> str:
    first = int(node.lineno)  # type: ignore[attr-defined]
    body = getattr(node, "body", None) or []
    last = first
    if body and int(body[0].lineno) > first:
        last = int(body[0].lineno) - 1
    text = " ".join(ln.strip() for ln in lines[first - 1 : max(first, last)])
    text = re.sub(r"\s+", " ", text).strip()
    return text[:200]


def _python_overview(
    payload: str, max_lines: int = 70, max_tokens: int | None = None
) -> str:
    """Imports, top-level names and signatures of the WHOLE file (context only)."""
    header = (
        "# FILE OVERVIEW (read-only context from the WHOLE file; "
        "not itself under review):"
    )
    lines = payload.splitlines()
    try:
        tree = ast.parse(payload)
    except (SyntaxError, ValueError):
        imps = [
            re.sub(r"\s+", " ", ln.strip())
            for ln in lines
            if re.match(r"(import|from)\s+\S", ln)
        ][:40]
        out = [header, "# (file did not parse; imports only)"]
        out += [f"#   {i}" for i in imps]
        return "\n".join(out[:max_lines])
    imports: list[str] = []
    names: list[str] = []
    sigs: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            end = int(getattr(node, "end_lineno", node.lineno))
            imports.append(
                re.sub(r"\s+", " ", " ".join(lines[node.lineno - 1 : end]).strip())[:200]
            )
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name):
                    names.append(tgt.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.append(node.target.id)
        elif isinstance(node, _DEF_NODES):
            sig = _sig_text(node, lines)
            if isinstance(node, ast.ClassDef):
                methods = [
                    s.name for s in node.body if isinstance(s, _DEF_NODES)
                ][:12]
                if methods:
                    sig += f"  [methods: {', '.join(methods)}]"
            sigs.append(sig)
    def render(compact: bool) -> str:
        out = [header]
        if imports:
            out.append("# imports:")
            out += [f"#   {i}" for i in imports[:40]]
        if names:
            out.append("# top-level names: " + ", ".join(names[:60]))
        if sigs:
            if compact:
                defs = [re.sub(r"^(async\s+)?(def|class)\s+", "", s).split("(")[0].split(":")[0] for s in sigs]
                out.append("# top-level definitions (names only): " + ", ".join(defs))
            else:
                out.append("# top-level definitions:")
                out += [f"#   {s}" for s in sigs]
        if len(out) > max_lines:
            out = out[: max_lines - 1] + ["# (overview truncated)"]
        return "\n".join(out)

    full = render(False)
    if max_tokens is not None and estimate_review_tokens(full) > max_tokens:
        compact = render(True)
        while estimate_review_tokens(compact) > max_tokens and "\n" in compact:
            compact = compact.rsplit("\n", 1)[0]
        return compact
    return full


def _strip_file_marker(body: str) -> tuple[str, str]:
    first, _, rest = body.partition("\n")
    if _FILE_MARK_RE.match(first):
        return first, rest
    return "", body


def _split_python_file(
    name: str, body: str, budget: int, stats: dict[str, int]
) -> list[str]:
    """Split one oversized Python file at top-level def/class boundaries."""
    _marker, payload = _strip_file_marker(body)
    payload = payload.rstrip("\n")
    # Keep the overview within ~35% of the budget (full signatures, else names only).
    overview = _python_overview(payload, max_tokens=int(budget * 0.35))
    piece_budget = max(
        MIN_CHUNK_BUDGET // 2,
        budget - estimate_review_tokens(overview) - PART_HEADER_TOKENS,
    )
    lines = payload.splitlines()
    parsed = _python_cuts(payload, piece_budget)
    cuts: list[int] = []
    prefixes: dict[int, str] = {}
    if parsed is not None:
        cuts, prefixes = parsed
        stats["python_ast_splits"] = stats.get("python_ast_splits", 0) + 1
    if not cuts:
        cuts = _blank_line_cuts(payload)
        prefixes = {}
        stats["python_blank_line_splits"] = stats.get("python_blank_line_splits", 0) + 1
    bounds = [0, *cuts, len(lines)]
    segs: list[dict[str, Any]] = []
    for a, b in zip(bounds, bounds[1:]):
        if b <= a:
            continue
        text = "\n".join(lines[a:b])
        if not text.strip():
            continue
        segs.append({"a": a, "b": b, "text": text, "prefix": prefixes.get(a, "")})

    pieces: list[dict[str, Any]] = []
    cur: list[dict[str, Any]] = []
    cur_tokens = 0

    def flush() -> None:
        nonlocal cur, cur_tokens
        if not cur:
            return
        text = "\n".join(
            ([cur[0]["prefix"]] if cur[0]["prefix"] else []) + [cur[0]["text"]]
            + [s["text"] for s in cur[1:]]
        )
        pieces.append({"text": text, "a": cur[0]["a"] + 1, "b": cur[-1]["b"]})
        cur, cur_tokens = [], 0

    for seg in segs:
        t = estimate_review_tokens(seg["text"]) + (
            estimate_review_tokens(seg["prefix"]) if seg["prefix"] else 0
        )
        if t > piece_budget:
            flush()
            # Last resort: one function/segment larger than the budget.
            subs = _windowed(seg["text"], piece_budget, stats)
            offset = seg["a"]
            for sub in subs:
                n_lines = len(sub.splitlines()) or 1
                pieces.append({"text": sub, "a": offset + 1, "b": offset + n_lines})
                offset += n_lines
            continue
        if cur and cur_tokens + t + 1 > piece_budget:
            flush()
        cur.append(seg)
        cur_tokens += t + 1
    flush()

    total = len(pieces)
    out: list[str] = []
    for i, p in enumerate(pieces, start=1):
        out.append(
            f"# --- file: {name} (part {i}/{total}, lines {p['a']}-{p['b']}) ---\n"
            f"{overview}\n"
            "# --- code of this part follows ---\n"
            f"{p['text']}\n"
        )
    return out


def _format_part(name: str, index: int, total: int, text: str, kind: str = "") -> str:
    """Label a non-Python file part; none for an unmarked single document.

    Markdown parts get an HTML comment (a ``#`` line would render as a heading).
    """
    if name == "document":
        return text.rstrip() + "\n"
    if index == 1 and _FILE_MARK_RE.match(text.split("\n", 1)[0]):
        return text.rstrip() + "\n"
    if kind == "markdown":
        return f"<!-- file: {name} (part {index}/{total}) -->\n{text.rstrip()}\n"
    return f"# --- file: {name} (part {index}/{total}) ---\n{text.rstrip()}\n"


# --------------------------------------------------------------------------- plan


def _make_unit(
    name: str, language: str, text: str, *, fragment: bool, part: tuple[int, int] | None
) -> dict[str, Any]:
    return {
        "name": name,
        "language": language,
        "text": text,
        "tokens": estimate_review_tokens(text),
        "fragment": fragment,
        "part": part,
    }


def _build_units(
    files: list[tuple[str, str]],
    parent: str,
    body_budget: int,
    stats: dict[str, int],
) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    parent_kind = normalize_review_language(parent)
    for name, body in files:
        lang = _chunk_language(name, parent)
        kind = normalize_review_language(lang)
        if estimate_review_tokens(body) <= body_budget:
            units.append(_make_unit(name, lang, body, fragment=False, part=None))
            continue
        stats["fragmented_files"] = stats.get("fragmented_files", 0) + 1
        is_py = name.lower().endswith(".py") or (
            name == "document" and parent_kind == "python"
        )
        if is_py:
            pieces = _split_python_file(name, body, body_budget, stats)
            lang = parent if parent_kind == "python" else "python"
            fmt = False
        elif kind in {"yaml", "markdown", "document"}:
            pieces = _split_one_document(
                body, lang, max(MIN_CHUNK_BUDGET // 2, body_budget - PART_HEADER_TOKENS), stats
            )
            fmt = True
        else:
            pieces = _windowed(
                body, max(MIN_CHUNK_BUDGET // 2, body_budget - PART_HEADER_TOKENS), stats
            )
            fmt = True
        total = len(pieces)
        for i, piece in enumerate(pieces, start=1):
            text = (
                _format_part(name, i, total, piece, kind) if fmt and total > 1 else piece
            )
            units.append(
                _make_unit(name, lang, text, fragment=total > 1, part=(i, total))
            )
    return units


def _chunk_kind_language(units: list[dict[str, Any]], parent: str) -> str:
    langs = {normalize_review_language(u["language"]) for u in units}
    if len(langs) == 1:
        only = units[0]["language"]
        return only
    if langs <= {"yaml", "markdown", "document"}:
        return "document"
    return parent


def plan_review_chunks_ex(
    code: str,
    *,
    language: str | None,
    context: str | None,
    budget_tokens: int,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Pack whole files into chunks within the budget; split a file only if it alone exceeds it.

    Returns ``(chunks, stats)``; ``stats`` has ``window_splits`` (line-window cuts),
    ``fragmented_files`` and Python split counters.
    """
    parent = normalize_review_language(language)
    parent_label = parent
    ctx_tokens = estimate_review_tokens(context)
    body_budget = max(MIN_CHUNK_BUDGET, budget_tokens - ctx_tokens)
    files = _split_by_file_markers(code)
    stats: dict[str, int] = {"window_splits": 0, "fragmented_files": 0}
    units = _build_units(files, parent_label, body_budget, stats)

    groups: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    cur_tokens = 0
    for u in units:
        if cur and cur_tokens + u["tokens"] + 1 > body_budget:
            groups.append(cur)
            cur, cur_tokens = [], 0
        cur.append(u)
        cur_tokens += u["tokens"] + 1
    if cur:
        groups.append(cur)

    chunks: list[dict[str, Any]] = []
    for g in groups:
        text = "\n".join(u["text"].rstrip("\n") + "\n" for u in g)
        names: list[str] = []
        for u in g:
            if u["name"] not in names:
                names.append(u["name"])
        fragment = any(u["fragment"] for u in g)
        multi = len(files) > 1
        if fragment:
            notice = NOTICE_FRAGMENT if any(
                normalize_review_language(u["language"]) == "python" for u in g
            ) else NOTICE_DOCUMENT
        elif multi and len(groups) > 1:
            notice = NOTICE_BUNDLE
        else:
            notice = NOTICE_DOCUMENT if len(groups) > 1 else ""
        label = names[0] if len(names) == 1 else f"{names[0]}+{len(names) - 1}"
        if len(groups) > 1 and len(names) == 1 and fragment:
            parts = [u["part"] for u in g if u["part"]]
            if parts:
                label = f"{names[0]}#{parts[0][0]}"
                if len(parts) > 1:
                    label += f"-{parts[-1][0]}"
        chunks.append(
            {
                "id": label,
                "language": _chunk_kind_language(g, parent_label),
                "text": text,
                "tokens_estimated": estimate_review_tokens(text) + ctx_tokens,
                "files": names,
                "fragment": fragment,
                "notice": notice,
            }
        )
    if not chunks:
        chunks = [
            {
                "id": "document",
                "language": parent_label,
                "text": code or "",
                "tokens_estimated": estimate_review_tokens(code) + ctx_tokens,
                "files": ["document"],
                "fragment": False,
                "notice": "",
            }
        ]
    if len(chunks) == 1:
        split_mode = "none"
    elif stats.get("fragmented_files", 0) == 0:
        split_mode = "file"
    elif len(files) > 1:
        split_mode = "file+section"
    else:
        split_mode = "section"
    for ch in chunks:
        ch["split"] = split_mode
    stats["files"] = len(files)
    stats["chunks"] = len(chunks)
    return chunks, stats


def plan_review_chunks(
    code: str,
    *,
    language: str | None,
    context: str | None,
    budget_tokens: int,
) -> list[dict[str, Any]]:
    return plan_review_chunks_ex(
        code, language=language, context=context, budget_tokens=budget_tokens
    )[0]


def merge_chunk_verdicts(
    chunk_rows: list[dict[str, Any]],
) -> tuple[str | None, str | None, str]:
    """Any confirmed FAIL → FAIL; else any undecidable → UNAVAILABLE; all PASS → PASS.

    A confirmed FAIL is never hidden by an undecidable sibling chunk (fail-closed in the
    deny direction); PASS requires every chunk to be a decisive PASS.
    """
    if not chunk_rows:
        return None, "LLM_UNAVAILABLE: no review chunks", "chunk_none"
    if any(
        r.get("verdict") == "FAIL" and not r.get("unavailable") for r in chunk_rows
    ):
        undecided = any(
            r.get("unavailable") or r.get("verdict") not in {"PASS", "FAIL"}
            for r in chunk_rows
        )
        return (
            "FAIL",
            None,
            "chunk_any_fail_with_undecided" if undecided else "chunk_any_fail",
        )
    if any(
        r.get("unavailable") or r.get("verdict") not in {"PASS", "FAIL"}
        for r in chunk_rows
    ):
        return (
            None,
            "LLM_UNAVAILABLE: one or more review chunks had no decisive verdict",
            "chunk_unavailable",
        )
    if all(r.get("verdict") == "PASS" for r in chunk_rows):
        return "PASS", None, "chunk_all_pass"
    return None, "LLM_UNAVAILABLE: chunk merge produced no verdict", "chunk_none"
