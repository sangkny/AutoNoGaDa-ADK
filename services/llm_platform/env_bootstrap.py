"""Bootstrap owner .env into process env for shared-libraries adapters.

Never logs secret values. Resolves GOOGLE/GEMINI aliases, LOCAL_LLM_* → LOCAL_*,
and records CONFLICT when credentials disagree.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

log = logging.getLogger("services.llm_platform.env_bootstrap")


class EnvVarStatus(str, Enum):
    ACTIVE = "ACTIVE"
    ALIAS = "ALIAS"
    UNUSED = "UNUSED"
    CONFLICT = "CONFLICT"
    NOT_IMPLEMENTED = "NOT_IMPLEMENTED"


@dataclass
class EnvVarReport:
    name: str
    status: EnvVarStatus
    notes: str = ""


@dataclass
class BootstrapResult:
    ok: bool
    conflicts: list[str] = field(default_factory=list)
    applied_aliases: list[str] = field(default_factory=list)
    report: list[EnvVarReport] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "conflicts": self.conflicts,
            "applied_aliases": self.applied_aliases,
            "variables": [
                {"name": r.name, "status": r.status.value, "notes": r.notes}
                for r in self.report
            ],
        }


def _truthy(raw: str | None) -> bool:
    return (raw or "").strip().lower() in {"1", "true", "yes", "on"}


def _get(*names: str) -> str:
    for n in names:
        v = (os.getenv(n) or "").strip()
        if v:
            return v
    return ""


def _set_if_empty(key: str, value: str, *, applied: list[str], label: str) -> None:
    if not value:
        return
    cur = (os.getenv(key) or "").strip()
    if not cur:
        os.environ[key] = value
        applied.append(f"{label}->{key}")
    elif cur != value and key in {"GOOGLE_API_KEY", "GEMINI_API_KEY"}:
        # conflict handled separately
        pass
    elif not cur:
        os.environ[key] = value
        applied.append(f"{label}->{key}")


def resolve_google_gemini_keys() -> tuple[str | None, list[str], list[str]]:
    """Return (resolved_key_or_none, conflicts, alias_notes). Never log values."""
    g = (os.getenv("GOOGLE_API_KEY") or "").strip()
    m = (os.getenv("GEMINI_API_KEY") or "").strip()
    conflicts: list[str] = []
    notes: list[str] = []
    if g and m and g != m:
        conflicts.append(
            "GOOGLE_API_KEY and GEMINI_API_KEY both set but values differ"
        )
        return None, conflicts, notes
    if g and m and g == m:
        notes.append("GEMINI_API_KEY ALIAS of GOOGLE_API_KEY (identical)")
        return g, conflicts, notes
    if g and not m:
        os.environ["GEMINI_API_KEY"] = g
        notes.append("GEMINI_API_KEY filled from GOOGLE_API_KEY")
        return g, conflicts, notes
    if m and not g:
        os.environ["GOOGLE_API_KEY"] = m
        notes.append("GOOGLE_API_KEY filled from GEMINI_API_KEY")
        return m, conflicts, notes
    return None, conflicts, notes


def apply_local_llm_aliases(applied: list[str]) -> None:
    """Map LOCAL_LLM_* owner names onto shared-libraries LOCAL_* names."""
    mapping = [
        ("LOCAL_LLM_BASE_URL", "LOCAL_BASE_URL"),
        ("LOCAL_LLM_API_KEY", "LOCAL_API_KEY"),
        ("LOCAL_LLM_MODEL_SIMPLE", "LOCAL_FAST_MODEL"),
        ("LOCAL_LLM_MODEL", "LOCAL_FAST_MODEL"),
        ("LOCAL_LLM_MODEL_DEEP", "LOCAL_HEAVY_MODEL"),
    ]
    for src, dst in mapping:
        val = (os.getenv(src) or "").strip()
        if not val:
            continue
        # Never auto-promote A4B into HEAVY if AUTO_LOAD_HEAVY is false —
        # still set the env for optional use, but routing gates A4B separately.
        if not (os.getenv(dst) or "").strip():
            os.environ[dst] = val
            applied.append(f"{src}->{dst}")


def _load_dotenv_silent() -> None:
    """Load local .env into os.environ without logging values.

    shared-libraries providers and credit_policy read os.getenv; pydantic
    Settings alone does not populate process env for peer adapters.
    """
    try:
        from dotenv import load_dotenv

        load_dotenv(".env", override=False)
    except Exception:
        # Fallback: minimal key=value parser (no value logging)
        path = os.path.join(os.getcwd(), ".env")
        if not os.path.isfile(path):
            return
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    k = k.strip()
                    if not k or k in os.environ:
                        continue
                    os.environ[k] = v.strip().strip('"').strip("'")
        except OSError:
            return


def bootstrap_llm_env() -> BootstrapResult:
    """Apply alias resolution. Refuse to proceed on GOOGLE/GEMINI conflict."""
    _load_dotenv_silent()

    if _truthy(os.getenv("ADK_LOG_API_KEYS")):
        log.error("ADK_LOG_API_KEYS=true is forbidden; forcing false")
        os.environ["ADK_LOG_API_KEYS"] = "false"
    if _truthy(os.getenv("ADK_AUTO_TOPUP_ENABLED")):
        log.error("ADK_AUTO_TOPUP_ENABLED refused — forcing false (no auto purchase)")
        os.environ["ADK_AUTO_TOPUP_ENABLED"] = "false"
    # Never auto-load A4B under memory pressure
    if _truthy(os.getenv("LOCAL_LLM_AUTO_LOAD_HEAVY")):
        # Keep operator value but resource_gate still blocks under pressure;
        # do not force-clear — only refuse when RAM/VRAM unknown/low.
        pass

    applied: list[str] = []
    conflicts: list[str] = []

    key, key_conflicts, alias_notes = resolve_google_gemini_keys()
    conflicts.extend(key_conflicts)
    applied.extend(alias_notes)

    apply_local_llm_aliases(applied)

    # Ensure LLM_PROVIDER default
    if not (os.getenv("LLM_PROVIDER") or "").strip():
        os.environ["LLM_PROVIDER"] = "local"
        applied.append("default LLM_PROVIDER=local")

    # CSE defaults (separate from Gemini) — names only into env if missing
    if not (os.getenv("ADK_GOOGLE_CSE_DAILY_LIMIT") or "").strip():
        os.environ.setdefault("ADK_GOOGLE_CSE_DAILY_LIMIT", "100")
    if not (os.getenv("ADK_GOOGLE_CSE_SPEND_CAP_USD") or "").strip():
        os.environ.setdefault("ADK_GOOGLE_CSE_SPEND_CAP_USD", "0")

    report = build_env_var_report(google_gemini_ok=key is not None or not (
        (os.getenv("GOOGLE_API_KEY") or "").strip()
        or (os.getenv("GEMINI_API_KEY") or "").strip()
    ))
    if conflicts:
        for c in conflicts:
            report.append(EnvVarReport("GOOGLE_API_KEY", EnvVarStatus.CONFLICT, c))
            report.append(EnvVarReport("GEMINI_API_KEY", EnvVarStatus.CONFLICT, c))

    ok = not conflicts
    if not ok:
        log.error("env bootstrap CONFLICT: %s", "; ".join(conflicts))
    else:
        log.info(
            "env bootstrap ok aliases=%d conflicts=0 (secrets not logged)",
            len(applied),
        )
    return BootstrapResult(ok=ok, conflicts=conflicts, applied_aliases=applied, report=report)


# Owner .env keys we know about (classification SSOT)
_OWNER_KEYS = [
    "OPENAI_API_KEY",
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_SEARCH_API_KEY",
    "GOOGLE_SEARCH_ENGINE_ID",
    "GOOGLE_FAST_MODEL",
    "GOOGLE_HEAVY_MODEL",
    "GOOGLE_BACKUP_MODEL",
    "LLM_PROVIDER",
    "DEFAULT_LLM_BACKEND",
    "DEFAULT_LLM_MODEL",
    "DEFAULT_TEMPERATURE",
    "LOCAL_LLM_BASE_URL",
    "LOCAL_LLM_API_KEY",
    "LOCAL_LLM_MODEL",
    "LOCAL_LLM_MODEL_SIMPLE",
    "LOCAL_LLM_MODEL_DEEP",
    "LOCAL_LLM_ENABLE_HEAVY",
    "LOCAL_LLM_AUTO_LOAD_HEAVY",
    "LOCAL_LLM_MAX_CONCURRENT",
    "LOCAL_LLM_RESOURCE_CHECK",
    "LOCAL_LLM_FALLBACK_ENABLED",
    "LOCAL_LLM_MIN_FREE_RAM_MB",
    "LOCAL_LLM_MIN_FREE_VRAM_MB",
    "LOCAL_LLM_SIMPLE_CONTEXT",
    "LOCAL_LLM_DEEP_CONTEXT",
    "LOCAL_LLM_REASONING_ENABLED",
    "ADK_ROUTING_POLICY",
    "ADK_REVIEW_ALLOW_EXTERNAL",
    "ADK_OPENAI_ALLOW_PAID",
    "ADK_GOOGLE_ALLOW_PAID",
    "ADK_AUTO_RECOVERY_ENABLED",
    "ADK_MAX_RETRIES",
    "ADK_RECOVERY_CHECK_INTERVAL_SECONDS",
    "ADK_REQUIRE_CONFIRMED_CREDIT",
    "ADK_ALLOW_UNKNOWN_CREDIT",
    "ADK_AUTO_TOPUP_ENABLED",
    "ADK_MAX_UNAPPROVED_SPEND_USD",
    "ADK_IDEMPOTENCY_ENABLED",
    "ADK_CONFIDENTIAL_EXTERNAL_ALLOWED",
    "ADK_LOG_API_KEYS",
    "ADK_LOG_SENSITIVE_PAYLOADS",
    "ADK_GOOGLE_CSE_DAILY_LIMIT",
    "ADK_GOOGLE_CSE_SPEND_CAP_USD",
]


def build_env_var_report(*, google_gemini_ok: bool = True) -> list[EnvVarReport]:
    """Classify every owner-intended variable."""
    g = (os.getenv("GOOGLE_API_KEY") or "").strip()
    m = (os.getenv("GEMINI_API_KEY") or "").strip()
    out: list[EnvVarReport] = []

    active = {
        "OPENAI_API_KEY": "OpenAIProvider",
        "GOOGLE_API_KEY": "GoogleProvider (shared-libraries)",
        "GOOGLE_FAST_MODEL": "GoogleProvider.model_map FAST",
        "GOOGLE_HEAVY_MODEL": "GoogleProvider.model_map HEAVY",
        "GOOGLE_BACKUP_MODEL": "GoogleProvider.model_map BACKUP",
        "LLM_PROVIDER": "LLMClient provider selection",
        "LOCAL_LLM_BASE_URL": "aliased → LOCAL_BASE_URL",
        "LOCAL_LLM_API_KEY": "aliased → LOCAL_API_KEY",
        "LOCAL_LLM_MODEL": "aliased → LOCAL_FAST_MODEL / review default",
        "LOCAL_LLM_MODEL_SIMPLE": "aliased → LOCAL_FAST_MODEL (E4B)",
        "LOCAL_LLM_MODEL_DEEP": "A4B candidate; resource-gated",
        "LOCAL_LLM_ENABLE_HEAVY": "A4B enable gate",
        "LOCAL_LLM_AUTO_LOAD_HEAVY": "must stay false under pressure",
        "LOCAL_LLM_MAX_CONCURRENT": "single-concurrency semaphore",
        "LOCAL_LLM_RESOURCE_CHECK": "RAM/VRAM gate before A4B",
        "LOCAL_LLM_FALLBACK_ENABLED": "fallback to E4B",
        "LOCAL_LLM_MIN_FREE_RAM_MB": "resource gate",
        "LOCAL_LLM_MIN_FREE_VRAM_MB": "resource gate",
        "ADK_ROUTING_POLICY": "CreditAwareRouter policy",
        "ADK_REVIEW_ALLOW_EXTERNAL": "external review gate",
        "ADK_OPENAI_ALLOW_PAID": "paid spend gate",
        "ADK_GOOGLE_ALLOW_PAID": "paid spend gate",
        "ADK_AUTO_RECOVERY_ENABLED": "deferred resume scheduler",
        "ADK_MAX_RETRIES": "router max_retries",
        "ADK_RECOVERY_CHECK_INTERVAL_SECONDS": "recovery scheduler interval",
        "ADK_REQUIRE_CONFIRMED_CREDIT": "blocks UNKNOWN balance commercial use",
        "ADK_ALLOW_UNKNOWN_CREDIT": "override for UNKNOWN (default false)",
        "ADK_AUTO_TOPUP_ENABLED": "forced false — no auto purchase",
        "ADK_MAX_UNAPPROVED_SPEND_USD": "hard spend ceiling (0 = none)",
        "ADK_IDEMPOTENCY_ENABLED": "Idempotency-Key on review/correct",
        "ADK_CONFIDENTIAL_EXTERNAL_ALLOWED": "clinical/confidential external gate",
        "ADK_LOG_API_KEYS": "forced false",
        "ADK_LOG_SENSITIVE_PAYLOADS": "redaction gate",
        "GOOGLE_SEARCH_API_KEY": "Custom Search (separate quota)",
        "GOOGLE_SEARCH_ENGINE_ID": "Custom Search engine id",
        "ADK_GOOGLE_CSE_DAILY_LIMIT": "CSE daily request ceiling",
        "ADK_GOOGLE_CSE_SPEND_CAP_USD": "CSE paid spend ceiling (0=free only)",
    }

    alias = {
        "GEMINI_API_KEY": "Alias of GOOGLE_API_KEY when identical",
        "LOCAL_LLM_BASE_URL": "→ LOCAL_BASE_URL",
        "LOCAL_LLM_API_KEY": "→ LOCAL_API_KEY",
        "LOCAL_LLM_MODEL_SIMPLE": "→ LOCAL_FAST_MODEL",
        "LOCAL_LLM_MODEL": "→ LOCAL_FAST_MODEL",
        "LOCAL_LLM_MODEL_DEEP": "→ LOCAL_HEAVY_MODEL (gated)",
    }

    unused = {
        "DEFAULT_LLM_BACKEND": "Not read by ADK Settings / shared-libraries",
        "DEFAULT_LLM_MODEL": "Not read by ADK Settings (use LOCAL_LLM_MODEL / GOOGLE_*)",
        "DEFAULT_TEMPERATURE": "Review path uses fixed temperature; not wired",
        "LOCAL_LLM_SIMPLE_CONTEXT": "Not consumed by current LocalProvider",
        "LOCAL_LLM_DEEP_CONTEXT": "Not consumed by current LocalProvider",
        "LOCAL_LLM_REASONING_ENABLED": "Informational; Gemma reasoning is model-side",
    }

    for name in _OWNER_KEYS:
        present = bool((os.getenv(name) or "").strip())
        if name in {"GOOGLE_API_KEY", "GEMINI_API_KEY"} and g and m and g != m:
            out.append(EnvVarReport(name, EnvVarStatus.CONFLICT, "values differ"))
            continue
        if name == "GEMINI_API_KEY" and g and m and g == m:
            out.append(EnvVarReport(name, EnvVarStatus.ALIAS, alias[name]))
            continue
        if name in unused:
            out.append(
                EnvVarReport(
                    name,
                    EnvVarStatus.UNUSED if present else EnvVarStatus.NOT_IMPLEMENTED,
                    unused[name],
                )
            )
            continue
        if name in active:
            # alias sources also ACTIVE as inputs
            note = active[name]
            if name in alias and name != "GEMINI_API_KEY":
                out.append(EnvVarReport(name, EnvVarStatus.ALIAS, note))
            else:
                out.append(EnvVarReport(name, EnvVarStatus.ACTIVE, note))
            continue
        out.append(EnvVarReport(name, EnvVarStatus.NOT_IMPLEMENTED, "unclassified"))
    return out
